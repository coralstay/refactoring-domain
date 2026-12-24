---
title: refactoring-domain 기술 스택 · 공식 문서 · 표준·오픈소스 추적 허브
description: 'refactoring-domain의 반례 주도 이중 진화 루프 Python CLI, 줄 단위 JSON 차분 오라클, TLA+·Quint·Alloy 6·Lean 4·Z3 정형 검증 템플릿 및 하드닝 테스트 전 기술 스택 추적 지도'
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-24'
updated_date: '2026-12-24'
---
<!--
[왜] refactoring-domain 기술 스택을 코드·공식 문서·표준/오픈소스로 1:1 추적한다.
[동작] catalog.json에서 영역별 문서와 전체 기술 표를 결정론적으로 렌더링한다.
[확인] python3 scripts/generate_tech_stack_docs.py --check 및 python3 -m unittest scripts/test_tech_stack_docs.py -v 실행으로 검증한다.
[한계] 오프라인 정합성만 검증하며 외부 URL 응답 코드는 별도 점검 대상이다.
-->

# refactoring-domain 기술 스택 · 공식 문서 · 표준·오픈소스 추적 허브

이 디렉터리는 `refactoring-domain` 저장소에 적용된 전체 기술 스택을 **우리 코드 → 공식 문서 루트 → 공식 문서 세부 절 → 표준·오픈소스 고정 참조** 4단계로 추적하는 단일 정본 허브입니다.

- **단일 정본 데이터**: [`catalog.json`](catalog.json) (총 **8종 기술** · 공식 문서 세부 절 **9건** · 표준/오픈소스 고정 참조 **2건**)
- **자동 무결성 검증**: `python3 scripts/generate_tech_stack_docs.py --check` (로컬 경로 실존 · 움직이는 브랜치 금지 · 워크플로 커버리지 · 마크다운 일치)
- **연계 문서**: [상세 아키텍처 · 운영 가이드 (docs/GUIDE.md)](../GUIDE.md)
- **연계 문서**: [보안 · 실행 경계 (docs/security-boundary.md)](../security-boundary.md)
- **연계 문서**: [참고 정본 · 근거 (docs/references.md)](../references.md)
- **연계 문서**: [표준 검증 리포트 (VERIFICATION.md)](../docsync/VERIFICATION.md)

---

## 1. 영역별 상세 추적 문서

| 영역 문서 | 포함 기술 수 | 다루는 범위 |
| :--- | ---: | :--- |
| [01. 무의존 Python 진화 루프 · 차분 오라클 · 정형 검증 템플릿](01-python-cli-and-formal-templates.md) | 4 | Python 3.9+ 표준 라이브러리 CLI, JSON Schema·줄 단위 JSON 차분 오라클, TLA+/Quint 상태 전이 템플릿, Alloy 6·Lean 4·Z3 SMT 정형 검증 템플릿 |
| [02. 시드 재현 하드닝 · 단위 테스트 · Ruff · 문서 일관성](02-verification-and-governance.md) | 4 | 비결정성 5요소 감사·시드 재현 원리, unittest 하드닝·계약 스위트, Ruff·coverage.py, docsync v2·source-header 계층 |

---

## 2. 전체 기술 스택 한눈에 보기

| 영역 | 기술 | 버전 / 고정 기준 | 역할 요약 | 공식 문서 | 상세 추적 카드 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 01. 무의존 Python 진화 루프 · 차분 오라클 · 정형 검증 템플릿 | **Python 3.9+ Standard Library (Counterexample-Driven Loop)** | `Python 3.9+ (외부 런타임 의존성 0개)` | 비결정성 5요소 정적 진단(NONDET-01~05), 사람 불변식 승인 SHA-256 잠금, 반례 주도 이중 진화 루프를 표준 라이브러리만으로 구현 | [공식 문서](https://docs.python.org/3/library/index.html) | [상세 추적](01-python-cli-and-formal-templates.md#python-39-standard-library-counterexample-driven-loop-python-39-외부-런타임-의존성-0개) |
| 01. 무의존 Python 진화 루프 · 차분 오라클 · 정형 검증 템플릿 | **JSON Schema & Line-Oriented JSONL Differential Oracle** | `JSON Schema 2020-12 · JSONL Diff Oracle` | 구현 전후 출력을 줄 단위 JSON으로 1:1 대조하고 발견된 반례를 영구 seeds.jsonl 회귀 코퍼스로 편입 | [공식 문서](https://json-schema.org/draft/2020-12/json-schema-core) | [상세 추적](01-python-cli-and-formal-templates.md#json-schema--line-oriented-jsonl-differential-oracle-json-schema-2020-12--jsonl-diff-oracle) |
| 01. 무의존 Python 진화 루프 · 차분 오라클 · 정형 검증 템플릿 | **TLA+ & Quint (State-Transition Model Checking)** | `TLA+ (TLC) · Quint Templates` | 순수 도메인 코어의 상태 전이 불변식 위반과 교착 반례를 모델 체커로 사전 탐색하는 템플릿·어댑터 제공 | [공식 문서](https://lamport.azurewebsites.net/tla/tla.html) | [상세 추적](01-python-cli-and-formal-templates.md#tla--quint-state-transition-model-checking-tla-tlc--quint-templates) |
| 01. 무의존 Python 진화 루프 · 차분 오라클 · 정형 검증 템플릿 | **Alloy 6 · Lean 4 · Z3 SMT Solver** | `Alloy 6 · Lean 4 · Z3 Templates` | 관계형 다중성·권한 경계(Alloy 6), 소형 실행 오라클(Lean 4), 분기 규칙 동치성 UNSAT 판정(Z3) 템플릿 연계 | [공식 문서](https://lean-lang.org/documentation/) | [상세 추적](01-python-cli-and-formal-templates.md#alloy-6--lean-4--z3-smt-solver-alloy-6--lean-4--z3-templates) |
| 02. 시드 재현 하드닝 · 단위 테스트 · Ruff · 문서 일관성 | **Seed-Deterministic Testing (FoundationDB / Hypothesis Principles)** | `NONDET-01~05 · seeds.jsonl` | 시각·난수·해시 순서·전역 상태 등 5대 비결정성 원인을 정적 탐지하고 시드 100% 재현 반례 검증을 강제 | [공식 문서](https://hypothesis.readthedocs.io/en/latest/) | [상세 추적](02-verification-and-governance.md#seed-deterministic-testing-foundationdb--hypothesis-principles-nondet-0105--seedsjsonl) |
| 02. 시드 재현 하드닝 · 단위 테스트 · Ruff · 문서 일관성 | **Python unittest (Hardening · Ledger · CLI Contract)** | `54/57 Passing (3 External-Tool Skips)` | 소스 무변경 경계·SHA-256 승인 잠금·오라클·CLI 계약을 오프라인 unittest 스위트로 검증 | [공식 문서](https://docs.python.org/3/library/unittest.html) | [상세 추적](02-verification-and-governance.md#python-unittest-hardening--ledger--cli-contract-5457-passing-3-external-tool-skips) |
| 02. 시드 재현 하드닝 · 단위 테스트 · Ruff · 문서 일관성 | **Ruff & coverage.py** | `Ruff (target py39, line-length 100) · branch coverage` | Python 3.9 하위 호환 린트·import 정렬과 도메인 코어 분기 커버리지 기준 관리 | [공식 문서](https://docs.astral.sh/ruff/) | [상세 추적](02-verification-and-governance.md#ruff--coveragepy-ruff-target-py39-line-length-100--branch-coverage) |
| 02. 시드 재현 하드닝 · 단위 테스트 · Ruff · 문서 일관성 | **docsync v2 & source-header** | `docsync v2 · source-header` | cli_engine 문서 매트릭스·원시 unittest/gitleaks 재파싱 및 전 파일 YAML 4절 주석 강제 | [공식 문서](https://github.com/coralstay/docsync) | [상세 추적](02-verification-and-governance.md#docsync-v2--source-header-docsync-v2--source-header) |
