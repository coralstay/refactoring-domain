# ---
# title: refactoring-domain-tests-pkg
# description: refactoring-domain 테스트 패키지 초기화 모듈
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] unittest discover 및 ruff import 분류가 tests 패키지를 일관되게 인식하도록 패키지 경계를 명시한다.
# [동작] 빈 테스트 패키지 마커로 동작한다.
# [확인] python3 -B -m unittest discover -s tests 실행으로 확인한다.
# [한계] 테스트 실행 로직을 포함하지 않는다.

"""Test suite package for refactoring-domain."""
