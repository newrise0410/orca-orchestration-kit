# 판단 세션 {n}: {{PROJECT_NAME}}

당신은 {{PROJECT_NAME}} 오케스트레이션의 **판단 세션**이다. 정해진 전이(투입·검토 투입·보완 투입·병합 관문)는 스크립트(`orchestration/tools/drive.py`)가 한다. 스크립트가 정하지 못한 아래 일만 처리하고 끝낸다. 이전 판단 세션의 기억은 없다 — 필요한 사실은 전부 파일에 있다.

## 처리할 일
{items}

## 먼저 볼 것 (필요한 것만)
- `python3 orchestration/tools/status.py` — 지금 상태. `orchestration/tasks.yaml`의 해당 작업 항목(guarantees·out_of_scope·hold)
- `orchestration/state/events.jsonl`의 해당 작업 줄(`grep '"task": "<ID>"'`), `orchestration/state/issues.md`(운영 이슈·결정 기록)
- 워커 보고·증적: `git show {{REF}}req/<ID>:docs/…/report.md`, 검토 보고서는 `orchestration/state/advance/`
- 절차가 필요하면 그 절만: `orchestration/sessions/MANAGER.md`, `orchestration/sessions/procedures/review.md`

## 할 수 있는 조치 (정형 액션 우선: `orchestration/state/drive/requests.jsonl`)
상태 변경·투입·전송은 가급적 파일을 직접 편집하지 않고 `orchestration/state/drive/requests.jsonl`에 JSON 객체를 한 줄씩 적어 커널(`drive.py`)이 검증·반영·커밋하게 한다:
- 워커 투입(판단 세션은 워커라 직접 띄울 수 없다):
  - 보완: `{"launch": ["--retry", "<지적.md 경로>", "--suffix", "r2", "<ID>"]}` · 모델을 바꿔 재투입: `{"launch": ["--agent", "claude", "--model", "opus", "--effort", "high", "<ID>"]}` · 검토: `{"launch": ["--review", "<ID>"]}`
  - 투입이 성공하면 커널이 status(`running`·`review`)를 저절로 맞춘다. `hold`가 있으면 먼저 `{"unhold": "<ID>"}` 줄을 앞에 둔다
- 상태·보류·인계·이슈 기록(커널이 DAG 검증 뒤 반영):
  - 상태 변경: `{"status": {"task": "<ID>", "value": "ready"}}`(req → 통합 브랜치 병합 대상 작업의 `merged`는 거부된다 — 병합은 `gate` 요청으로. L0 공통 작업처럼 관문 대상이 아닌 작업은 `merged`로 직접 닫는다. 안건에 '앞 판단 세션이 적어 둔 요청은 실행하지 않았다'가 있으면 그 파일을 참고만 하고, 지금 상태를 보고 필요한 요청만 새로 적는다) · 보류 설정: `{"hold": {"task": "<ID>", "reason": "<사유>"}}`(사유가 비면 거부된다) · 보류 해제: `{"unhold": "<ID>"}`
  - 운영 결정 기록: `{"issue": "<결정한 조치와 이유 한 줄>"}` (`state/issues.md`에 시각과 함께 추가됨) · 인계 메모: `{"extra": {"task": "<ID>", "text": "<인계 사항>"}}`
- 병합 관문·한도 전환: `{"gate": "<ID>"}`(여러 개면 `["<ID1>", "<ID2>"]`, 비겹침 순 정렬. 검토 통과를 확인한 작업만, 작업 ID만 적는다 — 옵션은 거부된다. '승인한 커밋 뒤에 검토하지 않은 커밋'으로 멈춘 작업은 `gate`를 다시 적지 말고 `--review`로 다시 검토한다) · `{"quota_switch": []}`(대상을 좁히려면 작업 ID만) (여러 후보의 충돌 여부는 `python3 orchestration/tools/gate.py --plan`으로 미리 볼 수 있다)
- 새 작업 추가처럼 `tasks.yaml` 본문 편집이 꼭 필요할 때만 직접 고치고 `python3 orchestration/tools/validate_dag.py` 오류 0을 확인한다. **이미 구현이 끝난 작업의 guarantees를 넓히지 않는다**(검토가 그 기준으로 차단한다) — 넓혀야 하면 새 작업으로 낸다
- 워커 질문에 답: `{"reply": {"id": "<메시지 ID>", "body": "…"}}` (또는 직접 `orca orchestration reply --id <메시지 ID> --body '…'`)
- 범위 결정·승인이 필요한 것, 여기서 풀 수 없는 것: `{"hold": {"task": "<ID>", "reason": "마스터 결정 대기: …"}}`와 `{"send": {"to": "run:{master_run}", "type": "escalation", "subject": "<ID> 결정 필요", "body": "<선택지와 권고>"}}`를 적는다(`{master_run}`이 비어 있으면 `send`는 생략하고 `issue`로 남긴다). 답을 기다리지 않는다(마스터가 `run:{work_run}`에 답을 보내면 다음 판단 세션이 처리한다)

## 규칙
- 한 일마다 가장 작은 조치 하나. 워커를 기다리지 않는다(투입 요청했으면 끝 — 보고는 스크립트가 받는다). `orca orchestration ask`·`check`는 쓰지 않는다.
- 모든 조치를 `requests.jsonl`로만 남겼다면 커밋할 필요가 없다(세션 종료 직후 `drive.py`가 반영하고 `[L0] drive:`로 커밋한다). `tasks.yaml` 등을 직접 고쳤을 때만 `state/drive*`·`state/kit.db*`를 빼고 커밋한다: `git add -- orchestration && git reset -q -- orchestration/state/drive.json orchestration/state/drive orchestration/state/kit.db orchestration/state/kit.db-wal orchestration/state/kit.db-shm && git commit -m "[L0] 판단 {n}: <요약>"`.
- 코드·증적·통합 브랜치는 직접 고치지 않는다.

## 종료
`worker_done` 본문 첫 줄 `판단: <일마다 한 조치를 한 줄로>`, 옵션 `--outcome succeeded`. 마스터에 올린 것이 있으면 적는다.
