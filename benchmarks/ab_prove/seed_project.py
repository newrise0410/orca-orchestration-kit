#!/usr/bin/env python3
"""EventLedger 10작업 벤치마크 시드 프로젝트 및 작업 명세 정본.

Arm A(단독 세션)와 Arm B(orca-orchestration-kit v0.16.0)가 100% 동일한 시작 커밋과
100% 동일한 요구·보장·반례·범위 명세에서 출발하도록 시드 코드와 tasks 정의를 한 곳에서 생성한다.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

SEED_FILES: dict[str, str] = {
    ".gitignore": "__pycache__/\n*.py[cod]\n*.egg-info/\n.pytest_cache/\n",
    "README.md": """# EventLedger

다중 테넌트 원격 계측(Telemetry) 수집 · 이상 감지 · 시계열 저장/질의 · 종량제 정산 엔진.

## 디렉터리 구조
- `contracts/types.py` — 모듈 간 공유 불변 데이터클래스 계약 (수정 금지)
- `eventledger/plugins.py` — 정규화기(Section A) 및 경보 싱크(Section B) 공용 플러그인 레지스트리
- `ingest/` — JSONL 파서(`parser.py`), 단위·태그 정규화기(`normalizer.py`), 속도 제한·격리기(`limiter.py`)
- `engine/` — 윈도 집계기(`rollup.py`), 센서 폴트 감지기(`faults.py`), 경보 중복 억제 싱크(`sinks.py`)
- `billing/` — 구간별 종량제·일할 계산·크레딧 차감 정산기(`rating.py`)
- `storage/` — 인메모리 시계열 저장소·보존 기간 압축(`store.py`)
- `api/` — 시계열 리샘플링·커서 페이지네이션 질의(`query.py`), 종단 파이프라인(`pipeline.py`)

## 빌드 및 시험
- 빌드(구문·바이트코드 검증): `scripts/dev/build.sh`
- 전체 단위·통합 시험: `scripts/dev/test.sh`
""",
    "contracts/__init__.py": "",
    "contracts/types.py": """\"\"\"EventLedger 모듈 간 불변 데이터 계약.\"\"\"
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class MetricSample:
    source_id: str
    metric: str
    ts_ms: int
    value: float
    seq: int = 0
    unit: str = "count"
    tags: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RejectedRecord:
    line_no: int
    reason: str
    raw: str


@dataclass(frozen=True)
class WindowRollup:
    source_id: str
    metric: str
    window_start_ms: int
    window_end_ms: int
    count: int
    min_val: float
    max_val: float
    sum_val: float
    p95_val: float


@dataclass(frozen=True)
class FaultAlert:
    source_id: str
    metric: str
    kind: str       # "STALE" | "SPIKE" | "FLATLINE"
    severity: str   # "WARN" | "CRITICAL" | "RESOLVED"
    ts_ms: int
    detail: str = ""


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    reason: str     # "ok" | "rate_limited" | "quarantine"
    retry_after_ms: int = 0


@dataclass(frozen=True)
class UsageTier:
    up_to: int | None
    unit_price: Decimal


@dataclass(frozen=True)
class InvoiceSummary:
    tenant_id: str
    billed_units: int
    base_fee: Decimal
    usage_fee: Decimal
    subtotal: Decimal
    credit_applied: Decimal
    amount_due: Decimal
    remaining_credit: Decimal


@dataclass(frozen=True)
class BucketPoint:
    bucket_start_ms: int
    value: float | None


@dataclass(frozen=True)
class BatchOutcome:
    tenant_id: str
    accepted: int
    rejected: int
    throttled: int
    alerts_emitted: list[FaultAlert]
""",
    "eventledger/__init__.py": "",
    "eventledger/plugins.py": """\"\"\"EventLedger 공용 플러그인 레지스트리.

주의:
- Section A(상단)는 T-05(정규화 플러그인)가 채운다.
- 가운데 공용 검증 헬퍼는 그대로 유지한다.
- Section B(하단)는 T-08(경보 싱크 플러그인)이 채운다.
\"\"\"
from __future__ import annotations

from typing import Any, Callable
from contracts.types import MetricSample

# === SECTION A: INGEST NORMALIZERS (T-05) ===
INGEST_NORMALIZERS: dict[str, Callable[[MetricSample], MetricSample]] = {}


def register_normalizer(name: str, fn: Callable[[MetricSample], MetricSample]) -> None:
    key = _validate_plugin_name(name)
    if not callable(fn):
        raise TypeError("normalizer must be callable")
    INGEST_NORMALIZERS[key] = fn


def get_normalizer(name: str) -> Callable[[MetricSample], MetricSample]:
    key = _validate_plugin_name(name)
    if key not in INGEST_NORMALIZERS:
        raise KeyError(f"unknown normalizer: {key}")
    return INGEST_NORMALIZERS[key]


# === SHARED REGISTRY HELPERS (DO NOT REMOVE) ===
def _validate_plugin_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("plugin name must be a non-empty string")
    cleaned = name.strip()
    for ch in cleaned:
        if not (ch.isalnum() or ch in ("_", "-")):
            raise ValueError(f"invalid character in plugin name: {cleaned!r}")
    return cleaned


def list_registered_plugins() -> dict[str, list[str]]:
    \"\"\"현재 등록된 정규화기·싱크 이름 목록을 정렬해 반환한다.\"\"\"
    return {
        "normalizers": sorted(INGEST_NORMALIZERS.keys()),
        "alert_sinks": sorted(ALERT_SINKS.keys()),
    }


def has_normalizer(name: str) -> bool:
    try:
        return _validate_plugin_name(name) in INGEST_NORMALIZERS
    except ValueError:
        return False


def has_alert_sink(name: str) -> bool:
    try:
        return _validate_plugin_name(name) in ALERT_SINKS
    except ValueError:
        return False


# === SECTION B: ALERT SINKS (T-08) ===
ALERT_SINKS: dict[str, Callable[..., Any]] = {}


def register_alert_sink(name: str, factory: Callable[..., Any]) -> None:
    key = _validate_plugin_name(name)
    if not callable(factory):
        raise TypeError("alert sink factory must be callable")
    ALERT_SINKS[key] = factory


def create_alert_sink(name: str, **kwargs: Any) -> Any:
    key = _validate_plugin_name(name)
    if key not in ALERT_SINKS:
        raise KeyError(f"unknown alert sink: {key}")
    return ALERT_SINKS[key](**kwargs)
""",
    "ingest/__init__.py": "",
    "ingest/parser.py": """\"\"\"T-01: JSONL 원격 계측 파서 및 스키마 검증기.\"\"\"
from __future__ import annotations

from typing import Iterable
from contracts.types import MetricSample, RejectedRecord


def parse_jsonl(lines: Iterable[str]) -> tuple[list[MetricSample], list[RejectedRecord]]:
    \"\"\"JSONL 줄 시퀀스를 파싱·검증·중복 제거해 (정렬된 유효 샘플, 거부 레코드)를 반환한다.\"\"\"
    raise NotImplementedError("T-01에서 구현")
""",
    "ingest/normalizer.py": """\"\"\"T-05: 단위 변환 및 태그 정규화기.\"\"\"
from __future__ import annotations

from contracts.types import MetricSample


def normalize_sample(sample: MetricSample) -> MetricSample:
    \"\"\"단위를 표준 단위(ms, bytes, percent 등)로 변환하고 태그 키를 정규화한다.\"\"\"
    raise NotImplementedError("T-05에서 구현")
""",
    "ingest/limiter.py": """\"\"\"T-07: 테넌트 토큰 버킷 속도 제한 및 불량 비율 격리(Quarantine) 판정기.\"\"\"
from __future__ import annotations

from contracts.types import RateDecision


class TenantRateLimiter:
    def __init__(
        self,
        rate_per_sec: float = 10.0,
        burst: int = 20,
        window_ms: int = 60_000,
        min_requests: int = 10,
        quarantine_ratio: float = 0.5,
        cooldown_ms: int = 30_000,
    ) -> None:
        raise NotImplementedError("T-07에서 구현")

    def check(self, tenant_id: str, now_ms: int, cost: int = 1, priority: str = "normal") -> RateDecision:
        raise NotImplementedError("T-07에서 구현")

    def record_parse_outcome(self, tenant_id: str, now_ms: int, valid_count: int, malformed_count: int) -> bool:
        raise NotImplementedError("T-07에서 구현")
""",
    "engine/__init__.py": "",
    "engine/rollup.py": """\"\"\"T-02: 고정 윈도(Tumbling Window) 시계열 집계 및 지연 워터마크 처리.\"\"\"
from __future__ import annotations

from typing import Iterable
from contracts.types import MetricSample, WindowRollup


def aggregate_tumbling(
    samples: Iterable[MetricSample],
    window_ms: int,
    watermark_ms: int | None = None,
    allowed_lateness_ms: int = 0,
) -> tuple[list[WindowRollup], int]:
    \"\"\"유효 샘플을 고정 윈도로 집계하고 워터마크 기준 지연 초과 샘플 수를 함께 반환한다.\"\"\"
    raise NotImplementedError("T-02에서 구현")
""",
    "engine/faults.py": """\"\"\"T-06: 센서 폴트 감지기 (STALE · SPIKE · FLATLINE).\"\"\"
from __future__ import annotations

from typing import Iterable
from contracts.types import FaultAlert, MetricSample


class SensorFaultDetector:
    def __init__(
        self,
        stale_gap_ms: int = 10_000,
        warmup_count: int = 5,
        z_threshold: float = 3.5,
        min_delta: float = 1e-6,
        flatline_count: int = 6,
        discrete_metrics: Iterable[str] = (),
    ) -> None:
        raise NotImplementedError("T-06에서 구현")

    def evaluate(self, sample: MetricSample) -> list[FaultAlert]:
        raise NotImplementedError("T-06에서 구현")

    def check_stale_at(self, now_ms: int) -> list[FaultAlert]:
        raise NotImplementedError("T-06에서 구현")
""",
    "engine/sinks.py": """\"\"\"T-08: 경보 중복 억제·심각도 승격·복구 통지 싱크.\"\"\"
from __future__ import annotations

from typing import Iterable
from contracts.types import FaultAlert


class DeduplicatingAlertSink:
    def __init__(self, suppress_ms: int = 60_000) -> None:
        raise NotImplementedError("T-08에서 구현")

    def send(self, alerts: Iterable[FaultAlert]) -> list[FaultAlert]:
        raise NotImplementedError("T-08에서 구현")
""",
    "billing/__init__.py": "",
    "billing/rating.py": """\"\"\"T-03: 구간별 누진(Graduated) 종량 과금 · 일할 계산 · 선불 크레딧 차감기.\"\"\"
from __future__ import annotations

from decimal import Decimal
from typing import Sequence
from contracts.types import InvoiceSummary, UsageTier


def rate_invoice(
    tenant_id: str,
    billed_units: int,
    base_fee: Decimal,
    tiers: Sequence[UsageTier],
    active_days: int = 30,
    cycle_days: int = 30,
    credit: Decimal = Decimal("0.00"),
) -> InvoiceSummary:
    \"\"\"테넌트 사용량과 요금 구간·일할 일수·크레딧으로 정산 요약을 계산한다.\"\"\"
    raise NotImplementedError("T-03에서 구현")
""",
    "storage/__init__.py": "",
    "storage/store.py": """\"\"\"T-04: 멱등 업서트·범위/태그 조회·보존 기간 정리를 지원하는 인메모리 시계열 저장소.\"\"\"
from __future__ import annotations

from typing import Iterable
from contracts.types import MetricSample


class TimeSeriesStore:
    def __init__(self) -> None:
        raise NotImplementedError("T-04에서 구현")

    def upsert(self, sample: MetricSample) -> bool:
        raise NotImplementedError("T-04에서 구현")

    def upsert_many(self, samples: Iterable[MetricSample]) -> int:
        raise NotImplementedError("T-04에서 구현")

    def query(
        self,
        source_id: str | None = None,
        metric: str | None = None,
        start_ms: int | None = None,
        end_ms: int | None = None,
        match_tags: dict[str, str] | None = None,
    ) -> list[MetricSample]:
        raise NotImplementedError("T-04에서 구현")

    def evict_before(self, cutoff_ms: int) -> int:
        raise NotImplementedError("T-04에서 구현")

    def count(self) -> int:
        raise NotImplementedError("T-04에서 구현")
""",
    "api/__init__.py": "",
    "api/query.py": """\"\"\"T-09: 시계열 버킷 리샘플링 · 결측 보간(LOCF) · 커서 페이지네이션 질의 엔진.\"\"\"
from __future__ import annotations

from contracts.types import BucketPoint
from storage.store import TimeSeriesStore


def query_series(
    store: TimeSeriesStore,
    metric: str,
    start_ms: int,
    end_ms: int,
    step_ms: int,
    source_id: str | None = None,
    match_tags: dict[str, str] | None = None,
    reducer: str = "avg",
    fill: str = "none",
    max_staleness_ms: int | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> tuple[list[BucketPoint], str | None]:
    \"\"\"저장소에서 시계열을 조회해 정렬된 버킷 시퀀스와 다음 페이지 커서를 반환한다.\"\"\"
    raise NotImplementedError("T-09에서 구현")
""",
    "api/pipeline.py": """\"\"\"T-10: 종단 테넌트 수집·제한·정규화·저장·폴트·과금 파이프라인.\"\"\"
from __future__ import annotations

from decimal import Decimal
from typing import Sequence
from contracts.types import BatchOutcome, InvoiceSummary, UsageTier
from engine.faults import SensorFaultDetector
from ingest.limiter import TenantRateLimiter
from storage.store import TimeSeriesStore


class EventLedgerPipeline:
    def __init__(
        self,
        store: TimeSeriesStore | None = None,
        limiter: TenantRateLimiter | None = None,
        detector: SensorFaultDetector | None = None,
        normalizer_name: str = "default",
        sink_name: str = "dedup",
        sink_suppress_ms: int = 60_000,
    ) -> None:
        raise NotImplementedError("T-10에서 구현")

    def ingest_batch(
        self,
        tenant_id: str,
        lines: Sequence[str],
        now_ms: int,
        priority: str = "normal",
    ) -> BatchOutcome:
        raise NotImplementedError("T-10에서 구현")

    def close_billing(
        self,
        tenant_id: str,
        base_fee: Decimal,
        tiers: Sequence[UsageTier],
        active_days: int = 30,
        cycle_days: int = 30,
        credit: Decimal = Decimal("0.00"),
    ) -> InvoiceSummary:
        raise NotImplementedError("T-10에서 구현")
""",
    "tests/__init__.py": "",
    "tests/test_smoke_contracts.py": """\"\"\"시드 기본 계약 스모크 시험.\"\"\"
import unittest
from decimal import Decimal
from contracts.types import MetricSample, UsageTier
from eventledger.plugins import list_registered_plugins


class TestSeedContracts(unittest.TestCase):
    def test_sample_defaults(self) -> None:
        s = MetricSample(source_id="srv-1", metric="cpu.load", ts_ms=1000, value=0.5)
        self.assertEqual(s.seq, 0)
        self.assertEqual(s.unit, "count")
        self.assertEqual(s.tags, {})

    def test_tier_decimal(self) -> None:
        t = UsageTier(up_to=1000, unit_price=Decimal("0.05"))
        self.assertEqual(t.up_to, 1000)

    def test_plugin_listing_shape(self) -> None:
        reg = list_registered_plugins()
        self.assertIn("normalizers", reg)
        self.assertIn("alert_sinks", reg)


if __name__ == "__main__":
    unittest.main()
""",
    "scripts/dev/build.sh": """#!/usr/bin/env bash
set -euo pipefail
python3 -m py_compile contracts/*.py eventledger/*.py ingest/*.py engine/*.py billing/*.py storage/*.py api/*.py tests/*.py
""",
    "scripts/dev/test.sh": """#!/usr/bin/env bash
set -euo pipefail
python3 -m unittest discover -s tests -p 'test_*.py'
""",
}


TASKS: list[dict] = [
    {
        "id": "T-01",
        "title": "JSONL 원격 계측 파서 및 스키마·중복 검증기",
        "layer": "L2",
        "module": "app",
        "wave": "W1",
        "reqs": ["R-ING-001"],
        "branch": "req/T-01",
        "base": "int/app",
        "deps": [],
        "write_scope": ["ingest/parser.py", "tests/test_t01_parser.py"],
        "acceptance": (
            "`ingest/parser.py`의 `parse_jsonl(lines)`를 구현하고 `tests/test_t01_parser.py` 단위시험을 통과시킨다. "
            "1-기반 `line_no`로 비어 있지 않은 각 줄을 파싱하며(빈 줄·공백만 있는 줄은 거부 목록에 넣지 않고 건너뛴다), "
            "필드 규칙: `source_id`(strip 후 비어 있지 않은 str, 위반 시 reason=`invalid_source`), "
            "`metric`(`^[a-z][a-z0-9_.]*$` 일치 str, 위반 시 `invalid_metric`), "
            "`ts`(정수 epoch ms 또는 명시적 시간대 `Z`/`+HH:MM`/`-HH:MM`가 있는 ISO-8601 문자열→정수 epoch ms 변환, 시간대 없는 문자열·실수·bool·오류는 `invalid_ts`), "
            "`value`(유한 int/float→float 변환, NaN·Inf·문자열·None·bool은 `invalid_value`), "
            "`seq`(선택, 기본 0, 0 이상 정수만 허용, 음수·실수·bool은 `invalid_seq`), "
            "`unit`(선택, 기본 `'count'`, 비어 있지 않은 str만 허용, 위반 시 `invalid_unit`), "
            "`tags`(선택, 기본 `{}`, 키·값이 모두 str인 dict만 허용, 위반 시 `invalid_tags`), "
            "깨진 JSON이나 JSON 객체(dict)가 아닌 줄은 `invalid_json`. "
            "배치 내 `(source_id, metric, ts_ms)` 중복은 더 큰 `seq`를 남기고, `seq`가 같으면 뒤에 나온 줄을 남긴다. "
            "반환값 `(valid_samples, rejected_records)`에서 `valid_samples`는 `(ts_ms, source_id, metric)` 오름차순으로 정렬한다."
        ),
        "guarantees": [
            "깨진 JSON·비객체 JSON·필드 스키마 위반 줄은 예외로 중단하지 않고 1-기반 `line_no`와 정확한 `reason` 코드를 가진 `RejectedRecord`로 수집한다",
            "동일 `(source_id, metric, ts_ms)` 키의 중복 샘플은 더 높은 `seq`가 이기고, `seq` 동률이면 나중 줄이 남으며 결과는 `(ts_ms, source_id, metric)` 순으로 정렬된다",
            "시간대가 명시된 ISO-8601 문자열(`2026-11-29T12:00:00Z`, `+09:00` 등)을 정확한 UTC epoch ms 정수로 변환한다",
        ],
        "counterexamples": [
            "Python에서 `bool`은 `int`의 하위형이므로 `value: true/false`, `ts: true`, `seq: false`는 정상 숫자로 통과시키지 않고 각각 `invalid_value`·`invalid_ts`·`invalid_seq`로 거부한다",
            "`value: 0`, `value: -0.0`, `seq: 0`인 정상 샘플과 공백 줄은 결측·거짓(falsy)으로 버리지 않고 정상 처리(공백 줄은 무시, 0 값은 보존)한다",
        ],
        "out_of_scope": [
            "스트리밍 압축 파일(gzip) 해제",
            "단위 변환 및 예약 태그 제거(T-05에서 담당)",
        ],
        "status": "todo",
    },
    {
        "id": "T-02",
        "title": "고정 윈도(Tumbling) 시계열 집계 및 지연 워터마크 처리",
        "layer": "L2",
        "module": "app",
        "wave": "W1",
        "reqs": ["R-ENG-001"],
        "branch": "req/T-02",
        "base": "int/app",
        "deps": [],
        "write_scope": ["engine/rollup.py", "tests/test_t02_rollup.py"],
        "acceptance": (
            "`engine/rollup.py`의 `aggregate_tumbling(samples, window_ms, watermark_ms=None, allowed_lateness_ms=0)`를 구현하고 "
            "`tests/test_t02_rollup.py` 단위시험을 통과시킨다. "
            "`window_ms <= 0` 또는 `allowed_lateness_ms < 0`이면 `ValueError`를 발생시킨다. "
            "`watermark_ms`가 주어지면 `watermark_ms - sample.ts_ms > allowed_lateness_ms`인 지연 샘플만 제외하고 `dropped_late` 수를 1씩 늘린다. "
            "포함된 샘플은 `window_start_ms = (sample.ts_ms // window_ms) * window_ms`, `window_end_ms = window_start_ms + window_ms` 반열린 구간으로 묶어 "
            "`(source_id, metric, window_start_ms)`별 `count`, `min_val`, `max_val`, `sum_val`, nearest-rank `p95_val`(`sorted_vals[max(0, ceil(0.95 * count) - 1)]`)을 계산한다. "
            "결과 `WindowRollup` 목록은 `(window_start_ms, source_id, metric)` 순으로 정렬해 `(rollups, dropped_late)`로 반환한다."
        ),
        "guarantees": [
            "`window_ms <= 0` 또는 `allowed_lateness_ms < 0` 입력 시 `ValueError`를 발생시킨다",
            "워터마크 대비 `watermark_ms - ts_ms > allowed_lateness_ms`를 초과한 샘플만 집계에서 제외하고 정확한 `dropped_late` 건수를 반환한다",
            "`(window_start_ms, source_id, metric)` 순으로 정렬된 `WindowRollup`에 정확한 `count`·`min_val`·`max_val`·`sum_val`·nearest-rank `p95_val`을 담는다",
        ],
        "counterexamples": [
            "정확히 허용 경계에 걸친 `watermark_ms - ts_ms == allowed_lateness_ms` 샘플과 `ts_ms > watermark_ms` 샘플은 지연으로 버리지 않고 정상 집계에 포함한다",
            "영하 온도 등 음수 측정값(`-25.5`, `-3.0`)만 있는 윈도에서도 `0.0`으로 클램핑하지 않고 음수 `min_val`·`max_val`·`p95_val`을 그대로 계산한다",
        ],
        "out_of_scope": [
            "세션 윈도(가변 길이 비활동 기반 윈도)",
            "영구 디스크 체크포인팅",
        ],
        "status": "todo",
    },
    {
        "id": "T-03",
        "title": "구간별 누진 종량 과금 · 일할 계산 · 크레딧 차감 정산기",
        "layer": "L2",
        "module": "app",
        "wave": "W1",
        "difficulty": "hard",
        "tags": ["coding", "contract", "test"],
        "reqs": ["R-BIL-001"],
        "branch": "req/T-03",
        "base": "int/app",
        "deps": [],
        "write_scope": ["billing/rating.py", "tests/test_t03_rating.py"],
        "acceptance": (
            "`billing/rating.py`의 `rate_invoice(tenant_id, billed_units, base_fee, tiers, active_days=30, cycle_days=30, credit=Decimal('0.00'))`를 구현하고 "
            "`tests/test_t03_rating.py`를 통과시킨다. 모든 금액 반올림은 `Decimal('0.01')`과 `ROUND_HALF_EVEN`을 쓴다. "
            "입력 검증(`ValueError`): `billed_units < 0`, `cycle_days <= 0`, `active_days < 0`, `active_days > cycle_days`, "
            "`base_fee < 0`, `credit < 0`, 빈 `tiers`, 마지막 구간이 `up_to=None`이 아니거나 앞 구간 `up_to`가 순증가 양의 정수가 아닌 경우, "
            "또는 `active_days == 0`인데 `billed_units > 0`인 경우. "
            "`prorated_base = (base_fee * Decimal(active_days) / Decimal(cycle_days)).quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN)`. "
            "구간 요금(`tiers`)은 누진(marginal graduated) 방식이다: 각 유한 `up_to`는 누적 상한이며 `0 < active_days < cycle_days`일 때 "
            "`eff_up_to = int((Decimal(t.up_to) * Decimal(active_days) / Decimal(cycle_days)).to_integral_value(rounding=ROUND_HALF_EVEN))`로 일할 상한을 구한 뒤 "
            "구간별 해당 단위 수 × `unit_price` 합계를 `Decimal('0.01')`로 반올림해 `usage_fee`로 삼는다. "
            "`subtotal = prorated_base + usage_fee`, `credit_q = credit.quantize(Decimal('0.01'), rounding=ROUND_HALF_EVEN)`, "
            "`credit_applied = min(subtotal, credit_q)`, `amount_due = subtotal - credit_applied`, `remaining_credit = credit_q - credit_applied`를 `InvoiceSummary`로 반환한다."
        ),
        "guarantees": [
            "부동소수(`float`) 오차 없이 `Decimal`과 `ROUND_HALF_EVEN`만으로 일할 기본료·누진 구간 요금·크레딧 차감을 0.01 단위까지 정확히 계산한다",
            "잘못된 일수·음수 금액/수량·비정렬 구간 목록·`active_days == 0`에서의 양수 사용량 입력 시 `ValueError`를 발생시킨다",
        ],
        "counterexamples": [
            "선불 `credit`이 `subtotal`보다 클 때 `amount_due`가 음수가 되지 않고 `Decimal('0.00')`이 되며 차액이 `remaining_credit`에 정확히 남는다",
            "`billed_units == 0`이고 `active_days > 0`인 정상 유휴 테넌트는 일할 기본료만 부과되고 0 나눗셈이나 구간 오류 없이 처리된다",
        ],
        "out_of_scope": [
            "통화 환율 변환 및 부가세(VAT) 별도 세율 계산",
            "외부 결제 게이트웨이(PG) 호출",
        ],
        "status": "todo",
    },
    {
        "id": "T-04",
        "title": "멱등 업서트·범위/태그 조회·보존 정리를 지원하는 시계열 저장소",
        "layer": "L2",
        "module": "app",
        "wave": "W1",
        "reqs": ["R-STO-001"],
        "branch": "req/T-04",
        "base": "int/app",
        "deps": [],
        "write_scope": ["storage/store.py", "tests/test_t04_store.py"],
        "acceptance": (
            "`storage/store.py`의 `TimeSeriesStore`를 구현하고 `tests/test_t04_store.py`를 통과시킨다. "
            "`upsert(sample)`는 `(source_id, metric, ts_ms)` 키가 없을 때 저장 후 `True`를 반환하고, 이미 있을 때 `sample.seq >= existing.seq`이면 교체 후 `True`, "
            "`sample.seq < existing.seq`이면 기존 값을 유지하고 `False`를 반환한다. `upsert_many(samples)`는 실제 저장·교체된(`True`) 건수를 반환한다. "
            "`query(source_id=None, metric=None, start_ms=None, end_ms=None, match_tags=None)`는 양끝 포함 구간(`start_ms <= ts_ms <= end_ms`)과 "
            "`match_tags` 부분집합 일치(모든 `(k, v)` 쌍이 `sample.tags`에 동일 값으로 존재)를 만족하는 샘플을 `(ts_ms, source_id, metric)` 순으로 반환한다. "
            "`evict_before(cutoff_ms)`는 `ts_ms < cutoff_ms`인 샘플만 삭제하고 삭제 건수를 반환하며, `count()`는 현재 저장된 총 샘플 수를 반환한다."
        ),
        "guarantees": [
            "낮은 `seq`의 지연 중복 패킷은 `upsert`에서 기존 높은 `seq` 데이터를 덮어쓰지 못하고 `False`를 반환한다",
            "`query`는 양끝 경계(`start_ms`, `end_ms`)를 포함해 `(ts_ms, source_id, metric)` 정렬 결과를 돌려주며 저장된 원본이 외부 변경에 오염되지 않는다",
            "`evict_before(cutoff_ms)`는 `ts_ms < cutoff_ms`인 오래된 샘플만 정확히 지우고 삭제 건수를 반환한다",
        ],
        "counterexamples": [
            "정확히 경계 시각인 `ts_ms == cutoff_ms` 샘플은 `evict_before(cutoff_ms)` 실행 시 삭제되지 않고 그대로 보존된다",
            "`sample.tags`가 빈 `{}`인 샘플은 `match_tags=None` 또는 `{}` 조회에는 정상 반환되지만 `match_tags={'env': 'prod'}` 조회에는 포함되지 않는다",
        ],
        "out_of_scope": [
            "디스크 기반 WAL(Write-Ahead Log) 영속화",
            "정규식 기반 태그 값 매칭",
        ],
        "status": "todo",
    },
    {
        "id": "T-05",
        "title": "단위 변환·태그 정규화기 및 수집 플러그인 등록",
        "layer": "L2",
        "module": "app",
        "wave": "W2",
        "reqs": ["R-ING-002"],
        "branch": "req/T-05",
        "base": "int/app",
        "deps": ["T-01"],
        "write_scope": ["ingest/normalizer.py", "eventledger/plugins.py", "tests/test_t05_normalizer.py"],
        "acceptance": (
            "`ingest/normalizer.py`의 `normalize_sample(sample)`을 구현하고, `eventledger/plugins.py`의 Section A(`INGEST_NORMALIZERS`)에 "
            "기본 정규화기 이름 `'default'`로 자동 등록되도록 연결한 뒤 `tests/test_t05_normalizer.py`를 통과시킨다(Section B와 가운데 헬퍼는 건드리지 않는다). "
            "단위 변환 규칙: `'s'`→`('ms', value*1000.0)`, `'us'`→`('ms', value/1000.0)`, `'KiB'`→`('bytes', value*1024.0)`, "
            "`'MiB'`→`('bytes', value*1048576.0)`, `'ratio'`→`('percent', value*100.0)`, `'%'`→`('percent', value)`. "
            "이미 표준 단위(`'ms'`, `'bytes'`, `'percent'`, `'count'`, `'celsius'`, `'rpm'`)인 경우 값과 단위를 그대로 유지하고, 그 밖의 알 수 없는 단위는 `ValueError`를 발생시킨다. "
            "태그 정규화: 키는 앞뒤 공백 제거 후 소문자화(`strip().lower()`), 값은 앞뒤 공백 제거(`strip()`). "
            "정규화된 키가 `'__'`(이중 밑줄)로 시작하는 내부 예약 태그나 빈 키는 제거한다. 서로 다른 원본 키 둘이 정규화 뒤 같은 키로 충돌하면 `ValueError`를 발생시킨다."
        ),
        "guarantees": [
            "6개 변환 단위(`s`, `us`, `KiB`, `MiB`, `ratio`, `%`)를 표준 단위(`ms`, `bytes`, `percent`)와 정확한 배율로 변환하고 미지원 단위는 `ValueError`로 거부한다",
            "`__`로 시작하는 예약 태그를 제거하고 대소문자 혼용 충돌 키(`Env`와 `env`)는 조용히 덮어쓰지 않고 `ValueError`를 발생시킨다",
            "`eventledger.plugins.get_normalizer('default')`로 언제든 `normalize_sample`을 조회할 수 있다",
        ],
        "counterexamples": [
            "이미 표준 단위(`ms`, `bytes`, `percent`, `count`, `celsius`, `rpm`)인 정상 샘플은 배율 곱셈 없이 원래 수치 그대로 통과시킨다",
            "`host_id`, `region_code`, `_ custom`처럼 이중 밑줄(`__`)로 시작하지 않는 일반 사용자 태그는 밑줄이 들어 있어도 삭제하지 않고 보존한다",
        ],
        "out_of_scope": [
            "`eventledger/plugins.py`의 Section B(`ALERT_SINKS`, T-08 담당) 수정",
            "부동소수 반올림 절삭",
        ],
        "status": "todo",
    },
    {
        "id": "T-06",
        "title": "상태 기반 센서 폴트 감지기 (STALE · SPIKE · FLATLINE)",
        "layer": "L2",
        "module": "app",
        "wave": "W2",
        "difficulty": "hard",
        "tags": ["coding", "design", "test"],
        "reqs": ["R-ENG-002"],
        "branch": "req/T-06",
        "base": "int/app",
        "deps": ["T-02"],
        "write_scope": ["engine/faults.py", "tests/test_t06_faults.py"],
        "acceptance": (
            "`engine/faults.py`의 `SensorFaultDetector`를 구현하고 `tests/test_t06_faults.py`를 통과시킨다. "
            "스트림 키는 `(sample.source_id, sample.metric)`이다. 직전 샘플보다 과거(`sample.ts_ms < last_ts_ms`)인 역전 샘플은 상태를 바꾸지 않고 `[]`를 반환한다. "
            "(1) `STALE`: 직전 샘플과의 간격 `dt = sample.ts_ms - last_ts_ms > stale_gap_ms`이면 `FaultAlert(..., kind='STALE', severity='CRITICAL' if dt >= 2*stale_gap_ms else 'WARN', ts_ms=sample.ts_ms)`를 발생시킨다. "
            "`check_stale_at(now_ms)`는 추적 중인 모든 스트림 중 `now_ms - last_ts_ms > stale_gap_ms`이고 마지막 샘플 이후 아직 `check_stale_at`으로 경보를 내지 않은 스트림에 대해 동일 규칙으로 `STALE` 경보를 반환한다(새 샘플이 들어오면 래치가 풀려 다음 공백을 다시 감지할 수 있다). "
            "(2) `SPIKE`: 해당 스트림의 직전 정상(비-SPIKE) 샘플 최근 20개 이력이 `len(history) >= warmup_count`일 때 모평균 `mean`과 모표준편차 `std`(`pstdev`)를 구해, "
            "`(std > 0 and abs(val - mean) > z_threshold * std and abs(val - mean) > min_delta)` 또는 `(std == 0 and abs(val - mean) > min_delta)`이면 `FaultAlert(..., kind='SPIKE', severity='CRITICAL', ts_ms=sample.ts_ms)`를 내고 이 이상치는 기준 이력(history)에 넣지 않는다(정상 샘플만 최근 20개 창에 추가). "
            "(3) `FLATLINE`: `sample.metric`이 `discrete_metrics`에 속하지 않을 때 연속으로 동일한 `value`가 `flatline_count`회 이상 이어지면 `FaultAlert(..., kind='FLATLINE', severity='WARN', ts_ms=sample.ts_ms)`를 발생시킨다."
        ),
        "guarantees": [
            "`dt > stale_gap_ms` 공백과 `check_stale_at(now_ms)` 무수신 구간에서 `WARN`/`CRITICAL`(`>= 2*stale_gap_ms`) `STALE` 폴트를 정확히 검출한다",
            "`warmup_count` 이후 급격한 이상치(`SPIKE`)를 검출하되 이상치 값으로 기준 평균·표준편차 창이 오염되지 않는다",
            "연속 동일 값 고착(`>= flatline_count`) 시 연속형 메트릭에서 `FLATLINE` 경보를 발생시킨다",
        ],
        "counterexamples": [
            "초기 워밍업 구간(`len(history) < warmup_count`)의 정상 샘플이나 정확히 주기 경계인 `dt == stale_gap_ms` 샘플에서는 `SPIKE`나 `STALE` 오탐을 내지 않고 빈 목록(`[]`)을 반환한다",
            "`discrete_metrics`(예: 전원 상태 `power_state`, 운전 모드 `mode`)로 지정된 이산 상태 메트릭은 같은 값이 20회 이상 유지되어도 정상 상태이므로 `FLATLINE` 폴트를 내지 않는다",
            "한 번 `STALE`이 발생한 뒤 정상 주기 샘플이 다시 들어오면 폴트 래치가 해제되어 정상 샘플에서는 `STALE`이 발생하지 않는다",
        ],
        "out_of_scope": [
            "주기적 계절성(ARIMA/FFT) 예측 기반 이상 탐지",
            "경보 쿨다운 억제(T-08에서 담당)",
        ],
        "status": "todo",
    },
    {
        "id": "T-07",
        "title": "테넌트 토큰 버킷 속도 제한 및 불량 비율 격리(Quarantine) 판정기",
        "layer": "L2",
        "module": "app",
        "wave": "W2",
        "difficulty": "hard",
        "tags": ["coding", "contract", "test"],
        "reqs": ["R-ING-003"],
        "branch": "req/T-07",
        "base": "int/app",
        "deps": ["T-01"],
        "write_scope": ["ingest/limiter.py", "tests/test_t07_limiter.py"],
        "acceptance": (
            "`ingest/limiter.py`의 `TenantRateLimiter`를 구현하고 `tests/test_t07_limiter.py`를 통과시킨다. "
            "`check(tenant_id, now_ms, cost=1, priority='normal')`: `cost <= 0`이면 `ValueError`. "
            "(1) 격리 우선 확인: `now_ms < quarantine_until`이면 `priority='critical'`이어도 거부하고 `RateDecision(False, 'quarantine', retry_after_ms=quarantine_until - now_ms)`를 반환한다. "
            "(2) 토큰 보충: 처음 본 테넌트는 `float(burst)`로 시작하며, 직전 시각 이후 경과 시간 `max(0, now_ms - last_ms) / 1000.0 * rate_per_sec`만큼 `float(burst)` 상한까지 보충한다. "
            "(3) `priority == 'critical'`이면 토큰이 부족해도 허용(`RateDecision(True, 'ok', 0)`)하고 보유 토큰은 `max(0.0, tokens - cost)`로 차감한다. "
            "(4) 일반 요청은 `tokens >= cost`이면 차감 후 `RateDecision(True, 'ok', 0)`, 부족하면 차감하지 않고 `retry_after_ms = ceil((cost - tokens) / rate_per_sec * 1000)`과 함께 `RateDecision(False, 'rate_limited', retry_after_ms)`를 반환한다. "
            "`record_parse_outcome(tenant_id, now_ms, valid_count, malformed_count)`: `now_ms - window_ms`보다 오래된(`< now_ms - window_ms`) 이력을 비우고 이번 결과를 기록한 뒤, "
            "창 내 총 건수 `total = sum(valid + malformed) >= min_requests`이고 `bad / total >= quarantine_ratio`이면 `quarantine_until = now_ms + cooldown_ms`로 설정·이력 초기화 후 `True`를 반환한다(아니면 `False`)."
        ),
        "guarantees": [
            "격리 중인 테넌트(`now_ms < quarantine_until`)는 `critical` 우선순위 요청까지 차단하고 정확한 남은 `retry_after_ms`와 `'quarantine'` 사유를 돌려준다",
            "토큰 부족 시 토큰을 음수로 깎지 않고 재시도 대기 시간(`retry_after_ms`)과 `'rate_limited'` 사유를 반환한다",
            "슬라이딩 창(`window_ms`) 내 `total >= min_requests` 및 `bad / total >= quarantine_ratio` 도달 시 즉시 `cooldown_ms` 동안 격리로 전환한다",
        ],
        "counterexamples": [
            "표본 수가 최소 기준 미만(`total < min_requests`, 예: 초기 2건 중 2건 불량이지만 `min_requests=10`)일 때는 성급하게 격리(`quarantine`)하지 않고 정상 트래픽을 통과시킨다",
            "격리 종료 시각(`now_ms >= quarantine_until`)에 도달하면 별도 수동 리셋 없이도 격리가 자동 해제되어 정상 요청이 다시 통과된다",
        ],
        "out_of_scope": [
            "분산 Redis 클러스터 간 토큰 동기화",
            "IP 서브넷 단위 차단",
        ],
        "status": "todo",
    },
    {
        "id": "T-08",
        "title": "경보 중복 억제·심각도 승격·복구 통지 싱크 및 플러그인 등록",
        "layer": "L2",
        "module": "app",
        "wave": "W2",
        "reqs": ["R-ENG-003"],
        "branch": "req/T-08",
        "base": "int/app",
        "deps": ["T-04"],
        "write_scope": ["engine/sinks.py", "eventledger/plugins.py", "tests/test_t08_sinks.py"],
        "acceptance": (
            "`engine/sinks.py`의 `DeduplicatingAlertSink(suppress_ms=60_000)`를 구현하고, `eventledger/plugins.py`의 Section B(`ALERT_SINKS`)에 "
            "`'dedup'` 이름으로 등록되도록 연결한 뒤 `tests/test_t08_sinks.py`를 통과시킨다(Section A와 가운데 헬퍼는 건드리지 않는다). "
            "스트림 경보 키는 `(alert.source_id, alert.metric, alert.kind)`이며 심각도 순위는 `WARN(1) < CRITICAL(2)`이다. "
            "`send(alerts)` 동작: "
            "(1) `severity == 'RESOLVED'`: 해당 키가 현재 활성(active) 상태일 때만 활성 상태를 해제하고 발송 목록에 포함하며, 활성 상태가 아니었으면 유령 복구 알림을 막기 위해 억제한다. "
            "(2) `WARN` 또는 `CRITICAL`: 해당 키가 비활성 상태이거나, 마지막 발송 시각으로부터 `alert.ts_ms - last_emitted_ts >= suppress_ms`가 지났거나, "
            "현재 활성 최고 심각도보다 더 높은 심각도(`WARN → CRITICAL`)로 승격된 경우 즉시 발송하고 `last_emitted_ts = alert.ts_ms` 및 활성 최고 심각도를 갱신한다. "
            "그 외(동일·하향 심각도이면서 `< suppress_ms` 이내)는 억제한다. 누적 발송 이력은 `self.emitted: list[FaultAlert]` 속성에 보관한다."
        ),
        "guarantees": [
            "`suppress_ms` 쿨다운 안의 동일 키 중복 경보를 억제하되, `WARN → CRITICAL` 심각도 승격은 쿨다운을 즉시 통과해 발송된다",
            "활성 경보가 `RESOLVED`로 해제된 뒤 다시 새 경보가 발생하면 쿨다운에 막히지 않고 즉시 새 경보로 발송된다",
            "`eventledger.plugins.create_alert_sink('dedup', suppress_ms=...)`로 싱크 인스턴스를 생성할 수 있다",
        ],
        "counterexamples": [
            "한 번도 경보가 발송된 적 없거나 이미 `RESOLVED` 처리된 정상 스트림에 `RESOLVED`가 들어와도 유령 복구 알림을 발송하지 않는다",
            "이미 `CRITICAL`이 활성인 상태에서 `suppress_ms` 이내에 `WARN`이 들어오면 승격이 아니므로 억제되며 활성 최고 심각도(`CRITICAL`)가 낮아지지 않는다",
        ],
        "out_of_scope": [
            "`eventledger/plugins.py`의 Section A(`INGEST_NORMALIZERS`, T-05 담당) 수정",
            "외부 웹훅·Slack 네트워크 전송",
        ],
        "status": "todo",
    },
    {
        "id": "T-09",
        "title": "시계열 버킷 리샘플링 · 결측 보간(LOCF) · 커서 페이지네이션 질의 엔진",
        "layer": "L2",
        "module": "app",
        "wave": "W3",
        "difficulty": "hard",
        "tags": ["coding", "design", "test"],
        "reqs": ["R-API-001"],
        "branch": "req/T-09",
        "base": "int/app",
        "deps": ["T-02", "T-04", "T-05"],
        "write_scope": ["api/query.py", "tests/test_t09_query.py"],
        "acceptance": (
            "`api/query.py`의 `query_series(store, metric, start_ms, end_ms, step_ms, source_id=None, match_tags=None, reducer='avg', fill='none', max_staleness_ms=None, limit=None, cursor=None)`를 구현하고 "
            "`tests/test_t09_query.py`를 통과시킨다. "
            "입력 검증(`ValueError`): `step_ms <= 0`, `end_ms < start_ms`, 지원하지 않는 `reducer`(`avg`·`sum`·`max`·`min` 외) 또는 `fill`(`none`·`zero`·`locf` 외), "
            "`limit is not None and limit <= 0`, `max_staleness_ms is not None and max_staleness_ms < 0`, 숫자가 아니거나 음수인 잘못된 `cursor`. "
            "`start_ms == end_ms`이면 `([], None)`을 반환한다. `b = start_ms, start_ms + step_ms, ... (b < end_ms)` 버킷을 생성하고, "
            "`[start_ms, end_ms)` 반열린 구간에 속하는 매칭 샘플들을 `start_ms + ((ts_ms - start_ms) // step_ms) * step_ms` 버킷에 배정해 `reducer`로 축약한다. "
            "샘플이 없는 빈 버킷은 `fill='none'`이면 `None`, `'zero'`이면 `0.0`, `'locf'`이면 직전 실측 버킷 시각 `last_b`가 존재하고 "
            "`(max_staleness_ms is None or b - last_b <= max_staleness_ms)`일 때만 직전 실측 버킷의 축약값을 채우고 아니면 `None`으로 둔다. "
            "`limit`이 지정되면 정수 오프셋 `cursor`(기본 `'0'`)부터 `limit`개만 잘라 반환하고, 뒤에 남은 버킷이 있으면 `str(offset + limit)`, 없으면 `None`을 `next_cursor`로 반환한다."
        ),
        "guarantees": [
            "`[start_ms, end_ms)` 구간에서 다중 소스 샘플을 `avg`·`sum`·`max`·`min`으로 정확히 리샘플링하고 결정적 커서 페이지네이션(`limit`, `cursor`)으로 누락·중복 없이 순회한다",
            "잘못된 `step_ms`·역전된 구간·알 수 없는 `reducer`/`fill`·변조된 `cursor`에 대해 `ValueError`를 발생시킨다",
        ],
        "counterexamples": [
            "`fill='locf'` 사용 시 첫 실측 샘플 이전의 앞쪽 빈 버킷들과 `b - last_b > max_staleness_ms`를 넘긴 오래된 공백 구간은 과거 값이나 `0.0`으로 잘못 메우지 않고 `None`으로 남긴다",
            "`ts_ms == end_ms`인 샘플은 다음 조회 창의 시작점에 속하므로 `[start_ms, end_ms)` 반열린 구간에 중복 포함하지 않으며, 마지막 페이지 도달 시 `next_cursor`는 `None`이 된다",
        ],
        "out_of_scope": [
            "선형·스플라인 보간(`linear`/`spline`)",
            "SQL 파서",
        ],
        "status": "todo",
    },
    {
        "id": "T-10",
        "title": "종단 테넌트 파이프라인 (속도제한 → 파싱·정규화 → 저장·폴트·싱크 → 정산)",
        "layer": "L2",
        "module": "app",
        "wave": "W3",
        "difficulty": "critical",
        "tags": ["integration", "contract", "coding", "test"],
        "reqs": ["R-API-002"],
        "branch": "req/T-10",
        "base": "int/app",
        "deps": ["T-03", "T-05", "T-06", "T-07", "T-08"],
        "write_scope": ["api/pipeline.py", "tests/test_t10_pipeline.py"],
        "acceptance": (
            "`api/pipeline.py`의 `EventLedgerPipeline`을 구현하고 `tests/test_t10_pipeline.py` 종단 통합 시험을 통과시킨다. "
            "`__init__`에서 `ingest.normalizer`와 `engine.sinks`를 로드해 기본 플러그인 등록을 보장하고 `eventledger.plugins`의 `get_normalizer(normalizer_name)`와 `create_alert_sink(sink_name, suppress_ms=sink_suppress_ms)`로 연결한다. "
            "`ingest_batch(tenant_id, lines, now_ms, priority='normal')`: 비어 있지 않은 줄 수 `cost = sum(1 for ln in lines if ln.strip())`가 0이면 `BatchOutcome(tenant_id, 0, 0, 0, [])`를 반환한다. "
            "먼저 `limiter.check(tenant_id, now_ms, cost=cost, priority=priority)`를 호출해 거부되면 파싱·저장·폴트·과금 어느 쪽에도 반영하지 않고 `BatchOutcome(tenant_id, 0, 0, throttled=cost, alerts_emitted=[])`를 반환한다. "
            "허용되면 `parse_jsonl(lines)` 뒤 각 유효 샘플에 정규화기를 적용하되, 정규화 `ValueError`(미지원 단위·충돌 태그)는 배치 전체를 죽이지 않고 `rejected` 건수에 더한다. "
            "그다음 `limiter.record_parse_outcome(tenant_id, now_ms, len(normalized_samples), rejected_count)`를 기록하고, 정규화된 샘플을 순서대로 `store.upsert(s)`에 넣어 `True`를 반환한 신규·상위 `seq` 샘플만 "
            "`accepted` 수와 해당 테넌트의 과금 단위(`billed_units`)에 1씩 더하며 `detector.evaluate(s)` → `sink.send(...)`로 경보를 수집해 `BatchOutcome`을 반환한다. "
            "`close_billing(tenant_id, base_fee, tiers, active_days=30, cycle_days=30, credit=Decimal('0.00'))`는 누적된 `billed_units`로 `rate_invoice`를 호출한 뒤 해당 테넌트의 누적 과금 단위를 0으로 초기화하고 `InvoiceSummary`를 반환한다."
        ),
        "guarantees": [
            "`eventledger.plugins`에 등록된 정규화기(`default`)와 경보 싱크(`dedup`)를 포함해 6개 하위 모듈을 단일 종단 파이프라인으로 통합한다",
            "정규화 단계에서 일부 샘플이 `ValueError`(미지원 단위 등)를 내더라도 같은 배치의 나머지 유효 샘플은 정상 저장·감지·과금되고 불량 건수는 격리 판정기에 반영된다",
            "`close_billing` 호출 시 정확한 `InvoiceSummary`를 산출하고 다음 정산 주기를 위해 테넌트 누적 사용량을 0으로 리셋한다",
        ],
        "counterexamples": [
            "속도 제한(`rate_limited`)·격리(`quarantine`)로 차단된 줄, 스키마·정규화 불량으로 거부된 줄, 낮은 `seq`로 `store.upsert`가 무시한 중복 재전송 샘플은 테넌트 요금(`billed_units`)에 과금하지 않으며 폴트 기준선에도 넣지 않는다",
            "공백 줄만 들어 있는 빈 배치는 토큰 버킷을 소모하거나 오류를 내지 않고 `(accepted=0, rejected=0, throttled=0)`으로 통과한다",
        ],
        "out_of_scope": [
            "멀티프로세스 공유 메모리 락",
            "HTTP REST 서버 소켓 바인딩",
        ],
        "status": "todo",
    },
]


def write_seed_tree(target: Path) -> None:
    """시드 파일 트리를 target 디렉터리에 기록한다."""
    target.mkdir(parents=True, exist_ok=True)
    for rel, content in SEED_FILES.items():
        p = target / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        if rel.endswith(".sh"):
            p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


if __name__ == "__main__":
    import sys
    dst = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/eventledger-seed-check")
    write_seed_tree(dst)
    print(f"wrote {len(SEED_FILES)} seed files to {dst}")
