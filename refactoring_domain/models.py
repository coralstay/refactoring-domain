# ---
# title: refactoring-domain-models
# description: 반례 주도 이중 진화 루프의 불변 도메인 모델(오염 탐지 · 시간적 결합도 · 반례 · 시드 · 판정 리포트)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 스캐너·차분 오라클·분류기·수렴 게이트·외부 루프 검증기가 동일한 불변 데이터 계약을 주고받도록 순수 도메인 모델을 분리한다.
# [동작] frozen dataclass 기반 자료형과 결정론적 JSON 직렬화 메서드(to_dict)를 제공한다.
# [확인] tests/test_probe.py, tests/test_loop_e2e.py, tests/test_evolve.py의 스키마 및 직렬화 단언으로 검증한다.
# [한계] 파일시스템 입출력이나 하위 프로세스 호출은 수행하지 않으며 순수 메모리 데이터 표현만 다룬다.

"""Immutable domain models for refactoring-domain."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ImpurityFinding:
    """Single non-determinism impurity detected inside domain-core paths."""

    rule_id: str
    factor: str
    file: str
    line: int
    symbol: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "impurity",
            "rule_id": self.rule_id,
            "factor": self.factor,
            "file": self.file,
            "line": self.line,
            "symbol": self.symbol,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class CouplingPair:
    """Pair of files changing together across Git commit history."""

    file_a: str
    file_b: str
    cochanges: int
    commits_a: int
    commits_b: int
    coupling_ratio: float
    cross_directory: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "temporal_coupling",
            "file_a": self.file_a,
            "file_b": self.file_b,
            "cochanges": self.cochanges,
            "commits_a": self.commits_a,
            "commits_b": self.commits_b,
            "coupling_ratio": round(self.coupling_ratio, 4),
            "cross_directory": self.cross_directory,
        }


@dataclass(frozen=True)
class ToolAvailability:
    """Host availability record for a universal verification or workspace tool."""

    name: str
    category: str
    available: bool
    location: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "host_tool",
            "name": self.name,
            "category": self.category,
            "available": self.available,
            "location": self.location,
        }


@dataclass(frozen=True)
class ProbeReport:
    """Deterministic repository domain-purity, coupling, and host-tool report."""

    repo: str
    scope: str
    domain_paths: tuple[str, ...]
    files_scanned: int
    impurities: tuple[ImpurityFinding, ...]
    couplings: tuple[CouplingPair, ...]
    host_tools: tuple[ToolAvailability, ...]

    def summary(self) -> dict[str, Any]:
        available = [t.name for t in self.host_tools if t.available]
        return {
            "repo": self.repo,
            "scope": self.scope,
            "domain_paths": list(self.domain_paths),
            "files_scanned": self.files_scanned,
            "impurity_count": len(self.impurities),
            "temporal_coupling_pairs": len(self.couplings),
            "available_tools": available,
        }

    def items(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        rows.extend(f.to_dict() for f in self.impurities)
        rows.extend(c.to_dict() for c in self.couplings)
        rows.extend(t.to_dict() for t in self.host_tools)
        return rows


@dataclass(frozen=True)
class VerifierResult:
    """Execution result of a single configured external verifier or oracle check."""

    verifier_id: str
    kind: str
    status: str  # PASS | FAIL | SKIP
    exit_code: int | None
    duration_ms: int
    detail: str
    counterexample_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "verifier_result",
            "verifier_id": self.verifier_id,
            "verifier_kind": self.kind,
            "status": self.status,
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            "detail": self.detail,
            "counterexample_id": self.counterexample_id,
        }


@dataclass(frozen=True)
class CheckItem:
    """Single deterministic convergence invariant result (CONV-01..CONV-06)."""

    check_id: str
    status: str  # PASS | FAIL | WARN
    message: str
    fix: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "convergence_check",
            "check_id": self.check_id,
            "status": self.status,
            "message": self.message,
            "fix": self.fix,
        }


@dataclass(frozen=True)
class FixtureOutcome:
    """Execution outcome of a single outer-loop cross-tool regression fixture."""

    fixture_id: str
    target_tool: str
    category: str
    status: str  # PASS | FAIL | SKIP
    exit_code: int | None
    baseline_status: str | None
    transition: str  # stable_pass | stable_fail | regression | improvement | new_pass | new_fail
    detail: str
    duration_ms: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "kind": "fixture_outcome",
            "fixture_id": self.fixture_id,
            "target_tool": self.target_tool,
            "category": self.category,
            "status": self.status,
            "exit_code": self.exit_code,
            "baseline_status": self.baseline_status,
            "transition": self.transition,
            "duration_ms": self.duration_ms,
            "detail": self.detail,
        }
        if self.extra:
            data["extra"] = dict(self.extra)
        return data
