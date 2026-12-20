#!/usr/bin/env python3
# ---
# title: refactoring-domain-entrypoint
# description: 반례 주도 이중 진화 루프 도메인 리팩토링 검증기 최상위 실행 명령줄 인터페이스 진입점
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] ~/githubs/bin/refactoring-domain 심볼릭 링크와 로컬 직접 실행 모두에서 외부 패키지 없이 시스템 Python 3.9+ 표준 라이브러리만으로 도구를 기동한다.
# [동작] 심볼릭 링크 실경로를 해석해 저장소 루트를 sys.path에 추가하고 refactoring_domain.cli.main()의 종료 코드를 반환한다.
# [확인] chmod +x 부여 후 ./refactoring-domain.py --help, --version 및 cli-audit --help-contract --broken-pipe --strict 통과로 확인한다.
# [한계] 실행 권한(0755) 및 Python 3.9 이상 표준 라이브러리가 필요하다.

"""Executable CLI entrypoint for refactoring-domain."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from refactoring_domain.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
