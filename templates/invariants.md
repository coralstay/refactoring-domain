# Domain Invariants and State Transitions

> 본 문서는 대상 저장소의 도메인 불변식과 상태 전이 계약 정본이다.
> 변경 후에는 반드시 사람이 내용을 검토하고 `refactoring-domain triage approve-spec <repo> --approver <이름>`으로 SHA-256 승인을 갱신한다.

## 1. 도메인 가정 및 불변식 (`req-lint` 추적 연계)

| ID | 유형 | 요구사항 · 불변식 명세 | 검증 수단 (`TLA+` / `Alloy` / `Lean 4` / `Z3` / `Seed`) |
| :--- | :--- | :--- | :--- |
| `INV-001` | `Invariant` | 상태 전이는 허용된 전이 표 밖의 상태로 이동하지 않아야 한다 (`Safety`). | `TLA+`, 시드 속성 테스트 |
| `INV-002` | `Invariant` | 동일 입력과 동일 시드·가상 시각에 대해 순수 도메인 코어는 항상 동일한 결과를 반환해야 한다. | `refactoring-domain probe`, 줄 단위 `JSON` 차분 오라클 |
| `INV-003` | `Equivalence` | 리팩토링 전후 분기 규칙은 의도적 사양 변경 항목(`spec_gap`)을 제외하고 모든 유효 입력에서 동치여야 한다. | `Z3` (`old != new` `UNSAT`), 차분 오라클 |

## 2. 상태 전이 허용 표

| 현재 상태 | 이벤트 / 커맨드 | 다음 상태 | 사전조건 (Guard) |
| :--- | :--- | :--- | :--- |
| `INIT` | `activate` | `ACTIVE` | 유효한 초기 입력 |
| `ACTIVE` | `complete` | `DONE` | 종료 불변식 충족 |
| `ACTIVE` | `cancel` | `CANCELLED` | 취소 가능 상태 |

## 3. 비결정성 격리 경계

- 도메인 코어 경로 내부에서는 시스템 시각(`now`), 전역 난수(`random` / `UUID`), 네트워크 · 데이터베이스 · 파일 입출력, 전역 가변 상태를 직접 호출하지 않고 매개변수로 주입한다.
