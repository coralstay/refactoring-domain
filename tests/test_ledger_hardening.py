# ---
# title: refactoring-domain-test-ledger-hardening
# description: ledger.py 변이 테스트 강화 스위트(격리 경로·JSON/JSONL 오류·기본 설정·불변식 경로 탈출·심링크/Git 지문 경계)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] .refactoring-domain/ 영구 원장의 파싱 오류·경로 탈출·심링크 우회·Git HEAD 지문 변동 경계를 단위 수준에서 고정해 변이 생존을 차단한다.
# [동작] ledger.py의 모든 공개 함수와 내부 수집·지문 경계에 정상·오류·심링크·격리 백업(*.bak)·Git 커밋 전이 입력을 주입해 반환값과 CliRuntimeError 코드를 단언한다.
# [확인] python3 -B -m unittest tests/test_ledger_hardening.py -v 및 mut-audit.py refactoring_domain/ledger.py 통과로 검증한다.
# [한계] 읽기 불가 파일의 OS 권한 오류(OSError) 분기는 루트 권한 실행 환경에서는 재현되지 않을 수 있어 일반 파일·심링크·Git 경계 중심으로 검증한다.

"""Mutation-hardening unit tests for refactoring_domain.ledger."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from refactoring_domain.ledger import (
    INVARIANTS_FILE,
    _collect_repo_files,
    _read_git_head,
    compute_repo_fingerprint,
    file_sha256,
    is_quarantined_path,
    ledger_dir_for,
    load_config,
    read_json_file,
    read_jsonl_file,
    resolve_invariants_path,
    resolve_repo_root,
    write_json_file,
    write_jsonl_file,
)
from refactoring_domain.runtime import EXIT_FAIL, EXIT_USAGE, CliRuntimeError


class LedgerHardeningTests(unittest.TestCase):
    def test_is_quarantined_path_detects_bak_and_excluded_dirs(self) -> None:
        self.assertTrue(is_quarantined_path(Path("domain/legacy.py.bak")))
        self.assertTrue(is_quarantined_path(Path("backup.bak/core.py")))
        self.assertTrue(is_quarantined_path(Path("node_modules/pkg/index.js")))
        self.assertTrue(is_quarantined_path(Path(".git/HEAD")))
        self.assertFalse(is_quarantined_path(Path("src/domain/core.py")))

    def test_resolve_repo_root_and_custom_ledger_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "does-not-exist"
            with self.assertRaises(CliRuntimeError) as ctx_missing:
                resolve_repo_root(str(missing))
            self.assertEqual(ctx_missing.exception.code, "REPO_NOT_FOUND")
            self.assertEqual(ctx_missing.exception.exit_code, EXIT_USAGE)

            regular_file = root / "file.txt"
            regular_file.write_text("x", encoding="utf-8")
            with self.assertRaises(CliRuntimeError) as ctx_file:
                resolve_repo_root(str(regular_file))
            self.assertEqual(ctx_file.exception.code, "REPO_NOT_FOUND")

            bak_dir = root / "old.bak"
            bak_dir.mkdir()
            with self.assertRaises(CliRuntimeError) as ctx_bak:
                resolve_repo_root(str(bak_dir))
            self.assertEqual(ctx_bak.exception.code, "QUARANTINED_TARGET")
            self.assertEqual(ctx_bak.exception.exit_code, EXIT_USAGE)

            custom = root / "custom-ledger"
            self.assertEqual(ledger_dir_for(root, str(custom)), custom.resolve())

    def test_read_write_json_and_error_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "missing.json"
            self.assertIsNone(read_json_file(missing, required=False))
            with self.assertRaises(CliRuntimeError) as ctx_miss:
                read_json_file(missing, required=True)
            self.assertEqual(ctx_miss.exception.code, "LEDGER_FILE_MISSING")
            self.assertEqual(ctx_miss.exception.exit_code, EXIT_FAIL)

            bad_json = root / "bad.json"
            bad_json.write_text("{not valid", encoding="utf-8")
            with self.assertRaises(CliRuntimeError) as ctx_bad:
                read_json_file(bad_json)
            self.assertEqual(ctx_bad.exception.code, "LEDGER_JSON_INVALID")

            list_json = root / "list.json"
            list_json.write_text("[1, 2, 3]", encoding="utf-8")
            with self.assertRaises(CliRuntimeError) as ctx_type:
                read_json_file(list_json)
            self.assertEqual(ctx_type.exception.code, "LEDGER_JSON_TYPE_ERROR")

            out_json = root / "out.json"
            write_json_file(out_json, {"alpha": 1})
            raw_text = out_json.read_text(encoding="utf-8")
            self.assertEqual(raw_text, '{\n  "alpha": 1\n}\n')
            self.assertEqual(read_json_file(out_json), {"alpha": 1})

    def test_read_write_jsonl_line_numbers_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "empty.jsonl"
            self.assertEqual(read_jsonl_file(missing), [])

            valid = root / "valid.jsonl"
            valid.write_text('{"id": 1}\n\n   \n{"id": 2}\n', encoding="utf-8")
            self.assertEqual(read_jsonl_file(valid), [{"id": 1}, {"id": 2}])

            bad_line = root / "bad.jsonl"
            bad_line.write_text('{"ok": 1}\n{broken\n', encoding="utf-8")
            with self.assertRaises(CliRuntimeError) as ctx_bad:
                read_jsonl_file(bad_line)
            self.assertEqual(ctx_bad.exception.code, "LEDGER_JSONL_INVALID")
            self.assertIn(":2", ctx_bad.exception.message)
            self.assertIn(":2", str(ctx_bad.exception.target))

            bad_type = root / "bad_type.jsonl"
            bad_type.write_text('{"ok": 1}\n[1, 2]\n', encoding="utf-8")
            with self.assertRaises(CliRuntimeError) as ctx_type:
                read_jsonl_file(bad_type)
            self.assertEqual(ctx_type.exception.code, "LEDGER_JSONL_TYPE_ERROR")
            self.assertIn(":2", ctx_type.exception.message)

            out_empty = root / "written_empty.jsonl"
            write_jsonl_file(out_empty, [])
            self.assertEqual(out_empty.read_text(encoding="utf-8"), "")

    def test_load_config_defaults_and_resolve_invariants_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = ledger_dir_for(root)
            defaults = load_config(root, ldir, required=False)
            self.assertEqual(defaults["schema_version"], 1)
            self.assertEqual(defaults["max_impurities"], 0)
            self.assertTrue(defaults["require_human_approval"])
            self.assertEqual(defaults["invariants_file"], f".refactoring-domain/{INVARIANTS_FILE}")

            custom_inv = resolve_invariants_path(root, ldir, {"invariants_file": "docs/inv.md"})
            self.assertEqual(custom_inv, (root / "docs" / "inv.md").resolve())

            fallback_blank = resolve_invariants_path(root, ldir, {"invariants_file": "   "})
            self.assertEqual(fallback_blank, (ldir / INVARIANTS_FILE).resolve())

            fallback_non_str = resolve_invariants_path(root, ldir, {"invariants_file": 123})
            self.assertEqual(fallback_non_str, (ldir / INVARIANTS_FILE).resolve())

            with self.assertRaises(CliRuntimeError) as ctx_escape:
                resolve_invariants_path(root, ldir, {"invariants_file": "../outside.md"})
            self.assertEqual(ctx_escape.exception.code, "INVARIANTS_OUTSIDE_REPO")

    def test_file_sha256_and_fingerprint_exclusion_and_git_head(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_file = root / "core.py"
            real_file.write_text("x = 1\n", encoding="utf-8")
            self.assertIsNotNone(file_sha256(real_file))
            self.assertIsNone(file_sha256(root / "missing.py"))
            self.assertIsNone(file_sha256(root))

            # Fingerprint must ignore *.bak files/dirs, excluded dirs, and symlinked files/dirs
            self.assertEqual(_read_git_head(root), "NO_GIT")
            fp_base = compute_repo_fingerprint(root)
            link_file = root / "core_link.py"
            link_file.symlink_to(real_file)
            self.assertIsNone(file_sha256(link_file))
            self.assertEqual(_collect_repo_files(root), [Path("core.py")])
            self.assertEqual(compute_repo_fingerprint(root), fp_base)

            (root / "backup.py.bak").write_text("ignored\n", encoding="utf-8")
            (root / "backup_dir.bak").mkdir()
            (root / "backup_dir.bak" / "secret.py").write_text("ignored\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "dep.js").write_text("ignored\n", encoding="utf-8")
            ext_dir = Path(tempfile.mkdtemp())
            try:
                (ext_dir / "ext.py").write_text("outside\n", encoding="utf-8")
                (root / "linked_dir").symlink_to(ext_dir)
                self.assertEqual(compute_repo_fingerprint(root), fp_base)
            finally:
                (root / "linked_dir").unlink()
                (ext_dir / "ext.py").unlink()
                ext_dir.rmdir()

            # Real Git repo: initializing Git and advancing HEAD must change fingerprint
            subprocess.run(["git", "-C", str(root), "init", "-b", "main"], check=True, capture_output=True)
            fp_unborn = compute_repo_fingerprint(root)
            self.assertNotEqual(fp_unborn, fp_base)

            subprocess.run(
                ["git", "-C", str(root), "config", "user.email", "test@example.com"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(root), "config", "user.name", "Test"],
                check=True,
                capture_output=True,
            )
            subprocess.run(["git", "-C", str(root), "add", "core.py"], check=True, capture_output=True)
            subprocess.run(
                ["git", "-C", str(root), "commit", "--no-gpg-sign", "-m", "c1"],
                check=True,
                capture_output=True,
            )
            fp_commit1 = compute_repo_fingerprint(root)
            self.assertNotEqual(fp_commit1, fp_unborn)

            subprocess.run(
                ["git", "-C", str(root), "commit", "--no-gpg-sign", "--allow-empty", "-m", "c2"],
                check=True,
                capture_output=True,
            )
            fp_commit2 = compute_repo_fingerprint(root)
            self.assertNotEqual(fp_commit2, fp_commit1)


if __name__ == "__main__":
    unittest.main()
