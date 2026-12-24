---
title: refactoring-domain 기술 스택 — 02. 시드 재현 하드닝 · 단위 테스트 · Ruff · 문서 일관성
description: '비결정성 5요소 감사·시드 재현 원리, unittest 하드닝·계약 스위트, Ruff·coverage.py, docsync v2·source-header 계층'
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-24'
updated_date: '2026-12-24'
---
<!--
[왜] 02. 시드 재현 하드닝 · 단위 테스트 · Ruff · 문서 일관성 영역의 기술 근거·코드·공식 문서 참조를 고정한다.
[동작] docs/tech-stack/catalog.json에서 영역별 기술 카드를 렌더링한다.
[확인] python3 scripts/generate_tech_stack_docs.py --check 실행으로 1:1 일치를 검증한다.
[한계] 외부 문서 URL 도달 가능성은 오프라인 --check 범위 밖이다.
-->

# 02. 시드 재현 하드닝 · 단위 테스트 · Ruff · 문서 일관성

> 상위 허브: [refactoring-domain 기술 스택 추적 허브](README.md) · 단일 정본: [`catalog.json`](catalog.json)

비결정성 5요소 감사·시드 재현 원리, unittest 하드닝·계약 스위트, Ruff·coverage.py, docsync v2·source-header 계층

---

## Seed-Deterministic Testing (FoundationDB / Hypothesis Principles) (`NONDET-01~05 · seeds.jsonl`)

- **분류**: 결정론적 재현 테스트
- **역할**: 시각·난수·해시 순서·전역 상태 등 5대 비결정성 원인을 정적 탐지하고 시드 100% 재현 반례 검증을 강제
- **공식 문서 루트**: [https://hypothesis.readthedocs.io/en/latest/](https://hypothesis.readthedocs.io/en/latest/)
- **소스 공개 경계**: `standard` (공식 표준·규격 또는 플랫폼 내장 — 공식 문서 참조)

### 1. 우리 코드 적용 지점

| 경로 | 적용 내용 |
| :--- | :--- |
| [`docs/references.md`](../../docs/references.md) | FoundationDB·TigerBeetle·Hypothesis 시드 재현 원리 정리 |
| [`tests/test_evolve_hardening.py`](../../tests/test_evolve_hardening.py) | 진화 루프 시드·경계 하드닝 테스트 |

### 2. 공식 문서 세부 절 · 동작 원리

| 주제 | 공식 문서 | 동작 원리 |
| :--- | :--- | :--- |
| Property-Based & Deterministic Seed Testing | [링크](https://hypothesis.readthedocs.io/en/latest/) | 무작위 반례를 고정 시드로 영구 보존해 회귀 재발 방지 |

---

## Python unittest (Hardening · Ledger · CLI Contract) (`54/57 Passing (3 External-Tool Skips)`)

- **분류**: 단위 · 보안 하드닝 검증
- **역할**: 소스 무변경 경계·SHA-256 승인 잠금·오라클·CLI 계약을 오프라인 unittest 스위트로 검증
- **공식 문서 루트**: [https://docs.python.org/3/library/unittest.html](https://docs.python.org/3/library/unittest.html)
- **소스 공개 경계**: `standard` (공식 표준·규격 또는 플랫폼 내장 — 공식 문서 참조)

### 1. 우리 코드 적용 지점

| 경로 | 적용 내용 |
| :--- | :--- |
| [`tests/test_checker_hardening.py`](../../tests/test_checker_hardening.py) | 정적 비결정성 검사기 하드닝 테스트 |
| [`tests/test_ledger_hardening.py`](../../tests/test_ledger_hardening.py) | 사람 승인 SHA-256 해시 원장 무결성 테스트 |
| [`tests/test_cli_contract.py`](../../tests/test_cli_contract.py) | CLI 입출력·오류 봉투 계약 테스트 |

### 2. 공식 문서 세부 절 · 동작 원리

| 주제 | 공식 문서 | 동작 원리 |
| :--- | :--- | :--- |
| Python unittest | [링크](https://docs.python.org/3/library/unittest.html) | 외부 정형 도구 미설치 환경에서도 핵심 루프·보안 계약을 오프라인 검증 |

---

## Ruff & coverage.py (`Ruff (target py39, line-length 100) · branch coverage`)

- **분류**: 정적 린트 · 분기 커버리지
- **역할**: Python 3.9 하위 호환 린트·import 정렬과 도메인 코어 분기 커버리지 기준 관리
- **공식 문서 루트**: [https://docs.astral.sh/ruff/](https://docs.astral.sh/ruff/)
- **오픈소스 · 표준 저장소**: [https://github.com/astral-sh/ruff](https://github.com/astral-sh/ruff) (`0.14.10`)

### 1. 우리 코드 적용 지점

| 경로 | 적용 내용 |
| :--- | :--- |
| [`pyproject.toml`](../../pyproject.toml) | Ruff target-version=py39 및 coverage branch=true 설정 |

### 2. 공식 문서 세부 절 · 동작 원리

| 주제 | 공식 문서 | 동작 원리 |
| :--- | :--- | :--- |
| Ruff Configuration | [링크](https://docs.astral.sh/ruff/configuration/) | 정적 린트와 코드 일관성 자동 검증 |

---

## docsync v2 & source-header (`docsync v2 · source-header`)

- **분류**: 문서 일관성 · 4절 주석 정적 린트
- **역할**: cli_engine 문서 매트릭스·원시 unittest/gitleaks 재파싱 및 전 파일 YAML 4절 주석 강제
- **공식 문서 루트**: [https://github.com/coralstay/docsync](https://github.com/coralstay/docsync)
- **오픈소스 · 표준 저장소**: [https://github.com/coralstay/docsync](https://github.com/coralstay/docsync) (`72af3e40225236dafcda09ea668db8650ca8585f`)

### 1. 우리 코드 적용 지점

| 경로 | 적용 내용 |
| :--- | :--- |
| [`.docsync.json`](../../.docsync.json) | cli_engine 매니페스트 및 원시 테스트/보안 수집기 |
| [`.source-header.json`](../../.source-header.json) | 4절 주석 정적 린트 설정 |

### 2. 공식 문서 세부 절 · 동작 원리

| 주제 | 공식 문서 | 동작 원리 |
| :--- | :--- | :--- |
| docsync v2 Verification Engine | [링크](https://github.com/coralstay/docsync) | 원시 XML/JSON 사실 원장과 문서 간 불일치 차단 |
