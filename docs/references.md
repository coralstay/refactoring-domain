---
title: refactoring-domain-references
description: refactoring-domain 설계 근거 문헌 · 실무 도입 사례 · 연계 워크스페이스 정본 색인
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-20'
updated_date: '2026-12-20'
---

# 참고 정본 및 설계 근거 (`refactoring-domain`)

<!-- [왜] 반례 주도 이중 진화 루프와 보편 도구 채택·제외 판단의 외부 문헌 및 워크스페이스 정본 출처를 단일 문서에 고정한다. -->
<!-- [동작] 연계 워크스페이스 도구 4종, 보편 정형·실행 검증 도구 정본, 실무 도입 사례와 시행착오 근거를 표로 정리한다. -->
<!-- [확인] docsync check . --strict 및 source-header lint --strict . 통과로 확인한다. -->
<!-- [한계] 본 문서는 서지·출처 색인만 제공하며 유료 원문이나 외부 도구 바이너리를 저장소에 포함하지 않는다. -->

## 1. 연계 워크스페이스 도구 정본

| 도구 | 역할 분담 | 연계 지점 |
| :--- | :--- | :--- |
| `req-lint` (`dev-tools/requirements-engineering`) | 요구사항 모호어 제거, 도메인 가정 정형화, 양방향 추적성 검사 | `invariants.md` 요구사항 식별자 및 `config.json` `verifiers` |
| `refactoring-mechanical` (`dev-tools/refactoring-mechanical`) | 행위 100% 보존 구조 정리, `PostgreSQL` 락 안전 3-릴리스 이관 | 1차 구조 정리 선행 및 `seeds.jsonl` 회귀 안전망 강화 |
| `engineering-baselines` (`arch-fitness.py`, `mut-audit.py`, `cli-audit`, `cli-matrix`) | `CLI-01`~`CLI-09` 계약 감사, 계층 적합성(`FF-01`~`08`), 추상 구문 트리 변이 테스트 | `refactoring-domain` 자체 검증 및 `evolve` 출력 규격 |
| `troubleshooting` (`~/githubs/troubleshooting`) | 실무 장애 근본 원인 분석 및 재현 스크립트 기록 | `triage import-incident`를 통한 사고 시드 · 반례 편입 |

## 2. 보편 정형 · 실행 검증 도구 및 실무 근거

| 영역 | 도구 · 사례 | 설계 반영 사항 |
| :--- | :--- | :--- |
| **상태 전이 · 동시성** | Leslie Lamport `TLA+` / `Quint`, MongoDB `TLA+` 실행 트레이스 검증 회고(2024~2025) | 거대 멀티스레드 레거시 사후 계측 대신 순수 도메인 코어 분리 후 적용 (`templates/spec.tla` · `templates/spec.cfg` · `templates/spec.qnt`) |
| **관계형 구조 모델** | Daniel Jackson `Alloy 6` | 엔티티 · 다중성 · 권한 경계 반례 탐색 (`templates/model.als`) |
| **정리 증명 · 실행 오라클** | `Lean 4`, AWS `Cedar` 검증 주도 개발(2024, *"Lean Into Verified Software Development"*) | `Dafny` 전 코드 부착 증명의 증명 취약성을 피하고 작은 `Lean 4` 오라클 + 대량 차분 테스트 채택 (`templates/Oracle.lean`) |
| **분기 규칙 동치성** | `Z3` (`Satisfiability Modulo Theories`) | `old_rule(x) != new_rule(x)` `UNSAT` 자동 동치 판정 (`templates/equiv_z3.py`) |
| **100% 시드 재현 · 속성 · 변이** | `Hypothesis`, `jqwik`, `fast-check`, `proptest`, `FoundationDB` · `TigerBeetle` 시드 재현 원리 | 비결정성 5요소 정적 감사(`NONDET-01`~`05`), 영구 `seeds.jsonl` 선행 재실행, 줄 단위 `JSON` 차분 오라클 |
| **인공지능 시대 검증 경계** | `DORA` 보고서(2025~2026), Martin Fowler 명세 주도 개발(2025~2026), Martin Kleppmann(2025), Hillel Wayne(2025~2026) | 에이전트의 잘못된 모델 통과 방지를 위해 `invariants.md` 사람 승인 `SHA-256` 해시 잠금(`CONV-02`) 강제 |
