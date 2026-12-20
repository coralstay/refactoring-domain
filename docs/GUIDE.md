---
title: refactoring-domain-guide
description: 반례 주도 이중 진화 루프 도메인 리팩토링 검증기(refactoring-domain) 상세 아키텍처(Why·How·Verify·Limit), 보편 도구 매트릭스 및 줄 단위 JSON 차분 오라클 규약
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-20'
updated_date: '2026-12-20'
---

# refactoring-domain 상세 아키텍처 및 운영 가이드

<!-- [왜] 루트 README.md의 간결함을 유지하면서 반례 주도 이중 진화 루프의 설계 결정(Why·How·Verify·Limit), CONV-01~CONV-06 수렴 기준, NONDET-01~NONDET-05 비결정성 규칙 및 줄 단위 JSON 오라클 규약을 단일 정본으로 보존한다. -->
<!-- [동작] 3단 워크스페이스 파이프라인(req-lint -> refactoring-mechanical -> refactoring-domain)의 분담 경계, 6개 서브커맨드 입출력 계약, 외부 루프 코퍼스 검증 형식을 명시한다. -->
<!-- [확인] unittest(기본 python3 및 /usr/bin/python3), cli-audit --help-contract --broken-pipe --strict, ruff check ., source-header lint --strict ., docsync check . --strict, ./refactoring-domain.py evolve ./corpus --strict 통과로 확인한다. -->
<!-- [한계] 본 도구는 게이트·오라클 러너·원장 관리에 집중하며 외부 정형 검증기(TLA+·Alloy 6·Lean 4·Z3) 바이너리 설치와 대상 저장소 도메인 어댑터 작성은 호출자 환경에 위임한다. -->

## 1. 설계 결정 (`Why · How · Verify · Limit`)

| 항목 | 내용 |
| :--- | :--- |
| **1. 왜 필요한가 (`Why`)** | `req-lint`가 요구사항을 정형화하고 `refactoring-mechanical`가 행위 보존 구조 정리를 끝낸 뒤에도, 실제 도메인 로직 리팩토링은 반례 검출과 명세·코드 수정을 반복하는 탐색 과정이다. 일회성 직선 순서 잠금은 이 반복 루프와 충돌하며, 개별 저장소와 도구 3종이 함께 진화하려면 모든 반례와 오탐·미탐이 실행 가능한 영구 회귀 자산으로 닫혀야 한다. |
| **2. 어떻게 동작하는가 (`How`)** | 대상 저장소 `.refactoring-domain/`에 4개 영구 원장(`config.json`, `invariants.md`, `seeds.jsonl`, `triage.jsonl`)을 유지한다.<br>• **내부 루프 (개별 저장소)**: `probe`(Git 시간적 결합도 + `NONDET-01`~`05` 비결정성 스캔) ➔ `run`(`seeds.jsonl` 선행 재실행 + 줄 단위 `JSON` 시드 차분 오라클 + 외부 보편 검증기 실행, 실패 시 `triage.jsonl`에 `open` 자동 기록) ➔ `triage`(모든 `open` 반례를 `code_bug` 시드 고정 · `spec_gap` 사람 승인 해시 · `tool_gap` 픽스처 추출 중 하나로 종결) ➔ `check`(`CONV-01`~`CONV-06` 상태 수렴 판정).<br>• **외부 루프 (도구 3종 자체)**: `triage --as tool_gap`으로 추출된 실행 픽스처(`fixture.json`)를 코퍼스에 누적하고, `evolve`가 `req-lint` · `refactoring-mechanical` · `refactoring-domain`를 일괄 재실행해 기존 통과 회귀 `0`건과 신규 결함 개선을 판정한다. |
| **3. 무엇으로 확인하는가 (`Verify`)** | • 기본 `python3` 및 시스템 `/usr/bin/python3`(3.9)에서 4개 테스트 스위트 전수 통과<br>• 고의 결함 주입 ➔ `run` 반례 검출 ➔ `check` 차단 ➔ `code_bug` 시드 고정 ➔ 수정 후 통과 ➔ 동일 결함 재주입 시 고정 시드 즉시 차단 종단 반증<br>• `tool_gap` 픽스처 추출 ➔ `evolve` 실패/수정 후 개선(`improvement`) 및 회귀(`regression`) 차단 종단 검증<br>• `cli-audit`, `ruff`, `source-header`, `docsync`, `evolve ./corpus --strict` 종료 코드 `0` |
| **4. 어디까지이고 대가 · 한계는 무엇인가 (`Limit`)** | • 요구사항 문법 검사(`req-lint`), 행위 보존 구조·`PostgreSQL` 락 리팩토링(`refactoring-mechanical`), 계층 적합성·추상 구문 트리 변이(`engineering-baselines`)는 중복 구현하지 않고 호출 연결한다.<br>• `Catala`, `UPPAAL`, `Antithesis`, `Dafny` 식 특수·상용·전 코드 부착 증명은 제외하고 보편 도구만 연결한다.<br>• `evolve`는 도구 소스코드를 자동 수정하지 않으며 회귀 검증 판정까지만 수행한다. |

## 2. 비결정성 5요소 정적 규칙 (`NONDET-01` ~ `NONDET-05`)

100% 시드 재현 가능한 순수 도메인 코어를 유지하기 위해 `probe`가 아래 5개 요소를 탐지한다.

| 규칙 ID | 요인 | 탐지 대상 (Python 추상 구문 트리 및 다언어 패턴) | 조치 방향 |
| :--- | :--- | :--- | :--- |
| **`NONDET-01`** | `wall_clock` | `datetime.now/utcnow/today`, `date.today`, `time.time/monotonic/sleep`, `Date.now`, `Instant.now`, `SystemTime::now` | 가상 시계·시각 매개변수 주입 |
| **`NONDET-02`** | `random_or_uuid` | `random.*`(`Random` 제외), `secrets.*`, `os.urandom`, `uuid1/uuid4`, `Math.random`, `UUID.randomUUID`, `thread_rng` | 시드 기반 난수·식별자 생성기 주입 |
| **`NONDET-03`** | `external_io` | `socket`, `http`, `urllib`, `requests`, `psycopg*`, `sqlalchemy`, `sqlite3`, `subprocess`, `open()`, `Path.read_text/write_text`, `fetch`, `JdbcTemplate`, `std::fs::` | 명령형 셸(어댑터 계층)로 입출력 분리 |
| **`NONDET-04`** | `env_or_global_state` | `os.environ`, `os.getenv`, `os.getcwd`, `global` 문, `process.env`, `System.getenv`, `std::env::var` | 불변 설정 객체 매개변수 전달 |
| **`NONDET-05`** | `nondeterministic_order` | 집합 리터럴 직접 순회(`for x in {...}`), 메모리 주소 기반 `id()` 호출 | 정렬된 시퀀스 또는 명시적 키 기준 정렬 |

## 3. 줄 단위 `JSON` 차분 오라클 규약 (`domain-oracle.v1`)

언어와 무관하게 `reference_cmd`(기존 구현 또는 `Lean 4` 컴파일 오라클)와 `candidate_cmd`(리팩토링 구현)를 연결한다.

- **요청 (`stdin`, 1줄 = 1 `JSON` 객체)**:
  ```json
  {"seed": 42, "step": 0, "input": {"x": 10, "delta": -3}}
  ```
- **응답 (`stdout`, 1줄 = 1 `JSON` 객체, 요청과 동일한 줄 수)**:
  ```json
  {"ok": true, "output": {"result": 7}}
  ```
- 두 구현의 정규화 `JSON` 응답(`sort_keys=True`)이 1건이라도 다르면 `run`이 결정론적 반례 ID(`ce-<sha256[:12]>`)와 재현 시드를 `triage.jsonl`에 `open` 상태로 기록하고 종료 코드 `1`을 반환한다.

## 4. 상태 기반 수렴 불변식 (`CONV-01` ~ `CONV-06`)

| 항목 | 판정 기준 | 실패 시 해결 명령 |
| :--- | :--- | :--- |
| **`CONV-01`** | `triage.jsonl`의 `open` 반례 건수 `0` | `refactoring-domain triage resolve <repo> --id <ID> --as code_bug\|spec_gap\|tool_gap` |
| **`CONV-02`** | `invariants.md`의 현재 `SHA-256`과 `approval.json` 사람 승인 해시 일치 | `refactoring-domain triage approve-spec <repo> --approver <이름>` |
| **`CONV-03`** | 모든 `code_bug` 분류 항목이 `seeds.jsonl`에 고정됨 | `refactoring-domain triage resolve <repo> --id <ID> --as code_bug` |
| **`CONV-04`** | `last_run.json`의 판정이 `PASS`이며 저장소 작업 트리 지문이 현재와 일치 | `refactoring-domain run <repo>` |
| **`CONV-05`** | 도메인 코어 비결정성 오염 건수가 상한(`--strict` 시 `0`) 이하 | `refactoring-domain probe <repo>` 확인 후 셸 분리 |
| **`CONV-06`** | 모든 `spec_gap` 분류의 `req_id`가 `invariants.md` 본문에 실제 존재 | 누락된 식별자를 `invariants.md`에 복원 후 재승인 |
