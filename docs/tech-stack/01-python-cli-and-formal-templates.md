---
title: refactoring-domain 기술 스택 — 01. 무의존 Python 진화 루프 · 차분 오라클 · 정형 검증 템플릿
description: 'Python 3.9+ 표준 라이브러리 CLI, JSON Schema·줄 단위 JSON 차분 오라클, TLA+/Quint 상태 전이 템플릿, Alloy 6·Lean 4·Z3 SMT 정형 검증 템플릿'
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-24'
updated_date: '2026-12-24'
---
<!--
[왜] 01. 무의존 Python 진화 루프 · 차분 오라클 · 정형 검증 템플릿 영역의 기술 근거·코드·공식 문서 참조를 고정한다.
[동작] docs/tech-stack/catalog.json에서 영역별 기술 카드를 렌더링한다.
[확인] python3 scripts/generate_tech_stack_docs.py --check 실행으로 1:1 일치를 검증한다.
[한계] 외부 문서 URL 도달 가능성은 오프라인 --check 범위 밖이다.
-->

# 01. 무의존 Python 진화 루프 · 차분 오라클 · 정형 검증 템플릿

> 상위 허브: [refactoring-domain 기술 스택 추적 허브](README.md) · 단일 정본: [`catalog.json`](catalog.json)

Python 3.9+ 표준 라이브러리 CLI, JSON Schema·줄 단위 JSON 차분 오라클, TLA+/Quint 상태 전이 템플릿, Alloy 6·Lean 4·Z3 SMT 정형 검증 템플릿

---

## Python 3.9+ Standard Library (Counterexample-Driven Loop) (`Python 3.9+ (외부 런타임 의존성 0개)`)

- **분류**: 도메인 리팩토링 진화 CLI
- **역할**: 비결정성 5요소 정적 진단(NONDET-01~05), 사람 불변식 승인 SHA-256 잠금, 반례 주도 이중 진화 루프를 표준 라이브러리만으로 구현
- **공식 문서 루트**: [https://docs.python.org/3/library/index.html](https://docs.python.org/3/library/index.html)
- **오픈소스 · 표준 저장소**: [https://github.com/python/cpython](https://github.com/python/cpython) (`v3.12.8`)

### 1. 우리 코드 적용 지점

| 경로 | 적용 내용 |
| :--- | :--- |
| [`refactoring-domain.py`](../../refactoring-domain.py) | CLI 실행 진입점 |
| [`refactoring_domain`](../../refactoring_domain) | 비결정성 진단·오라클·진화 루프·원장 모듈 패키지 |

### 2. 공식 문서 세부 절 · 동작 원리

| 주제 | 공식 문서 | 동작 원리 |
| :--- | :--- | :--- |
| Python Standard Library (ast · hashlib · subprocess) | [링크](https://docs.python.org/3/library/ast.html) | AST 기반 비결정성 정적 진단과 shell=False 안전 외부 도구 호출 |

---

## JSON Schema & Line-Oriented JSONL Differential Oracle (`JSON Schema 2020-12 · JSONL Diff Oracle`)

- **분류**: 차분 오라클 · 영구 반례 시드
- **역할**: 구현 전후 출력을 줄 단위 JSON으로 1:1 대조하고 발견된 반례를 영구 seeds.jsonl 회귀 코퍼스로 편입
- **공식 문서 루트**: [https://json-schema.org/draft/2020-12/json-schema-core](https://json-schema.org/draft/2020-12/json-schema-core)
- **소스 공개 경계**: `standard` (공식 표준·규격 또는 플랫폼 내장 — 공식 문서 참조)

### 1. 우리 코드 적용 지점

| 경로 | 적용 내용 |
| :--- | :--- |
| [`schemas`](../../schemas) | CLI 출력·원장·오라클 JSON Schema 디렉터리 |
| [`docs/GUIDE.md`](../../docs/GUIDE.md) | 줄 단위 JSON 차분 오라클 및 이중 진화 루프 규약 |

### 2. 공식 문서 세부 절 · 동작 원리

| 주제 | 공식 문서 | 동작 원리 |
| :--- | :--- | :--- |
| JSON Schema Draft 2020-12 | [링크](https://json-schema.org/draft/2020-12/json-schema-core) | 오라클 입력·출력·승인 원장의 기계 검증 계약 강제 |

---

## TLA+ & Quint (State-Transition Model Checking) (`TLA+ (TLC) · Quint Templates`)

- **분류**: 상태 전이 · 동시성 정형 검증
- **역할**: 순수 도메인 코어의 상태 전이 불변식 위반과 교착 반례를 모델 체커로 사전 탐색하는 템플릿·어댑터 제공
- **공식 문서 루트**: [https://lamport.azurewebsites.net/tla/tla.html](https://lamport.azurewebsites.net/tla/tla.html)
- **오픈소스 · 표준 저장소**: [https://github.com/informalsystems/quint](https://github.com/informalsystems/quint) (`v0.22.0`)

### 1. 우리 코드 적용 지점

| 경로 | 적용 내용 |
| :--- | :--- |
| [`templates`](../../templates) | spec.tla·spec.cfg·spec.qnt 정형 명세 템플릿 디렉터리 |
| [`docs/references.md`](../../docs/references.md) | TLA+/Quint 도입 근거 및 MongoDB 실무 회고 정리 |

### 2. 공식 문서 세부 절 · 동작 원리

| 주제 | 공식 문서 | 동작 원리 |
| :--- | :--- | :--- |
| Quint Specification Language | [링크](https://quint-lang.org/docs/lang) | 상태 머신 불변식을 실행 가능한 시뮬레이터·모델 체커로 반증 |

### 3. 표준 · 오픈소스 고정 참조

| 항목 | 고정 참조 | 근거 |
| :--- | :--- | :--- |
| informalsystems/quint v0.22.0 태그 | [참조](https://github.com/informalsystems/quint/releases/tag/v0.22.0) | Quint 정형 명세 도구 참조 릴리스 |

---

## Alloy 6 · Lean 4 · Z3 SMT Solver (`Alloy 6 · Lean 4 · Z3 Templates`)

- **분류**: 관계형 모델 · 정리 증명 · 동치성 판정
- **역할**: 관계형 다중성·권한 경계(Alloy 6), 소형 실행 오라클(Lean 4), 분기 규칙 동치성 UNSAT 판정(Z3) 템플릿 연계
- **공식 문서 루트**: [https://lean-lang.org/documentation/](https://lean-lang.org/documentation/)
- **오픈소스 · 표준 저장소**: [https://github.com/Z3Prover/z3](https://github.com/Z3Prover/z3) (`z3-4.13.4`)

### 1. 우리 코드 적용 지점

| 경로 | 적용 내용 |
| :--- | :--- |
| [`templates`](../../templates) | model.als·Oracle.lean·equiv_z3.py 정형 검증 템플릿 |
| [`docs/references.md`](../../docs/references.md) | AWS Cedar Lean 4 검증 주도 개발 및 Alloy/Z3 채택 근거 |

### 2. 공식 문서 세부 절 · 동작 원리

| 주제 | 공식 문서 | 동작 원리 |
| :--- | :--- | :--- |
| Lean 4 Documentation | [링크](https://lean-lang.org/documentation/) | 소형 참조 오라클 증명과 대량 차분 테스트 결합(AWS Cedar 패턴) |
| Z3 Theorem Prover Guide | [링크](https://microsoft.github.io/z3guide/) | old_rule(x) != new_rule(x)의 UNSAT 증명으로 분기 동치성 기계 판정 |

### 3. 표준 · 오픈소스 고정 참조

| 항목 | 고정 참조 | 근거 |
| :--- | :--- | :--- |
| Z3Prover/z3 z3-4.13.4 태그 | [참조](https://github.com/Z3Prover/z3/releases/tag/z3-4.13.4) | Z3 SMT 솔버 기준 릴리스 |
