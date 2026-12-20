---
title: refactoring-domain-docs-index
description: refactoring-domain 저장소의 문서 · JSON 스키마 · 업종 중립 보편 템플릿 · 외부 루프 코퍼스 전체 색인
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-20'
updated_date: '2026-12-20'
---

# refactoring-domain 전체 문서 색인

<!-- [왜] 저장소 내 설계 문서, 보안 경계, 도메인 계약 스키마, 보편 템플릿, 외부 루프 코퍼스 및 기계 실측 리포트를 단일 색인에서 추적하기 위해 작성한다. -->
<!-- [동작] 각 문서와 스키마·템플릿·코퍼스 자산의 상대 경로와 역할을 표로 정리한다. -->
<!-- [확인] docsync check . --strict의 docs_index 및 상대 링크 정합성 검사 통과로 확인한다. -->
<!-- [한계] 본 색인은 정적 경로 안내 문서이며 실행 결과 수치는 docs/docsync/VERIFICATION.md를 정본으로 한다. -->

## 1. 설계 · 운영 · 검증 문서

| 구분 | 문서 | 설명 |
| :--- | :--- | :--- |
| **루트 대문** | [`../README.md`](../README.md) | 5줄 요약 카드, 이중 진화 루프 개요, 저장소 구조, 빠른 시작 |
| **상세 가이드** | [`GUIDE.md`](GUIDE.md) | `Why · How · Verify · Limit` 설계 결정, `NONDET-01`~`05`, 줄 단위 `JSON` 오라클 규약, `CONV-01`~`06` |
| **보안 경계** | [`security-boundary.md`](security-boundary.md) | 소스 무변경 경계, `AE-09` 파이프 격리, `shell=False`, `*.bak` 차단, 사람 승인 해시 |
| **참고 정본** | [`references.md`](references.md) | 연계 워크스페이스 도구 4종, 보편 검증 도구 출처 및 실무 도입 근거 |
| **기계 실측 리포트** | [`docsync/VERIFICATION.md`](docsync/VERIFICATION.md) | `docsync` 단일 사실 원장 기반 결정론적 검증 리포트 |

## 2. JSON 스키마 계약 (`schemas/`)

| 스키마 | 용도 |
| :--- | :--- |
| [`domain-config.v1.schema.json`](../schemas/domain-config.v1.schema.json) | 대상 저장소 `.refactoring-domain/config.json` 계약 |
| [`domain-probe.v1.schema.json`](../schemas/domain-probe.v1.schema.json) | `probe` 명령 6키 `JSON` 봉투 계약 |
| [`domain-run.v1.schema.json`](../schemas/domain-run.v1.schema.json) | `run` 명령 6키 `JSON` 봉투 계약 |
| [`domain-triage.v1.schema.json`](../schemas/domain-triage.v1.schema.json) | `triage.jsonl` 반례 분류 레코드 계약 |
| [`domain-evolve.v1.schema.json`](../schemas/domain-evolve.v1.schema.json) | `evolve` 외부 루프 코퍼스 검증 봉투 계약 |

## 3. 업종 중립 보편 템플릿 (`templates/`) 및 기본 코퍼스 (`corpus/`)

| 경로 | 용도 |
| :--- | :--- |
| [`templates/invariants.md`](../templates/invariants.md) | `req-lint` 추적 연계 도메인 불변식 · 상태 전이 명세 템플릿 |
| [`templates/spec.tla`](../templates/spec.tla) | `TLA+` 상태 머신 · 안전성 불변식 최소 골격 |
| [`templates/spec.cfg`](../templates/spec.cfg) | `TLA+ TLC` 모델 검사용 짝 설정 파일(`TypeOK` · `TerminalNoRegress`) |
| [`templates/spec.qnt`](../templates/spec.qnt) | `Quint` 상태 머신 · 오프라인 시뮬레이션 불변식 최소 골격 |
| [`templates/model.als`](../templates/model.als) | `Alloy 6` 엔티티 · 관계 · 경계 불변식 최소 골격 |
| [`templates/Oracle.lean`](../templates/Oracle.lean) | `Lean 4` 불변식 정리 증명 + 줄 단위 `JSON` 오라클 최소 골격 |
| [`templates/equiv_z3.py`](../templates/equiv_z3.py) | `Z3` `old_rule(x) != new_rule(x)` `UNSAT` 동치성 검사 최소 골격(`z3-solver` 및 시스템 `z3` 바이너리 자동 폴백) |
| [`templates/diff_adapter.py`](../templates/diff_adapter.py) | 언어 무관 줄 단위 `JSON` 표준 입출력 차분 어댑터 최소 골격 |
| [`corpus/`](../corpus/) | `evolve` 3종 도구 교차 회귀 픽스처 7종(`refactoring-domain` 5종 + `Z3`·`Quint` 실도구 증명 포함 · `req-lint` 1종 · `refactoring-mechanical` 1종) |
