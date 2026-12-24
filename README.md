---
title: refactoring-domain
description: 반례 주도 이중 진화 루프 기반 도메인 로직 리팩토링(Domain Refactoring) 보편 검증 명령줄 인터페이스
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-20'
updated_date: '2026-12-20'
---

# refactoring-domain

<!-- [왜] req-lint(요구사항 정형화)와 refactoring-mechanical(행위 보존 구조 정리) 이후의 2차 도메인 로직 리팩토링에서 반례·비결정성 오염·명세 괴리를 어느 저장소에서나 동일한 이중 진화 루프로 수렴 판정해야 한다. -->
<!-- [동작] probe(Git 시간적 결합도·도메인 코어 비결정성 5요소 진단), run(고정 시드 선행 재실행·줄 단위 JSON 차분 오라클·보편 검증기 실행), triage(반례 3갈래 강제 분류·사람 승인 해시·사고 편입), check(CONV-01~06 상태 기반 수렴 게이트), evolve(외부 루프 도구 코퍼스 검증)를 제공한다. -->
<!-- [확인] python3 -B -m unittest discover -s tests -v, /usr/bin/python3 -B -m unittest discover -s tests -v, cli-audit ./refactoring-domain.py --help-contract --broken-pipe --strict, ruff check ., source-header lint --strict ., docsync check . --strict, ./refactoring-domain.py evolve corpus --strict 통과로 확인한다. -->
<!-- [한계] 본 도구는 Python 3.9+ 표준 라이브러리 전용 게이트·차분 오라클 러너·템플릿 제공기이며, TLA+·Alloy 6·Lean 4·Z3 바이너리를 내장하지 않고 호스트 설치 도구를 연결 실행한다. -->

- **소개**: **도메인 로직 리팩토링(Domain Refactoring) 전용** 무의존성 `Python 3.9+` 명령줄 인터페이스입니다. `req-lint` ➔ `refactoring-mechanical` ➔ `refactoring-domain` 3단 보편 파이프라인의 3축을 담당하며, **개별 저장소의 반례 주도 수렴 루프(내부 루프)**와 **도구 3종 자체의 회귀 코퍼스 진화 루프(외부 루프)**를 단일 원장(`.refactoring-domain/`)으로 연결합니다.
- **실측 · 특징**: 시스템 `Python 3.9` 이상 표준 라이브러리 단독 실행(외부 패키지 의존성 `0`건 · 네트워크 호출 `0`건), 6개 서브커맨드(`init` · `probe` · `run` · `triage` · `check` · `evolve`), `NONDET-01`~`NONDET-05` 도메인 코어 비결정성 5요소 정적 스캐너, `Git` 시간적 결합도 분석기, 언어 무관 줄 단위 `JSON` 시드 차분 오라클 러너, `CONV-01`~`CONV-06` 상태 기반 수렴 게이트, `CLI-01`~`CLI-09` 및 `AE-01`~`AE-09` 규격 준수.
- **설치 · CLI**: [`./refactoring-domain.py`](refactoring-domain.py) (`~/githubs/bin/refactoring-domain` 심볼릭 링크 · `v0.1.0`) · [`schemas/`](schemas/) 계약 5종 · [`templates/`](templates/) 업종 중립 보편 템플릿 8종 · [`corpus/`](corpus/) 3종 도구 교차 회귀 코퍼스 7종
- **설계 · 운영 문서**: [상세 아키텍처 · 운영 가이드 (`docs/GUIDE.md`)](docs/GUIDE.md) · [보안 · 실행 경계 (`docs/security-boundary.md`)](docs/security-boundary.md) · [전체 문서 색인 (`docs/README.md`)](docs/README.md) · [기술 스택 8종 추적 허브](docs/tech-stack/README.md)
- **실측 · 근거**: [표준 검증 리포트 (`docs/docsync/VERIFICATION.md`)](docs/docsync/VERIFICATION.md) · [단일 사실 원장 (`docs/docsync/facts.v1.json`)](docs/docsync/facts.v1.json) · [참고 정본 (`docs/references.md`)](docs/references.md) · [`LICENSE`](LICENSE)

---

## 1. 핵심 구조

`refactoring-mechanical`의 1회성 직선 순서 잠금과 달리, `refactoring-domain`는 **반례 주도 수렴 루프(`Counterexample-Guided Refinement`)**와 **단방향 강화 잠금(`Ratchet`)**으로 동작한다. 검출된 모든 반례는 `code_bug`(시드 영구 승격), `spec_gap`(`req-lint` 연계 명세 갱신 + 사람 승인 해시), `tool_gap`(대상 도구 회귀 픽스처 추출) 중 하나로 닫혀야만 수렴 게이트(`check`)를 통과한다.

```mermaid
flowchart LR
    Probe["probe<br/>Git 시간적 결합도 · 비결정성 5요소"] --> Run["run<br/>고정 시드 · JSON 차분 오라클 · 보편 검증기"]
    Run -->|"반례 검출 (open)"| Triage["triage<br/>code_bug · spec_gap · tool_gap"]
    Triage -->|"code_bug -> seeds.jsonl<br/>spec_gap -> invariants.md 승인"| Run
    Triage -->|"tool_gap -> fixture.json"| Evolve["evolve (외부 루프)<br/>req-lint · mechanical · domain 코퍼스 검증"]
    Run -->|"open 0건 · 트리 일치"| Check["check<br/>CONV-01~CONV-06 수렴 판정"]
```

| 서브커맨드 | 역할 | 영구 원장 영향 |
| :--- | :--- | :--- |
| **`init`** | `.refactoring-domain/` 4종 원장과 업종 중립 템플릿(`TLA+` · `Quint` · `Alloy 6` · `Lean 4` · `Z3` · `JSON` 차분 어댑터) 비파괴 배치 | `config.json`, `invariants.md`, `seeds.jsonl`, `triage.jsonl` |
| **`probe`** | `Git` 시간적 결합도, 도메인 코어 비결정성 5요소(`NONDET-01`~`05`), 호스트 보편 도구 탐지 | 읽기 전용 |
| **`run`** | `seeds.jsonl` 영구 시드 선행 재실행, 줄 단위 `JSON` 시드 차분 오라클 및 외부 보편 검증기 실행 | `triage.jsonl` (`open` 기록), `last_run.json` |
| **`triage`** | `open` 반례 3갈래 분류(`resolve`), `invariants.md` 사람 승인 `SHA-256` 봉인(`approve-spec`), `troubleshooting` 사고 편입(`import-incident`) | `triage.jsonl`, `seeds.jsonl`, `approval.json`, `tool-fixtures/` |
| **`check`** | `CONV-01`~`CONV-06` 상태 기반 수렴 판정(`open` 0건, 승인 해시 일치, 시드 무결성, `Git` 작업 트리 신선도, 순수성 기준) | 읽기 전용 |
| **`evolve`** | `tool_gap` 회귀 픽스처 코퍼스 일괄 실행 및 기준선 대비 회귀(`regression`) · 개선(`improvement`) 판정 | 읽기 전용 |

---

## 2. 저장소 구조

```text
refactoring-domain/
├── refactoring-domain.py             # 최상위 실행 명령줄 인터페이스 진입점 (Python 3.9+, 0755)
├── refactoring_domain/               # 함수형 코어 · 명령형 셸 분리 패키지 (10개 모듈)
│   ├── __init__.py · models.py    # 버전 · 불변 도메인 모델
│   ├── runtime.py                 # CLI-01~CLI-09 · NO_COLOR · 살균 · 6키 JSON 봉투 · SIGPIPE 141
│   ├── ledger.py                  # .refactoring-domain/ 원자적 읽기/쓰기 · 작업 트리 SHA-256 지문
│   ├── probe.py                   # Python AST · 다언어 비결정성 5요소 스캐너 · Git 공변경 분석 · 호스트 도구 탐지
│   ├── oracle.py                  # 고정 시드 선행 재실행 · 줄 단위 JSON 차분 오라클 · 외부 검증기 실행
│   ├── triage.py                  # code_bug/spec_gap/tool_gap 분류 · 사람 승인 봉인 · 사고 편입
│   ├── checker.py                 # CONV-01~CONV-06 상태 기반 수렴 판정 게이트
│   ├── evolve.py                  # 외부 루프 다중 도구 회귀 코퍼스 실행 및 기준선 대조
│   ├── scaffolder.py              # init 원장 및 보편 템플릿 비파괴 배치
│   └── cli.py                     # 표준 6절 도움말 및 6개 서브커맨드 라우터
├── templates/                     # 업종 중립 보편 템플릿 8종 (invariants.md · spec.tla · spec.cfg · spec.qnt · model.als · Oracle.lean · equiv_z3.py · diff_adapter.py)
├── schemas/                       # JSON Schema 2020-12 계약 5종
├── corpus/                        # 외부 루프 3종 교차 회귀 픽스처 7종 (refactoring-domain 5 · req-lint 1 · refactoring-mechanical 1)
├── docs/                          # GUIDE.md · security-boundary.md · README.md · docsync/
├── tests/                         # probe · 내부 루프 종단 · 외부 루프 evolve · 템플릿 실도구 스모크 · 변이 강화 · CLI-01~09 계약 테스트 11개 스위트
├── .docsync.json · .source-header.json · pyproject.toml
└── LICENSE                        # GNU AGPL-3.0-only
```

---

## 3. 빠른 시작

```bash
# 1) 대상 저장소에 .refactoring-domain/ 원장과 업종 중립 보편 템플릿 배치
./refactoring-domain.py init /path/to/repo --domain-path src/domain --with all --json

# 2) 도메인 코어 비결정성 5요소 · Git 시간적 결합도 · 호스트 보편 도구 진단
./refactoring-domain.py probe /path/to/repo --json

# 3) 고정 시드 선행 재실행 + 줄 단위 JSON 차분 오라클 + 외부 검증기 실행
./refactoring-domain.py run /path/to/repo --seed 42 --cases 50 --json

# 4) 반례 분류 (code_bug 시드 고정 / spec_gap 사람 승인 / tool_gap 픽스처 추출) 및 명세 승인
./refactoring-domain.py triage list /path/to/repo --json
./refactoring-domain.py triage resolve /path/to/repo --id ce-1234567890ab --as code_bug --json
./refactoring-domain.py triage approve-spec /path/to/repo --approver coralstay --json

# 5) 수렴 상태 판정 및 외부 루프 도구 코퍼스 검증
./refactoring-domain.py check /path/to/repo --strict --json
./refactoring-domain.py evolve ./corpus --strict --json

# 6) 저장소 자체 테스트 · 계약 감사 · 린트 · 문서 정합성 일괄 검증
python3 -B -m unittest discover -s tests -v
cli-audit ./refactoring-domain.py --help-contract --broken-pipe --strict
ruff check . && source-header lint --strict . && docsync check . --strict
```

---

## 4. 문서 지도

| 문서 | 경로 | 내용 |
| :--- | :--- | :--- |
| **상세 아키텍처 · 운영 가이드** | [`docs/GUIDE.md`](docs/GUIDE.md) | `Why · How · Verify · Limit` 설계 결정, 이중 진화 루프, 보편 도구 매트릭스, 줄 단위 `JSON` 차분 오라클 규약 |
| **보안 · 실행 경계** | [`docs/security-boundary.md`](docs/security-boundary.md) | 소스 무변경 경계, `AE-09` 파이프 격리, `shell=False`, `*.bak` 차단, 사람 승인 경계 |
| **전체 문서 색인** | [`docs/README.md`](docs/README.md) | 저장소 내 문서 · 스키마 · 템플릿 · 코퍼스 통합 색인 |
| **참고 정본 · 근거** | [`docs/references.md`](docs/references.md) | 연계 워크스페이스 도구 4종, 보편 검증 도구 출처 및 실무 근거 |
| **표준 검증 리포트** | [`docs/docsync/VERIFICATION.md`](docs/docsync/VERIFICATION.md) | `docsync` 단일 사실 원장 기반 기계 실측 요약 |
| **기술 스택 추적 허브** | [`docs/tech-stack/README.md`](docs/tech-stack/README.md) | 8종 기술 스택·공식 문서·표준/오픈소스 추적 지도 |

---

## 5. 적용 경계 및 라이선스

- **적용 경계**: 요구사항 문법 검사는 `req-lint`, 행위 보존 구조 · `PostgreSQL` 락 안전 리팩토링은 `refactoring-mechanical`, 일반 Python 계층 적합성 · 추상 구문 트리 변이 감사는 `engineering-baselines`(`arch-fitness.py` · `mut-audit.py`)에 위임하며 중복 구현하지 않는다. `refactoring-domain`는 외부 정형 검증기 바이너리를 내장하지 않고 호스트 설치 도구를 연결 실행한다.
- **라이선스**: 본 저장소는 `GNU AGPL-3.0-only` 라이선스를 따릅니다([`LICENSE`](LICENSE)).
