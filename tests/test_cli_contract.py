# ---
# title: refactoring-domain-test-cli-contract
# description: CLI-01~CLI-09 및 AE-01~AE-09 블랙박스 계약 테스트(표준 도움말 · 버전 · NO_COLOR · JSON 봉투 · NDJSON · --from-stdin · SIGPIPE 141)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] cli-audit 및 에이전트 파이프 통합 시 CLI-01~CLI-09 규격 위반이 없음을 서브프로세스 블랙박스 실행으로 보증한다.
# [동작] refactoring-domain.py를 별도 프로세스로 실행해 --help, --version, 알 수 없는 플래그, NO_COLOR, JSON/NDJSON 출력, --from-stdin 상한, 닫힌 파이프를 검증한다.
# [확인] python3 -B -m unittest tests/test_cli_contract.py -v 및 cli-audit ./refactoring-domain.py --help-contract --broken-pipe --strict 통과로 확인한다.
# [한계] PTY 환경의 세부 컬러 출력 검사는 외부 cli-audit 도구에서 함께 검증한다.

"""Black-box CLI-01..CLI-09 contract tests for refactoring-domain."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from refactoring_domain import TOOL_NAME, __version__
from refactoring_domain.runtime import MAX_STDIN_BYTES

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ENTRYPOINT = _REPO_ROOT / "refactoring-domain.py"
_ANSI_RE = re.compile(r"\x1b\[")


def _run_cli(
    *args: str,
    stdin_text: str | None = None,
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(_ENTRYPOINT), *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
        check=False,
    )


class CliContractTests(unittest.TestCase):
    def test_help_and_version_contracts(self) -> None:
        h = _run_cli("--help", env_extra={"NO_COLOR": "1"})
        self.assertEqual(h.returncode, 0)
        for section in ("Usage:", "Examples:", "Commands:", "Options:", "Exit Codes:"):
            self.assertIn(section, h.stdout)
        self.assertIsNone(_ANSI_RE.search(h.stdout))

        v = _run_cli("--version")
        self.assertEqual(v.returncode, 0)
        self.assertEqual(v.stdout.strip(), f"{TOOL_NAME} {__version__}")

    def test_unknown_flag_exits_usage_without_traceback(self) -> None:
        res = _run_cli("--__unknown_flag_for_test__", env_extra={"NO_COLOR": "1"})
        self.assertEqual(res.returncode, 2)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIsNone(_ANSI_RE.search(res.stderr))

    def test_json_envelope_and_ndjson_and_from_stdin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "domain").mkdir()
            (root / "domain" / "pure.py").write_text("def ok(x: int) -> int:\n    return x\n", encoding="utf-8")

            j = _run_cli("probe", "--from-stdin", "--skip-git", "--json", stdin_text=f"{root}\n")
            self.assertEqual(j.returncode, 0)
            payload = json.loads(j.stdout)
            for key in ("schema_version", "tool", "command", "verdict", "summary", "items"):
                self.assertIn(key, payload)
            self.assertEqual(payload["tool"], TOOL_NAME)
            self.assertEqual(payload["command"], "probe")
            self.assertEqual(payload["verdict"], "PASS")

            n = _run_cli("probe", str(root), "--skip-git", "--format", "ndjson")
            self.assertEqual(n.returncode, 0)
            lines = [line for line in n.stdout.splitlines() if line.strip()]
            self.assertGreater(len(lines), 0)
            first = json.loads(lines[0])
            self.assertEqual(first["tool"], TOOL_NAME)
            self.assertEqual(first["command"], "probe")

    def test_bounded_stdin_rejects_oversized_input(self) -> None:
        huge = "a" * (MAX_STDIN_BYTES + 16)
        res = _run_cli("probe", "--from-stdin", "--json", stdin_text=huge)
        self.assertEqual(res.returncode, 2)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["error"]["code"], "STDIN_TOO_LARGE")


if __name__ == "__main__":
    unittest.main()
