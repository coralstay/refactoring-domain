# ---
# title: refactoring-domain-runtime
# description: CLI-01~CLI-09 및 AE-01~AE-09 준수 무의존성 런타임(NO_COLOR · ECMA-48 살균 · 6키 JSON 봉투 · NDJSON · SIGPIPE 141)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 모든 명령줄 인터페이스 출력이 NO_COLOR, ECMA-48 제어문자 살균, 표준 6키 JSON 봉투, 줄 단위 NDJSON 스트리밍, 2 MiB stdin 상한, SIGPIPE 종료 코드 141 계약을 일관되게 지키도록 단일 런타임 모듈로 분리한다.
# [동작] 입력: 명령줄 인자·표준 입력 스트림·도메인 페이로드·오류 객체 → 처리: 제어문자 살균, JSON/NDJSON 직렬화, 닫힌 파이프 및 시그널 처리 → 출력: 정제된 stdout/stderr 및 표준 종료 코드.
# [확인] tests/test_cli_contract.py 및 cli-audit ./refactoring-domain.py --help-contract --broken-pipe --strict 실행으로 CLI-01~CLI-09 전수 통과를 검증한다.
# [한계] POSIX 환경의 SIGPIPE/SIGINT 신호 규약을 기준으로 하며, 비-POSIX 환경에서는 BrokenPipeError 예외 처리로 폴백한다.

"""Zero-dependency CLI runtime helpers compliant with CLI-01..CLI-09 and AE-01..AE-09."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import sys
from collections.abc import Iterable, Mapping
from typing import Any, NoReturn

from refactoring_domain import TOOL_NAME

MAX_STDIN_BYTES = 2 * 1024 * 1024
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_SIGINT = 130
EXIT_SIGPIPE = 141

_ANSI_CSI_RE = re.compile(r"(?:\x1b\[|\x9b)[0-9:;<=>?]*[ -/]*[@-~]")
_ANSI_OSC_RE = re.compile(r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)?")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029]")


class CliRuntimeError(Exception):
    """Structured actionable CLI error (AE-04)."""

    def __init__(
        self,
        code: str,
        message: str,
        fix: str,
        *,
        target: str | None = None,
        exit_code: int = EXIT_USAGE,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.fix = fix
        self.target = target
        self.exit_code = exit_code


class BrokenPipeExit(BaseException):
    """Raised internally to exit silently with POSIX code 141 on EPIPE/SIGPIPE."""


def sanitize_text(value: str) -> str:
    """Strip ECMA-48 escape sequences and unsafe control characters."""
    cleaned = _ANSI_CSI_RE.sub("", value)
    cleaned = _ANSI_OSC_RE.sub("", cleaned)
    cleaned = cleaned.replace("\x1b", "")
    return _CONTROL_RE.sub("", cleaned)


def canonical_json(value: Any) -> str:
    """Serialize any JSON-compatible value deterministically for hashing and equality."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    """Compute hex SHA-256 digest of a UTF-8 string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    """Compute hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def color_enabled(stream: Any = None) -> bool:
    """Return False when NO_COLOR is set or stream is not an interactive TTY."""
    if os.environ.get("NO_COLOR", "") != "":
        return False
    target = stream if stream is not None else sys.stdout
    isatty = getattr(target, "isatty", None)
    return bool(callable(isatty) and isatty())


def install_signal_guards() -> None:
    """Ensure SIGPIPE exits cleanly without noisy BrokenPipeError tracebacks."""
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)


def safe_write_line(text: str, *, stream: Any = None, flush: bool = False) -> None:
    """Write a line and convert BrokenPipeError into clean POSIX 141 exit."""
    target = stream if stream is not None else sys.stdout
    try:
        target.write(f"{text}\n")
        if flush:
            target.flush()
    except BrokenPipeError as exc:
        raise BrokenPipeExit() from exc


def write_json_envelope(
    command: str,
    verdict: str,
    summary: Mapping[str, Any],
    items: list[dict[str, Any]],
    *,
    extra: Mapping[str, Any] | None = None,
) -> None:
    """Emit canonical 6-key RFC 8259 JSON envelope (cli-envelope.v1.schema.json)."""
    payload: dict[str, Any] = {
        "schema_version": 1,
        "tool": TOOL_NAME,
        "command": command,
        "verdict": verdict,
        "summary": dict(summary),
        "items": items,
    }
    if extra:
        for key, value in extra.items():
            if key not in payload:
                payload[key] = value
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=False, indent=2)
    safe_write_line(encoded, flush=True)


def stream_ndjson_records(
    command: str,
    verdict: str,
    items: Iterable[Mapping[str, Any]],
) -> None:
    """Stream newline-delimited JSON records one by one with immediate flush."""
    for item in items:
        record: dict[str, Any] = {
            "schema_version": 1,
            "tool": TOOL_NAME,
            "command": command,
            "verdict": verdict,
        }
        record.update(item)
        encoded = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        safe_write_line(encoded, flush=True)


def write_error(
    command: str,
    err: CliRuntimeError,
    *,
    output_format: str = "text",
) -> None:
    """Render an actionable AE-04 error on stderr (or JSON error envelope on stdout)."""
    safe_msg = sanitize_text(err.message)
    safe_fix = sanitize_text(err.fix)
    safe_target = sanitize_text(err.target) if err.target is not None else None
    if output_format == "json":
        payload = {
            "schema_version": 1,
            "tool": TOOL_NAME,
            "command": command,
            "verdict": "FAIL",
            "error": {
                "code": err.code,
                "message": safe_msg,
                "target": safe_target,
                "fix": safe_fix,
            },
        }
        safe_write_line(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
        return
    lines = [f"[FAIL] {err.code}: {safe_msg}"]
    if safe_target:
        lines.append(f"  Target : {safe_target}")
    lines.append(f"  Fix    : {safe_fix}")
    safe_write_line("\n".join(lines), stream=sys.stderr, flush=True)


def read_bounded_stdin(max_bytes: int = MAX_STDIN_BYTES) -> str:
    """Read UTF-8 text from stdin enforcing the 2 MiB upper bound."""
    raw = sys.stdin.buffer.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise CliRuntimeError(
            "STDIN_TOO_LARGE",
            f"표준 입력 크기가 상한({max_bytes} bytes)을 초과했습니다.",
            "입력 대상을 분할하거나 파일 경로 인자로 전달하십시오.",
            target="stdin",
            exit_code=EXIT_USAGE,
        )
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CliRuntimeError(
            "INVALID_UTF8_STDIN",
            "표준 입력이 유효한 UTF-8 텍스트가 아닙니다.",
            "UTF-8 인코딩 텍스트 또는 JSON을 전달하십시오.",
            target="stdin",
            exit_code=EXIT_USAGE,
        ) from exc


class SanitizingArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that sanitizes stderr usage diagnostics and avoids tracebacks."""

    def error(self, message: str) -> NoReturn:  # pragma: no cover - exercised via subprocess
        cleaned = sanitize_text(message)
        safe_write_line(
            f"[FAIL] USAGE_ERROR: {cleaned}\n"
            f"  Fix    : Run '{TOOL_NAME} --help' to inspect valid commands and options.",
            stream=sys.stderr,
            flush=True,
        )
        raise SystemExit(EXIT_USAGE)
