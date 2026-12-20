---
title: refactoring-domain-security-boundary
description: refactoring-domain의 소스 무변경 경계, AE-09 파이프 격리, shell=False 프로세스 실행, *.bak 격리 및 사람 불변식 승인 경계 명세
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-12-20'
updated_date: '2026-12-20'
---

# 보안 및 실행 경계 (`refactoring-domain`)

<!-- [왜] 여러 저장소와 외부 정형 검증기·차분 오라클·회귀 픽스처를 실행하는 도구에서 소스 무단 변조, 명령 인젝션, 격리 백업(*.bak) 열람, 에이전트의 명세 무단 개작을 구조적으로 차단한다. -->
<!-- [동작] 소스 무변경 및 .refactoring-domain/ 쓰기 격리, AE-09 네트워크 비의존, shlex.split + shell=False 실행, *.bak/심볼릭 링크 배제, 사람 승인 해시 강제 규칙을 명시한다. -->
<!-- [확인] tests/test_probe.py, tests/test_loop_e2e.py, tests/test_cli_contract.py에서 *.bak 배제, invariants.md 변조 차단, 2 MiB stdin 상한, ECMA-48 출력 살균, SIGPIPE 141 종료를 검증한다. -->
<!-- [한계] config.json과 fixture.json에 사용자가 명시한 외부 검증기 명령의 내부 행위는 호출자 책임이며 본 도구는 shell=False와 타임아웃 상한만 강제한다. -->

## 1. 파일시스템 및 원장 격리 경계

- **대상 소스 무변경**: `refactoring-domain`는 대상 저장소의 소스 코드와 `Git` 이력을 수정하지 않는다. 쓰기 작업은 `init` · `run` · `triage` 실행 시 `<repo>/.refactoring-domain/`(또는 `triage --as tool_gap --out-dir`로 명시한 픽스처 출력 디렉터리)로 제한되며, `--dry-run` 지정 시 파일시스템 기록 `0`건으로 동작한다.
- **경로 이탈 차단**: `config.json`의 `invariants_file`이 대상 저장소 바깥 경로를 가리키면 `INVARIANTS_OUTSIDE_REPO`로 즉시 거부한다.
- **격리 파일(`*.bak`) 및 심볼릭 링크 배제**: `probe`, 작업 트리 지문 계산, `evolve` 코퍼스 탐색, `import-incident`는 `*.bak` 파일·디렉터리와 심볼릭 링크, `.git/`, `.refactoring-domain/`, `.refactoring-mechanical/`, `references/`, `oss-src/`, `ref/`, `node_modules/` 등을 무조건 제외한다.

## 2. 네트워크 비의존 (`AE-09`) 및 명령 인젝션 차단 (`CWE-78`)

- 도구 본체에는 `socket`, `http.client`, `urllib`, 원격 `HTTP` 서버, 모델 인증 키를 포함하지 않는다.
- 외부 검증기(`config.json` `verifiers`), 차분 오라클 어댑터(`differential_oracle`), `Git` 조회, `evolve` 픽스처 명령은 모두 `shlex.split` 또는 명시적 인자 배열과 `subprocess.run(..., shell=False, timeout=...)`으로만 실행한다.
- `evolve`의 플레이스홀더(`{refactoring-domain}`, `{req-lint}`, `{refactoring-mechanical}`, `{python}`, `{fixture_dir}`)는 셸 확장 없이 신뢰된 실행 경로 배열로 직접 치환한다.

## 3. 사람 불변식 승인 경계 및 도구 자기수정 금지

- **명세 변조 차단**: `invariants.md`가 변경되면 기존 `approval.json`의 `SHA-256` 해시와 불일치하므로 `check`가 `CONV-02` 위반으로 차단한다. 에이전트가 코드 결함을 가리기 위해 불변식을 임의로 약화시켜도 사람 재승인 없이는 통과할 수 없다.
- **도구 자동 자기수정 금지**: `evolve`는 누적된 `tool_gap` 픽스처의 통과 · 회귀 여부만 결정론적으로 판정하며, 대상 도구(`req-lint` · `refactoring-mechanical` · `refactoring-domain`)의 소스코드를 자동 변경하지 않는다.
- **입출력 위생**: `--from-stdin` 입력은 `2 MiB` 상한을 적용하고, 오류 출력은 `ECMA-48` 제어 시퀀스를 제거하며(`CLI-03`), 닫힌 파이프(`SIGPIPE`)는 종료 코드 `141`로 종료한다(`CLI-09`).
