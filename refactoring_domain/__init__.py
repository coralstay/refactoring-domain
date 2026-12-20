# ---
# title: refactoring-domain-package
# description: refactoring-domain 패키지 메타데이터(도구 이름 · 유의적 버전) 단일 정본
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 명령줄 인터페이스 봉투, 도움말, 버전 출력이 동일한 도구 식별자와 버전 문자열을 공유하도록 단일 상수 정본을 둔다.
# [동작] TOOL_NAME과 __version__ 상수를 노출한다.
# [확인] refactoring-domain --version 출력과 JSON 봉투의 tool 필드가 일치하는지 tests/test_cli_contract.py로 검증한다.
# [한계] 패키지 메타데이터 상수 정의만 담당하며 실행 로직을 포함하지 않는다.

"""Package metadata for refactoring-domain."""

from __future__ import annotations

TOOL_NAME = "refactoring-domain"
__version__ = "0.1.0"
