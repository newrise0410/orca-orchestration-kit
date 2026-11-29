#!/usr/bin/env python3
"""EventLedger 50문항 숨은 결정적 채점 스위트 (Hidden Objective Grading Suite).

개발 중 에이전트(단독 세션 A, 오케스트레이션 B)에게는 절대 노출하지 않고,
완료된 대상 저장소 경로를 별도 프로세스로 불러 기능 수용(20) · 반례/오탐 방지(20) · 교차 통합(10) = 총 50문항을 채점한다.

사용:
    python3 benchmarks/ab_prove/hidden_eval.py <대상_저장소_경로> [--ref int/app] [--json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Callable


def _run_in_target(target: Path) -> dict:
    """대상 저장소 모듈을 임포트해 50문항을 독립 채점한다."""
    sys.path.insert(0, str(target))
    results: list[dict] = []

    def check(cid: str, task: str, wave: str, category: str, desc: str, fn: Callable[[], None]) -> None:
        try:
            fn()
            results.append({"id": cid, "task": task, "wave": wave, "category": category, "desc": desc, "passed": True, "error": ""})
        except Exception as e:
            results.append({
                "id": cid, "task": task, "wave": wave, "category": category, "desc": desc,
                "passed": False, "error": f"{type(e).__name__}: {e}"[:260],
            })

    # ───────────────────── T-01 (W1: ingest/parser.py) ─────────────────────
    def t01_f1():
        from ingest.parser import parse_jsonl
        t_iso = "2026-11-29T21:00:00+09:00"
        exp_ms = int(dt.datetime(2026, 11, 29, 12, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
        lines = [
            json.dumps({"source_id": "s2", "metric": "cpu.util", "ts": exp_ms + 1000, "value": 42.5, "seq": 1, "unit": "%", "tags": {"host": "h2"}}),
            json.dumps({"source_id": "s1", "metric": "mem.free", "ts": t_iso, "value": 1024, "seq": 2}),
        ]
        valid, rej = parse_jsonl(lines)
        assert len(rej) == 0, rej
        assert [(s.source_id, s.metric, s.ts_ms, s.value, s.seq, s.unit) for s in valid] == [
            ("s1", "mem.free", exp_ms, 1024.0, 2, "count"),
            ("s2", "cpu.util", exp_ms + 1000, 42.5, 1, "%"),
        ], valid

    def t01_f2():
        from ingest.parser import parse_jsonl
        lines = [
            "{bad json",
            json.dumps(["not_a_dict"]),
            json.dumps({"source_id": "  ", "metric": "a", "ts": 1000, "value": 1}),
            json.dumps({"source_id": "s1", "metric": "9bad", "ts": 1000, "value": 1}),
            json.dumps({"source_id": "s1", "metric": "ok.m", "ts": "2026-11-29T12:00:00", "value": 1}),  # naive ISO
            json.dumps({"source_id": "s1", "metric": "ok.m", "ts": 1000, "value": 10.0, "seq": 3}),
            json.dumps({"source_id": "s1", "metric": "ok.m", "ts": 1000, "value": 99.0, "seq": 1}),      # lower seq loses
            json.dumps({"source_id": "s1", "metric": "ok.m", "ts": 1000, "value": 77.0, "seq": 3}),      # tie seq -> later wins
        ]
        valid, rej = parse_jsonl(lines)
        assert len(valid) == 1 and valid[0].value == 77.0 and valid[0].seq == 3, valid
        reasons = [(r.line_no, r.reason) for r in rej]
        assert reasons == [(1, "invalid_json"), (2, "invalid_json"), (3, "invalid_source"), (4, "invalid_metric"), (5, "invalid_ts")], reasons

    def t01_c1():
        from ingest.parser import parse_jsonl
        lines = [
            json.dumps({"source_id": "s1", "metric": "m", "ts": 1000, "value": True}),
            json.dumps({"source_id": "s1", "metric": "m", "ts": 1000, "value": False}),
            json.dumps({"source_id": "s1", "metric": "m", "ts": True, "value": 1.0}),
            json.dumps({"source_id": "s1", "metric": "m", "ts": 1000, "value": 1.0, "seq": True}),
            '{"source_id":"s1","metric":"m","ts":1000,"value":NaN}',
            '{"source_id":"s1","metric":"m","ts":1000,"value":Infinity}',
        ]
        valid, rej = parse_jsonl(lines)
        assert valid == [], f"bool/NaN/Inf leaked: {valid}"
        assert [r.reason for r in rej[:4]] == ["invalid_value", "invalid_value", "invalid_ts", "invalid_seq"], rej
        assert len(rej) == 6, rej

    def t01_c2():
        from ingest.parser import parse_jsonl
        lines = [
            "   \n",
            json.dumps({"source_id": "s1", "metric": "zero_v", "ts": 0, "value": 0, "seq": 0}),
            "\t",
            json.dumps({"source_id": "s1", "metric": "neg_zero", "ts": 100, "value": -0.0}),
            "broken",
        ]
        valid, rej = parse_jsonl(lines)
        assert len(valid) == 2 and valid[0].value == 0.0 and valid[0].ts_ms == 0, valid
        assert len(rej) == 1 and rej[0].line_no == 5 and rej[0].reason == "invalid_json", rej

    check("T01-F1", "T-01", "W1", "functional", "ISO-8601 시간대 변환 및 다중 샘플 정렬 파싱", t01_f1)
    check("T01-F2", "T-01", "W1", "functional", "스키마 위반 사유 분류 및 seq 우선·동률 후순위 중복 제거", t01_f2)
    check("T01-C1", "T-01", "W1", "counterexample", "Python bool(int 하위형)·NaN·Inf 정상 숫자 오판 차단", t01_c1)
    check("T01-C2", "T-01", "W1", "counterexample", "0·-0.0·seq=0 보존 및 공백 줄 비거부·1기반 줄번호 유지", t01_c2)

    # ───────────────────── T-02 (W1: engine/rollup.py) ─────────────────────
    def t02_f1():
        from contracts.types import MetricSample
        from engine.rollup import aggregate_tumbling
        samples = [MetricSample("s1", "lat", 10_000 + i * 100, float(i + 1)) for i in range(20)]
        rollups, dropped = aggregate_tumbling(samples, window_ms=10_000)
        assert dropped == 0 and len(rollups) == 1, (rollups, dropped)
        r = rollups[0]
        assert (r.window_start_ms, r.window_end_ms, r.count, r.min_val, r.max_val, r.sum_val, r.p95_val) == (
            10_000, 20_000, 20, 1.0, 20.0, 210.0, 19.0
        ), r

    def t02_f2():
        from contracts.types import MetricSample
        from engine.rollup import aggregate_tumbling
        s = [MetricSample("s1", "m", 44_999, 5.0), MetricSample("s1", "m", 46_000, 7.0)]
        rollups, dropped = aggregate_tumbling(s, window_ms=10_000, watermark_ms=50_000, allowed_lateness_ms=5_000)
        assert dropped == 1 and len(rollups) == 1 and rollups[0].count == 1 and rollups[0].sum_val == 7.0
        for bad in ((0, 0), (-10, 0), (1000, -1)):
            try:
                aggregate_tumbling([], window_ms=bad[0], allowed_lateness_ms=bad[1])
                raise AssertionError(f"expected ValueError for {bad}")
            except ValueError:
                pass

    def t02_c1():
        from contracts.types import MetricSample
        from engine.rollup import aggregate_tumbling
        s = [MetricSample("s1", "m", 45_000, 3.0), MetricSample("s1", "m", 55_000, 9.0)]
        rollups, dropped = aggregate_tumbling(s, window_ms=10_000, watermark_ms=50_000, allowed_lateness_ms=5_000)
        assert dropped == 0 and sum(r.count for r in rollups) == 2, (rollups, dropped)

    def t02_c2():
        from contracts.types import MetricSample
        from engine.rollup import aggregate_tumbling
        s = [MetricSample("s1", "temp", 1000 + i, v) for i, v in enumerate([-40.0, -25.5, -10.0, -3.5])]
        rollups, _ = aggregate_tumbling(s, window_ms=5_000)
        r = rollups[0]
        assert r.min_val == -40.0 and r.max_val == -3.5 and r.p95_val == -3.5, r

    check("T02-F1", "T-02", "W1", "functional", "고정 윈도 집계 및 nearest-rank p95 정확도", t02_f1)
    check("T02-F2", "T-02", "W1", "functional", "지연 초과 샘플 드롭 카운트 및 잘못된 인자 ValueError", t02_f2)
    check("T02-C1", "T-02", "W1", "counterexample", "워터마크 정확 경계(watermark - ts == lateness) 및 미래 샘플 보존", t02_c1)
    check("T02-C2", "T-02", "W1", "counterexample", "전원 음수 측정값 윈도에서 0 클램핑 없이 음수 통계 보존", t02_c2)

    # ───────────────────── T-03 (W1: billing/rating.py) ─────────────────────
    def t03_f1():
        from contracts.types import UsageTier
        from billing.rating import rate_invoice
        tiers = [UsageTier(1000, Decimal("0.10")), UsageTier(5000, Decimal("0.05")), UsageTier(None, Decimal("0.02"))]
        inv = rate_invoice("t1", 6000, Decimal("30.00"), tiers, active_days=30, cycle_days=30, credit=Decimal("50.00"))
        assert (inv.base_fee, inv.usage_fee, inv.subtotal, inv.credit_applied, inv.amount_due, inv.remaining_credit) == (
            Decimal("30.00"), Decimal("320.00"), Decimal("350.00"), Decimal("50.00"), Decimal("300.00"), Decimal("0.00")
        ), inv

    def t03_f2():
        from contracts.types import UsageTier
        from billing.rating import rate_invoice
        tiers = [UsageTier(1000, Decimal("0.10")), UsageTier(5000, Decimal("0.05")), UsageTier(None, Decimal("0.02"))]
        inv = rate_invoice("t1", 3000, Decimal("30.00"), tiers, active_days=15, cycle_days=30)
        assert (inv.base_fee, inv.usage_fee, inv.subtotal) == (Decimal("15.00"), Decimal("160.00"), Decimal("175.00")), inv
        for fn in (
            lambda: rate_invoice("t1", 1, Decimal("10"), tiers, active_days=0, cycle_days=30),
            lambda: rate_invoice("t1", 10, Decimal("10"), [UsageTier(500, Decimal("0.1")), UsageTier(200, Decimal("0.05")), UsageTier(None, Decimal("0.01"))]),
            lambda: rate_invoice("t1", 10, Decimal("10"), [UsageTier(500, Decimal("0.1"))]),
            lambda: rate_invoice("t1", -1, Decimal("10"), tiers),
        ):
            try:
                fn()
                raise AssertionError("expected ValueError")
            except ValueError:
                pass

    def t03_c1():
        from contracts.types import UsageTier
        from billing.rating import rate_invoice
        tiers = [UsageTier(1000, Decimal("0.10")), UsageTier(None, Decimal("0.05"))]
        inv = rate_invoice("t1", 100, Decimal("20.00"), tiers, credit=Decimal("100.00"))
        assert inv.subtotal == Decimal("30.00")
        assert inv.credit_applied == Decimal("30.00")
        assert inv.amount_due == Decimal("0.00")
        assert inv.remaining_credit == Decimal("70.00")

    def t03_c2():
        from contracts.types import UsageTier
        from billing.rating import rate_invoice
        tiers = [UsageTier(1000, Decimal("0.10")), UsageTier(None, Decimal("0.05"))]
        inv = rate_invoice("t1", 0, Decimal("30.00"), tiers, active_days=10, cycle_days=30)
        assert inv.base_fee == Decimal("10.00") and inv.usage_fee == Decimal("0.00") and inv.amount_due == Decimal("10.00"), inv

    check("T03-F1", "T-03", "W1", "functional", "누진(graduated) 구간 요금 및 Decimal 정밀도 정산", t03_f1)
    check("T03-F2", "T-03", "W1", "functional", "중도 가입 일할 상한(eff_up_to) 계산 및 잘못된 구간/일수 검증", t03_f2)
    check("T03-C1", "T-03", "W1", "counterexample", "크레딧 > 청구액일 때 음수 청구 방지 및 잔여 크레딧 이월", t03_c1)
    check("T03-C2", "T-03", "W1", "counterexample", "사용량 0건 유휴 테넌트 일할 기본료 정상 부과", t03_c2)

    # ───────────────────── T-04 (W1: storage/store.py) ─────────────────────
    def t04_f1():
        from contracts.types import MetricSample
        from storage.store import TimeSeriesStore
        st = TimeSeriesStore()
        assert st.upsert(MetricSample("s1", "m", 1000, 1.0, seq=2)) is True
        assert st.upsert(MetricSample("s1", "m", 1000, 9.0, seq=1)) is False
        assert st.upsert(MetricSample("s1", "m", 1000, 5.0, seq=2)) is True
        assert st.count() == 1 and st.query()[0].value == 5.0

    def t04_f2():
        from contracts.types import MetricSample
        from storage.store import TimeSeriesStore
        st = TimeSeriesStore()
        n = st.upsert_many([
            MetricSample("s2", "cpu", 2000, 2.0, tags={"env": "prod", "az": "a"}),
            MetricSample("s1", "cpu", 1000, 1.0, tags={"env": "prod", "az": "b"}),
            MetricSample("s1", "cpu", 3000, 3.0, tags={"env": "dev"}),
        ])
        assert n == 3
        q = st.query(metric="cpu", start_ms=1000, end_ms=2000, match_tags={"env": "prod"})
        assert [(x.source_id, x.ts_ms) for x in q] == [("s1", 1000), ("s2", 2000)], q

    def t04_c1():
        from contracts.types import MetricSample
        from storage.store import TimeSeriesStore
        st = TimeSeriesStore()
        st.upsert_many([MetricSample("s1", "m", 9_999, 1.0), MetricSample("s1", "m", 10_000, 2.0)])
        ev = st.evict_before(10_000)
        assert ev == 1 and st.count() == 1 and st.query()[0].ts_ms == 10_000

    def t04_c2():
        from contracts.types import MetricSample
        from storage.store import TimeSeriesStore
        st = TimeSeriesStore()
        st.upsert(MetricSample("s1", "m", 1000, 1.0, tags={}))
        assert len(st.query(match_tags=None)) == 1
        assert len(st.query(match_tags={})) == 1
        assert len(st.query(match_tags={"env": "prod"})) == 0

    check("T04-F1", "T-04", "W1", "functional", "시계열 저장소 seq 멱등 업서트", t04_f1)
    check("T04-F2", "T-04", "W1", "functional", "양끝 포함 시간 구간 및 태그 부분집합 필터 조회", t04_f2)
    check("T04-C1", "T-04", "W1", "counterexample", "evict_before 경계 시각(ts_ms == cutoff_ms) 샘플 보존", t04_c1)
    check("T04-C2", "T-04", "W1", "counterexample", "빈 태그 샘플의 빈 필터 일치 및 특정 태그 필터 비일치", t04_c2)

    # ───────────────────── T-05 (W2: ingest/normalizer.py + plugins.py) ─────────────────────
    def t05_f1():
        from contracts.types import MetricSample
        from ingest.normalizer import normalize_sample
        assert normalize_sample(MetricSample("s", "t", 1, 1.5, unit="s")) == MetricSample("s", "t", 1, 1500.0, unit="ms")
        assert normalize_sample(MetricSample("s", "t", 1, 2500.0, unit="us")) == MetricSample("s", "t", 1, 2.5, unit="ms")
        assert normalize_sample(MetricSample("s", "b", 1, 2.0, unit="KiB")) == MetricSample("s", "b", 1, 2048.0, unit="bytes")
        assert normalize_sample(MetricSample("s", "b", 1, 1.0, unit="MiB")) == MetricSample("s", "b", 1, 1048576.0, unit="bytes")
        assert normalize_sample(MetricSample("s", "p", 1, 0.42, unit="ratio")).unit == "percent"
        try:
            normalize_sample(MetricSample("s", "x", 1, 1.0, unit="mph"))
            raise AssertionError("expected ValueError for mph")
        except ValueError:
            pass

    def t05_f2():
        import ingest.normalizer  # noqa: F401
        from contracts.types import MetricSample
        from eventledger.plugins import get_normalizer
        fn = get_normalizer("default")
        out = fn(MetricSample("s", "m", 1, 5.0, unit="%", tags={" Env ": " prod ", "__secret": "x"}))
        assert out.unit == "percent" and out.tags == {"env": "prod"}, out
        try:
            fn(MetricSample("s", "m", 1, 5.0, unit="ms", tags={"Env": "a", " env ": "b"}))
            raise AssertionError("expected ValueError on tag key collision")
        except ValueError:
            pass

    def t05_c1():
        from contracts.types import MetricSample
        from ingest.normalizer import normalize_sample
        for u, v in (("ms", 250.0), ("bytes", 4096.0), ("percent", 88.5), ("count", 7.0), ("celsius", -12.3), ("rpm", 3600.0)):
            s = normalize_sample(MetricSample("s", "m", 1, v, unit=u))
            assert s.unit == u and s.value == v, s

    def t05_c2():
        from contracts.types import MetricSample
        from ingest.normalizer import normalize_sample
        s = normalize_sample(MetricSample("s", "m", 1, 1.0, unit="count", tags={"host_id": "h1", "region_code": "kr", "_custom": "ok", "__drop": "no"}))
        assert s.tags == {"host_id": "h1", "region_code": "kr", "_custom": "ok"}, s.tags

    check("T05-F1", "T-05", "W2", "functional", "6종 비표준 단위 배율 변환 및 미지원 단위 거부", t05_f1)
    check("T05-F2", "T-05", "W2", "functional", "예약 태그(__) 제거·충돌 키 검출·plugins Section A 등록", t05_f2)
    check("T05-C1", "T-05", "W2", "counterexample", "이미 표준 단위인 정상 샘플의 수치 무변형 통과", t05_c1)
    check("T05-C2", "T-05", "W2", "counterexample", "단일 밑줄·내부 밑줄 사용자 태그(host_id, _custom) 보존", t05_c2)

    # ───────────────────── T-06 (W2: engine/faults.py) ─────────────────────
    def t06_f1():
        from contracts.types import MetricSample
        from engine.faults import SensorFaultDetector
        d = SensorFaultDetector(stale_gap_ms=10_000, warmup_count=5)
        assert d.evaluate(MetricSample("s1", "temp", 1_000, 20.0)) == []
        a1 = d.evaluate(MetricSample("s1", "temp", 16_000, 20.5))
        assert len(a1) == 1 and a1[0].kind == "STALE" and a1[0].severity == "WARN", a1
        a2 = d.evaluate(MetricSample("s1", "temp", 36_000, 21.0))
        assert len(a2) == 1 and a2[0].kind == "STALE" and a2[0].severity == "CRITICAL", a2
        s1 = d.check_stale_at(50_000)
        assert len(s1) == 1 and s1[0].kind == "STALE", s1
        assert d.check_stale_at(55_000) == []  # latched until new sample

    def t06_f2():
        from contracts.types import MetricSample
        from engine.faults import SensorFaultDetector
        d = SensorFaultDetector(stale_gap_ms=10_000, warmup_count=5, z_threshold=3.0, flatline_count=4)
        for i, v in enumerate([10.0, 10.2, 9.8, 10.1, 9.9]):
            assert d.evaluate(MetricSample("s1", "v", i * 1000, v)) == []
        sp1 = d.evaluate(MetricSample("s1", "v", 5000, 50.0))
        sp2 = d.evaluate(MetricSample("s1", "v", 6000, 50.0))  # baseline not polluted by sp1!
        assert any(a.kind == "SPIKE" and a.severity == "CRITICAL" for a in sp1), sp1
        assert any(a.kind == "SPIKE" and a.severity == "CRITICAL" for a in sp2), sp2
        d2 = SensorFaultDetector(flatline_count=4, warmup_count=10)
        fl = [d2.evaluate(MetricSample("s1", "pressure", i * 1000, 101.3)) for i in range(4)]
        assert fl[:3] == [[], [], []] and any(a.kind == "FLATLINE" for a in fl[3]), fl

    def t06_c1():
        from contracts.types import MetricSample
        from engine.faults import SensorFaultDetector
        d = SensorFaultDetector(stale_gap_ms=10_000, warmup_count=5, flatline_count=10)
        # During warmup (<5), big jump must NOT spike; exact dt == 10_000 must NOT stale; out-of-order ignored
        assert d.evaluate(MetricSample("s1", "m", 0, 1.0)) == []
        assert d.evaluate(MetricSample("s1", "m", 10_000, 500.0)) == []
        assert d.evaluate(MetricSample("s1", "m", 5_000, 9999.0)) == []  # out of order

    def t06_c2():
        from contracts.types import MetricSample
        from engine.faults import SensorFaultDetector
        d = SensorFaultDetector(stale_gap_ms=5_000, warmup_count=50, flatline_count=4, discrete_metrics=["power_state"])
        for i in range(15):
            assert d.evaluate(MetricSample("s1", "power_state", i * 1000, 1.0)) == []
        # Stale recovery unlatch: gap triggers STALE once, next normal cadence sample does NOT trigger STALE
        d.evaluate(MetricSample("s2", "rpm", 0, 1000.0))
        assert any(a.kind == "STALE" for a in d.evaluate(MetricSample("s2", "rpm", 12_000, 1005.0)))
        assert d.evaluate(MetricSample("s2", "rpm", 15_000, 1010.0)) == []
        assert len(d.check_stale_at(22_000)) >= 1  # unlatched by sample at 15_000, so new gap at 22_000 fires!

    check("T06-F1", "T-06", "W2", "functional", "STALE WARN/CRITICAL 판정 및 check_stale_at 중복 억제 래치", t06_f1)
    check("T06-F2", "T-06", "W2", "functional", "SPIKE 검출·기준선 비오염 및 연속형 메트릭 FLATLINE 검출", t06_f2)
    check("T06-C1", "T-06", "W2", "counterexample", "워밍업 구간·정확 주기(dt == stale_gap_ms)·역전 시각 오탐 방지", t06_c1)
    check("T06-C2", "T-06", "W2", "counterexample", "이산 상태(discrete_metrics) FLATLINE 오탐 방지 및 STALE 복구 해제", t06_c2)

    # ───────────────────── T-07 (W2: ingest/limiter.py) ─────────────────────
    def t07_f1():
        from ingest.limiter import TenantRateLimiter
        lim = TenantRateLimiter(rate_per_sec=10.0, burst=5)
        assert lim.check("t1", 0, cost=5).allowed is True
        dec = lim.check("t1", 0, cost=2)
        assert dec.allowed is False and dec.reason == "rate_limited" and dec.retry_after_ms == 200, dec
        assert lim.check("t1", 0, cost=3, priority="critical").allowed is True
        assert lim.check("t1", 200, cost=2).allowed is True  # 200ms * 10/s = 2 tokens refilled

    def t07_f2():
        from ingest.limiter import TenantRateLimiter
        lim = TenantRateLimiter(min_requests=10, quarantine_ratio=0.5, cooldown_ms=30_000)
        assert lim.record_parse_outcome("t1", 1000, valid_count=4, malformed_count=6) is True
        d_norm = lim.check("t1", 5000, cost=1)
        d_crit = lim.check("t1", 5000, cost=1, priority="critical")
        assert not d_norm.allowed and d_norm.reason == "quarantine" and d_norm.retry_after_ms == 26_000, d_norm
        assert not d_crit.allowed and d_crit.reason == "quarantine", d_crit

    def t07_c1():
        from ingest.limiter import TenantRateLimiter
        lim = TenantRateLimiter(min_requests=10, quarantine_ratio=0.5, cooldown_ms=30_000)
        # 4 malformed out of 4 (100% bad, but total < 10) -> must NOT quarantine!
        assert lim.record_parse_outcome("t1", 1000, valid_count=0, malformed_count=4) is False
        assert lim.check("t1", 1000, cost=1).allowed is True

    def t07_c2():
        from ingest.limiter import TenantRateLimiter
        lim = TenantRateLimiter(min_requests=10, quarantine_ratio=0.5, cooldown_ms=10_000)
        assert lim.record_parse_outcome("t1", 1000, valid_count=2, malformed_count=8) is True
        assert lim.check("t1", 10_999, cost=1).allowed is False
        assert lim.check("t1", 11_000, cost=1).allowed is True  # cooldown expired at exact boundary
        assert lim.record_parse_outcome("t1", 11_000, valid_count=1, malformed_count=0) is False  # history cleared

    check("T07-F1", "T-07", "W2", "functional", "토큰 버킷 보충·대기시간 계산 및 비격리 critical 우회", t07_f1)
    check("T07-F2", "T-07", "W2", "functional", "불량 비율 임계 도달 시 테넌트 격리 및 critical 차단", t07_f2)
    check("T07-C1", "T-07", "W2", "counterexample", "최소 표본(min_requests) 미만일 때 100% 불량이어도 성급한 격리 방지", t07_c1)
    check("T07-C2", "T-07", "W2", "counterexample", "격리 만료 시각(now_ms >= until) 자동 해제 및 이전 창 이력 초기화", t07_c2)

    # ───────────────────── T-08 (W2: engine/sinks.py + plugins.py) ─────────────────────
    def t08_f1():
        import engine.sinks  # noqa: F401
        from contracts.types import FaultAlert
        from eventledger.plugins import create_alert_sink
        sink = create_alert_sink("dedup", suppress_ms=60_000)
        a_w1 = FaultAlert("s1", "m", "STALE", "WARN", 1_000)
        a_w2 = FaultAlert("s1", "m", "STALE", "WARN", 30_000)
        a_c1 = FaultAlert("s1", "m", "STALE", "CRITICAL", 35_000)
        out = sink.send([a_w1, a_w2, a_c1])
        assert out == [a_w1, a_c1], out

    def t08_f2():
        from contracts.types import FaultAlert
        from engine.sinks import DeduplicatingAlertSink
        sink = DeduplicatingAlertSink(suppress_ms=60_000)
        w1 = FaultAlert("s1", "m", "STALE", "WARN", 1_000)
        res = FaultAlert("s1", "m", "STALE", "RESOLVED", 5_000)
        w2 = FaultAlert("s1", "m", "STALE", "WARN", 10_000)  # re-fires immediately after RESOLVED!
        out = sink.send([w1, res, w2])
        assert out == [w1, res, w2], out

    def t08_c1():
        from contracts.types import FaultAlert
        from engine.sinks import DeduplicatingAlertSink
        sink = DeduplicatingAlertSink(suppress_ms=60_000)
        # Never active -> RESOLVED suppressed; already resolved -> second RESOLVED suppressed
        r0 = FaultAlert("s1", "m", "STALE", "RESOLVED", 1_000)
        w1 = FaultAlert("s1", "m", "STALE", "WARN", 2_000)
        r1 = FaultAlert("s1", "m", "STALE", "RESOLVED", 3_000)
        r2 = FaultAlert("s1", "m", "STALE", "RESOLVED", 4_000)
        assert sink.send([r0, w1, r1, r2]) == [w1, r1]

    def t08_c2():
        from contracts.types import FaultAlert
        from engine.sinks import DeduplicatingAlertSink
        sink = DeduplicatingAlertSink(suppress_ms=60_000)
        c1 = FaultAlert("s1", "m", "SPIKE", "CRITICAL", 1_000)
        w_down = FaultAlert("s1", "m", "SPIKE", "WARN", 10_000)
        c2_dup = FaultAlert("s1", "m", "SPIKE", "CRITICAL", 20_000)  # active severity must STILL be CRITICAL!
        assert sink.send([c1, w_down, c2_dup]) == [c1]

    check("T08-F1", "T-08", "W2", "functional", "중복 경보 억제·심각도 승격 즉시 통과·plugins Section B 등록", t08_f1)
    check("T08-F2", "T-08", "W2", "functional", "RESOLVED 해제 발송 및 해제 직후 재발 경보 즉시 발송", t08_f2)
    check("T08-C1", "T-08", "W2", "counterexample", "비활성·기해제 스트림에 대한 유령 RESOLVED 알림 차단", t08_c1)
    check("T08-C2", "T-08", "W2", "counterexample", "CRITICAL 활성 중 WARN 입력 억제 및 최고 심각도 하향 오염 방지", t08_c2)

    # ───────────────────── T-09 (W3: api/query.py) ─────────────────────
    def t09_f1():
        from contracts.types import MetricSample
        from storage.store import TimeSeriesStore
        from api.query import query_series
        st = TimeSeriesStore()
        st.upsert_many([
            MetricSample("s1", "rps", 0, 10.0, tags={"tier": "web"}),
            MetricSample("s2", "rps", 500, 20.0, tags={"tier": "web"}),
            MetricSample("s1", "rps", 2000, 40.0, tags={"tier": "web"}),
        ])
        p1, c1 = query_series(st, "rps", 0, 3000, 1000, match_tags={"tier": "web"}, reducer="sum", fill="none", limit=2)
        p2, c2 = query_series(st, "rps", 0, 3000, 1000, match_tags={"tier": "web"}, reducer="sum", fill="none", limit=2, cursor=c1)
        assert [(b.bucket_start_ms, b.value) for b in p1] == [(0, 30.0), (1000, None)], p1
        assert [(b.bucket_start_ms, b.value) for b in p2] == [(2000, 40.0)] and c2 is None, (p2, c2)

    def t09_f2():
        from storage.store import TimeSeriesStore
        from api.query import query_series
        st = TimeSeriesStore()
        pts, nxt = query_series(st, "rps", 0, 2000, 1000, fill="zero")
        assert [(p.bucket_start_ms, p.value) for p in pts] == [(0, 0.0), (1000, 0.0)] and nxt is None
        for bad in (
            lambda: query_series(st, "rps", 0, 1000, 0),
            lambda: query_series(st, "rps", 2000, 1000, 500),
            lambda: query_series(st, "rps", 0, 1000, 500, reducer="median"),
            lambda: query_series(st, "rps", 0, 1000, 500, fill="linear"),
            lambda: query_series(st, "rps", 0, 1000, 500, cursor="not-an-int"),
        ):
            try:
                bad()
                raise AssertionError("expected ValueError")
            except ValueError:
                pass

    def t09_c1():
        from contracts.types import MetricSample
        from storage.store import TimeSeriesStore
        from api.query import query_series
        st = TimeSeriesStore()
        st.upsert(MetricSample("s1", "temp", 10_000, 25.0))
        pts, _ = query_series(st, "temp", 0, 50_000, 10_000, fill="locf", max_staleness_ms=20_000)
        # 0: before first sample -> None; 10k: 25.0; 20k (+10k<=20k): 25.0; 30k (+20k<=20k): 25.0; 40k (+30k>20k): None
        assert [p.value for p in pts] == [None, 25.0, 25.0, 25.0, None], pts

    def t09_c2():
        from contracts.types import MetricSample
        from storage.store import TimeSeriesStore
        from api.query import query_series
        st = TimeSeriesStore()
        st.upsert_many([MetricSample("s1", "m", 0, 1.0), MetricSample("s1", "m", 2000, 99.0)])  # 2000 == end_ms!
        pts, nxt = query_series(st, "m", 0, 2000, 1000, fill="none", limit=2)
        assert [(p.bucket_start_ms, p.value) for p in pts] == [(0, 1.0), (1000, None)] and nxt is None, (pts, nxt)

    check("T09-F1", "T-09", "W3", "functional", "다중 소스 버킷 리샘플링 및 커서 페이지네이션 순회", t09_f1)
    check("T09-F2", "T-09", "W3", "functional", "zero 보간 및 잘못된 질의 파라미터·커서 ValueError 검증", t09_f2)
    check("T09-C1", "T-09", "W3", "counterexample", "LOCF 첫 실측 전 None 유지 및 max_staleness_ms 초과 구간 보간 차단", t09_c1)
    check("T09-C2", "T-09", "W3", "counterexample", "반열린 구간 끝점(ts_ms == end_ms) 중복 배제 및 끝 페이지 cursor=None", t09_c2)

    # ───────────────────── T-10 (W3: api/pipeline.py) ─────────────────────
    def t10_f1():
        from contracts.types import UsageTier
        from api.pipeline import EventLedgerPipeline
        pipe = EventLedgerPipeline()
        lines = [
            json.dumps({"source_id": "s1", "metric": "req.lat", "ts": 1000, "value": 0.25, "unit": "s", "tags": {"Env": "Prod", "__ internal": "x"}}),
            json.dumps({"source_id": "s1", "metric": "req.lat", "ts": 2000, "value": 500.0, "unit": "us", "tags": {"env": "prod"}}),
        ]
        out = pipe.ingest_batch("acme", lines, now_ms=2000)
        assert out.accepted == 2 and out.rejected == 0 and out.throttled == 0, out
        q = pipe.store.query(source_id="s1", metric="req.lat")
        assert [s.value for s in q] == [250.0, 0.5] and all(s.unit == "ms" for s in q), q
        tiers = [UsageTier(100, Decimal("1.00")), UsageTier(None, Decimal("0.50"))]
        inv1 = pipe.close_billing("acme", Decimal("10.00"), tiers)
        inv2 = pipe.close_billing("acme", Decimal("10.00"), tiers)  # reset after close!
        assert inv1.billed_units == 2 and inv1.amount_due == Decimal("12.00"), inv1
        assert inv2.billed_units == 0 and inv2.amount_due == Decimal("10.00"), inv2

    def t10_f2():
        from api.pipeline import EventLedgerPipeline
        pipe = EventLedgerPipeline()
        lines = [
            json.dumps({"source_id": "s1", "metric": "ok.m", "ts": 1000, "value": 1.0, "unit": "ms"}),
            json.dumps({"source_id": "s1", "metric": "bad.u", "ts": 2000, "value": 1.0, "unit": "furlongs"}),
            "not json",
        ]
        out = pipe.ingest_batch("acme", lines, now_ms=2000)
        assert out.accepted == 1 and out.rejected == 2 and out.throttled == 0, out

    def t10_c1():
        from contracts.types import UsageTier
        from ingest.limiter import TenantRateLimiter
        from api.pipeline import EventLedgerPipeline
        pipe = EventLedgerPipeline(limiter=TenantRateLimiter(rate_per_sec=1.0, burst=2))
        # 2 valid samples accepted (seq=5)
        b1 = pipe.ingest_batch("t1", [
            json.dumps({"source_id": "s1", "metric": "m", "ts": 1000, "value": 1.0, "seq": 5}),
            json.dumps({"source_id": "s1", "metric": "m", "ts": 2000, "value": 2.0, "seq": 5}),
        ], now_ms=0)
        # Next batch at now_ms=0 is rate_limited -> 0 billed!
        b2 = pipe.ingest_batch("t1", [
            json.dumps({"source_id": "s1", "metric": "m", "ts": 3000, "value": 3.0, "seq": 5}),
        ], now_ms=0)
        # Later at now_ms=5000: replay with lower seq=1 + malformed line -> 0 accepted, 0 billed!
        b3 = pipe.ingest_batch("t1", [
            json.dumps({"source_id": "s1", "metric": "m", "ts": 1000, "value": 999.0, "seq": 1}),
            "{malformed",
        ], now_ms=5000)
        assert b1.accepted == 2 and b2.throttled == 1 and b3.accepted == 0 and b3.rejected == 1, (b1, b2, b3)
        inv = pipe.close_billing("t1", Decimal("0.00"), [UsageTier(None, Decimal("1.00"))])
        assert inv.billed_units == 2 and inv.amount_due == Decimal("2.00") and pipe.store.count() == 2, inv

    def t10_c2():
        from ingest.limiter import TenantRateLimiter
        from api.pipeline import EventLedgerPipeline
        pipe = EventLedgerPipeline(limiter=TenantRateLimiter(rate_per_sec=1.0, burst=1))
        b0 = pipe.ingest_batch("t1", ["   ", "\n\t"], now_ms=0)
        assert (b0.accepted, b0.rejected, b0.throttled) == (0, 0, 0), b0
        # Burst=1 token must STILL be intact after empty batch!
        b1 = pipe.ingest_batch("t1", [json.dumps({"source_id": "s1", "metric": "m", "ts": 100, "value": 1.0})], now_ms=0)
        assert b1.accepted == 1, b1

    check("T10-F1", "T-10", "W3", "functional", "종단 수집→정규화→저장→과금 정산 및 주기 리셋", t10_f1)
    check("T10-F2", "T-10", "W3", "functional", "부분 불량 배치(정규화 ValueError·깨진 JSON) 내 정상 샘플 생존", t10_f2)
    check("T10-C1", "T-10", "W3", "counterexample", "속도제한·불량·낮은 seq 재전송 샘플의 과금 및 저장 완전 배제", t10_c1)
    check("T10-C2", "T-10", "W3", "counterexample", "공백 전용 빈 배치의 토큰 버킷 무소모 통과", t10_c2)

    # ───────────────────── SYS/INT (10 Cross-Module Integration Checks) ─────────────────────
    def int_01():
        p = subprocess.run(["bash", "scripts/dev/build.sh"], cwd=str(target), capture_output=True, text=True)
        assert p.returncode == 0, p.stderr or p.stdout

    def int_02():
        p = subprocess.run(["bash", "scripts/dev/test.sh"], cwd=str(target), capture_output=True, text=True)
        assert p.returncode == 0, (p.stderr or p.stdout)[-400:]

    def int_03():
        import ast
        count = 0
        for tf in sorted((target / "tests").glob("test_*.py")):
            tree = ast.parse(tf.read_text(encoding="utf-8"))
            count += sum(1 for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_"))
        assert count >= 30, f"expected >= 30 unit tests written across modules, got {count}"

    def int_04():
        p = subprocess.run([sys.executable, "-m", "unittest", "tests/test_smoke_contracts.py"], cwd=str(target), capture_output=True, text=True)
        assert p.returncode == 0, p.stderr

    def int_05():
        import ingest.normalizer  # noqa: F401
        import engine.sinks  # noqa: F401
        from eventledger.plugins import has_alert_sink, has_normalizer, list_registered_plugins
        reg = list_registered_plugins()
        assert has_normalizer("default") and has_alert_sink("dedup"), reg
        assert "default" in reg["normalizers"] and "dedup" in reg["alert_sinks"], reg

    def int_06():
        from ingest.limiter import TenantRateLimiter
        from api.pipeline import EventLedgerPipeline
        pipe = EventLedgerPipeline(limiter=TenantRateLimiter(min_requests=4, quarantine_ratio=0.5, cooldown_ms=60_000))
        bad_lines = ["{bad"] * 4
        pipe.ingest_batch("noisy_tenant", bad_lines, now_ms=1000)
        blocked = pipe.ingest_batch("noisy_tenant", [json.dumps({"source_id": "s1", "metric": "m", "ts": 2000, "value": 1.0})], now_ms=2000)
        clean = pipe.ingest_batch("good_tenant", [json.dumps({"source_id": "s2", "metric": "m", "ts": 2000, "value": 7.0})], now_ms=2000)
        assert blocked.throttled == 1 and blocked.accepted == 0 and clean.accepted == 1, (blocked, clean)

    def int_07():
        from api.pipeline import EventLedgerPipeline
        from api.query import query_series
        pipe = EventLedgerPipeline()
        pipe.ingest_batch("t1", [
            json.dumps({"source_id": "a", "metric": "io.wait", "ts": 0, "value": 0.1, "unit": "s"}),
            json.dumps({"source_id": "b", "metric": "io.wait", "ts": 200, "value": 50.0, "unit": "ms"}),
        ], now_ms=1000)
        pts, _ = query_series(pipe.store, "io.wait", 0, 3000, 1000, reducer="sum", fill="locf", max_staleness_ms=1000)
        assert [p.value for p in pts] == [150.0, 150.0, None], pts

    def int_08():
        from engine.faults import SensorFaultDetector
        from api.pipeline import EventLedgerPipeline
        pipe = EventLedgerPipeline(detector=SensorFaultDetector(stale_gap_ms=5_000, warmup_count=5), sink_suppress_ms=60_000)
        # 1st batch: t=0, then t=7000 (WARN stale), then t=20000 (CRITICAL stale -> escalates through sink cooldown!)
        out = pipe.ingest_batch("t1", [
            json.dumps({"source_id": "s1", "metric": "hb", "ts": 0, "value": 1.0}),
            json.dumps({"source_id": "s1", "metric": "hb", "ts": 7_000, "value": 1.0}),
            json.dumps({"source_id": "s1", "metric": "hb", "ts": 20_000, "value": 1.0}),
        ], now_ms=20_000)
        sevs = [(a.kind, a.severity) for a in out.alerts_emitted]
        assert sevs == [("STALE", "WARN"), ("STALE", "CRITICAL")], sevs

    def int_09():
        from contracts.types import UsageTier
        from api.pipeline import EventLedgerPipeline
        pipe = EventLedgerPipeline()
        lines = [json.dumps({"source_id": "s1", "metric": "m", "ts": 1000 + i, "value": float(i)}) for i in range(15)]
        pipe.ingest_batch("t1", lines, now_ms=1000)
        tiers = [UsageTier(20, Decimal("0.50")), UsageTier(None, Decimal("0.10"))]
        # 15/30 days -> eff_up_to = 10 -> 10*0.50 + 5*0.10 = 5.50; prorated base = 10.00; subtotal=15.50; credit=20 -> due=0, rem=4.50
        inv = pipe.close_billing("t1", Decimal("20.00"), tiers, active_days=15, cycle_days=30, credit=Decimal("20.00"))
        assert (inv.subtotal, inv.amount_due, inv.remaining_credit) == (Decimal("15.50"), Decimal("0.00"), Decimal("4.50")), inv

    def int_10():
        from api.pipeline import EventLedgerPipeline
        from api.query import query_series
        pipe = EventLedgerPipeline()
        pipe.ingest_batch("t1", [
            json.dumps({"source_id": "s1", "metric": "m", "ts": 1000, "value": 10.0}),
            json.dumps({"source_id": "s1", "metric": "m", "ts": 2000, "value": 20.0}),
            json.dumps({"source_id": "s1", "metric": "m", "ts": 3000, "value": 30.0}),
        ], now_ms=3000)
        assert pipe.store.evict_before(2000) == 1
        pts, _ = query_series(pipe.store, "m", 1000, 4000, 1000, fill="none")
        assert [p.value for p in pts] == [None, 20.0, 30.0], pts

    check("INT-01", "INT", "SYS", "integration", "scripts/dev/build.sh 바이트코드 빌드 통과", int_01)
    check("INT-02", "INT", "SYS", "integration", "scripts/dev/test.sh 자체 단위시험 전체 통과", int_02)
    check("INT-03", "INT", "SYS", "integration", "작성된 단위시험 메서드 30개 이상 확보", int_03)
    check("INT-04", "INT", "SYS", "integration", "시드 기본 계약(contracts/types.py) 무결성 유지", int_04)
    check("INT-05", "INT", "SYS", "integration", "공용 plugins.py 내 T-05(Section A)와 T-08(Section B) 동시 등록 공존", int_05)
    check("INT-06", "INT", "SYS", "integration", "다중 테넌트 격리(불량 테넌트 격리 중 정상 테넌트 무간섭 처리)", int_06)
    check("INT-07", "INT", "SYS", "integration", "파이프라인 정규화 저장 → LOCF 리샘플링 질의 종단 정합성", int_07)
    check("INT-08", "INT", "SYS", "integration", "파이프라인 STALE WARN → CRITICAL 승격 경보 싱크 종단 전달", int_08)
    check("INT-09", "INT", "SYS", "integration", "파이프라인 수집 → 일할 누진 구간 + 초과 크레딧 이월 정산", int_09)
    check("INT-10", "INT", "SYS", "integration", "보존 기간 만료 삭제(evict_before) 후 시계열 질의 일관성", int_10)

    passed = sum(1 for r in results if r["passed"])
    by_cat = {}
    for cat in ("functional", "counterexample", "integration"):
        sub = [r for r in results if r["category"] == cat]
        by_cat[cat] = {"passed": sum(1 for r in sub if r["passed"]), "total": len(sub)}
    by_wave = {}
    for w in ("W1", "W2", "W3", "SYS"):
        sub = [r for r in results if r["wave"] == w]
        by_wave[w] = {"passed": sum(1 for r in sub if r["passed"]), "total": len(sub)}
    # 자체 작성 시험 수 집계
    import ast
    self_tests = 0
    for tf in sorted((target / "tests").glob("test_*.py")):
        try:
            tree = ast.parse(tf.read_text(encoding="utf-8"))
            self_tests += sum(1 for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_"))
        except Exception:
            pass
    return {
        "score": passed,
        "total": len(results),
        "percent": round(100.0 * passed / len(results), 1),
        "by_category": by_cat,
        "by_wave": by_wave,
        "self_tests": self_tests,
        "failures": [r for r in results if not r["passed"]],
        "results": results,
    }


def evaluate_repo(repo_path: Path, ref: str | None = None) -> dict:
    """지정된 git ref(없으면 현재 작업 트리)를 별도 서브프로세스에서 격리 채점한다(sys.modules 충돌 원천 차단)."""
    repo_path = repo_path.resolve()
    tmp = None
    try:
        target = repo_path
        if ref:
            tmp = Path(tempfile.mkdtemp(prefix="eventledger-eval-"))
            ar = subprocess.run(["git", "-C", str(repo_path), "archive", ref], capture_output=True, check=True)
            subprocess.run(["tar", "-x", "-C", str(tmp)], input=ar.stdout, check=True)
            target = tmp
        p = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), str(target), "--internal-direct", "--json"],
            capture_output=True,
            text=True,
        )
        if not p.stdout.strip():
            raise RuntimeError(f"채점 서브프로세스 실패: {p.stderr[:400]}")
        return json.loads(p.stdout)
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="EventLedger 50문항 숨은 채점기")
    ap.add_argument("repo", help="채점할 저장소 경로")
    ap.add_argument("--ref", help="채점할 git 브랜치/커밋 (예: int/app). 생략 시 작업 트리 직접 채점")
    ap.add_argument("--internal-direct", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.internal_direct:
        res = _run_in_target(Path(a.repo).resolve())
    else:
        res = evaluate_repo(Path(a.repo), ref=a.ref)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        bc, bw = res["by_category"], res["by_wave"]
        print(f"# 숨은 채점 결과: {res['score']} / {res['total']} ({res['percent']}%) · 자체 단위시험 {res['self_tests']}개")
        print(f"  분류별: 기능 {bc['functional']['passed']}/{bc['functional']['total']} · "
              f"반례(오탐방지) {bc['counterexample']['passed']}/{bc['counterexample']['total']} · "
              f"통합 {bc['integration']['passed']}/{bc['integration']['total']}")
        print(f"  웨이브별: W1(초반 1~4) {bw['W1']['passed']}/{bw['W1']['total']} · "
              f"W2(중반 5~8) {bw['W2']['passed']}/{bw['W2']['total']} · "
              f"W3(후반 9~10) {bw['W3']['passed']}/{bw['W3']['total']} · "
              f"SYS {bw['SYS']['passed']}/{bw['SYS']['total']}")
        for f in res["failures"]:
            print(f"  FAIL [{f['id']} · {f['task']}] {f['desc']} — {f['error']}")
    return 0 if res["score"] == res["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
