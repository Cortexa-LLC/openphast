#!/usr/bin/env python3
"""Reconcile a clang-tidy report against the suppressions in sonar-project.properties.

CLAUDE.md forbids inline suppressions (``// NOLINT``, ``// NOSONAR``, per-line
pragmas): a finding is either fixed in the code or suppressed at project level
with a written rationale.  That rule only has teeth if something checks the
project-level list, because both halves can rot silently:

* a **new finding** appears and nobody notices, because clang-tidy is not run
  in CI and SonarQube runs on a developer's machine;
* a **suppression stops matching anything** — most insidiously when the rule
  key names a check alias that clang-tidy does not emit under the currently
  enabled check prefixes, so the entry reads as deliberate while protecting
  nothing.

This script turns both into build failures.  It is pure stdlib so the CI job
needs no Python dependencies.

Usage::

    python3 tools/check_clang_tidy_suppressions.py build/clang-tidy-report.txt
    python3 tools/check_clang_tidy_suppressions.py report.txt --root "$PWD"

Exit codes: ``0`` clean, ``1`` findings or dead suppressions, ``2`` bad input.
"""
from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

# Only paths under these prefixes are the project's responsibility.  With the
# compilation database restricted to src/ translation units and
# HeaderFilterRegex scoped to '(^|/)src/', nothing else should reach the report,
# so anything that does is a misconfiguration and fails the audit -- see
# AuditResult.unscoped for why that must not be a mere warning.
DEFAULT_SOURCES: tuple[str, ...] = ("src/",)

# Sonar's prefix for rules raised by the clang-tidy importer.  Entries with any
# other prefix (``cxx:``, ``cpp:``) come from a different analyser and cannot
# be audited against a clang-tidy report.
CLANGTIDY_RULE_PREFIX = "clangtidy:"

_MULTICRITERIA = "sonar.issue.ignore.multicriteria"

# /path/to/file.cpp:84:19: warning: message text [check-one,check-two]
#
# The path is non-greedy and anchored by the ``:line:col:`` that follows, so a
# Windows drive letter does not swallow the line number.
_DIAGNOSTIC = re.compile(
    r"^(?P<path>.+?):(?P<line>\d+):(?P<column>\d+):\s+"
    r"(?P<level>warning|error):\s+"
    r"(?P<message>.*?)\s+"
    r"\[(?P<checks>[A-Za-z0-9_][A-Za-z0-9_.,\-]*)\]\s*$"
)


class SuppressionConfigError(Exception):
    """sonar-project.properties is internally inconsistent."""


@dataclass(frozen=True)
class Suppression:
    """One ``multicriteria`` entry that targets a clang-tidy check."""

    entry: str
    check: str
    resource: str

    def __str__(self) -> str:  # pragma: no cover - formatting only
        return f"{self.entry}: {self.check} in {self.resource}"


@dataclass(frozen=True)
class Finding:
    """One clang-tidy diagnostic.

    ``checks`` is a set because clang-tidy lists every alias that matched, and
    a suppression may legitimately be written against any one of them.
    """

    path: str
    line: int
    column: int
    checks: frozenset[str]
    message: str
    level: str

    def __str__(self) -> str:  # pragma: no cover - formatting only
        names = ",".join(sorted(self.checks))
        return f"{self.path}:{self.line}:{self.column}: {self.message} [{names}]"


@dataclass
class AuditResult:
    """What the reconciliation found."""

    uncovered: list[Finding] = field(default_factory=list)
    dead: list[Suppression] = field(default_factory=list)
    unscoped: list[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.uncovered and not self.dead and not self.unscoped

    @property
    def root_looks_wrong(self) -> bool:
        """Every finding fell outside the project sources.

        The likely cause is a ``--root`` that does not match the paths in the
        report, which would otherwise be the quietest possible failure: paths
        stay absolute, no prefix matches, and real findings get filed as
        somebody else's problem.
        """
        return bool(self.unscoped) and not self.uncovered


def repo_root() -> Path:
    """The repository root, derived from this file's location."""
    return Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def parse_suppressions(text: str) -> list[Suppression]:
    """Extract the clang-tidy suppressions from sonar-project.properties text.

    Only entries named in the ``sonar.issue.ignore.multicriteria`` list are
    returned: a leftover ``eN.ruleKey`` block that the list no longer mentions
    is inert as far as SonarQube is concerned, so treating it as a live
    suppression would hide a real finding.
    """
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!")) or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()

    listed = values.get(_MULTICRITERIA, "")
    entries = [e.strip() for e in listed.split(",") if e.strip()]

    suppressions: list[Suppression] = []
    for entry in entries:
        rule = values.get(f"{_MULTICRITERIA}.{entry}.ruleKey")
        resource = values.get(f"{_MULTICRITERIA}.{entry}.resourceKey")
        if rule is None:
            raise SuppressionConfigError(
                f"multicriteria entry {entry!r} is listed but has no ruleKey"
            )
        if resource is None:
            raise SuppressionConfigError(
                f"multicriteria entry {entry!r} is listed but has no resourceKey"
            )
        if not rule.startswith(CLANGTIDY_RULE_PREFIX):
            continue  # another analyser's rule — not auditable here
        suppressions.append(
            Suppression(
                entry=entry,
                check=rule[len(CLANGTIDY_RULE_PREFIX):],
                resource=resource,
            )
        )
    return suppressions


def parse_report(text: str, root: str | Path | None = None) -> list[Finding]:
    """Parse clang-tidy console output into de-duplicated findings.

    Paths under ``root`` are made relative to it so the result does not depend
    on the runner's workspace layout; anything else is left absolute.  A
    finding in a header is emitted once per translation unit that includes it,
    so identical diagnostics collapse to one.
    """
    base = Path(root).as_posix().rstrip("/") + "/" if root else None

    seen: set[tuple[str, int, int, frozenset[str]]] = set()
    findings: list[Finding] = []
    for line in text.splitlines():
        match = _DIAGNOSTIC.match(line.rstrip())
        if not match:
            continue
        path = Path(match.group("path")).as_posix()
        if base and path.startswith(base):
            path = path[len(base):]
        checks = frozenset(
            name for name in match.group("checks").split(",") if name
        )
        key = (path, int(match.group("line")), int(match.group("column")), checks)
        if key in seen:
            continue
        seen.add(key)
        findings.append(
            Finding(
                path=path,
                line=int(match.group("line")),
                column=int(match.group("column")),
                checks=checks,
                message=match.group("message"),
                level=match.group("level"),
            )
        )
    return findings


# ---------------------------------------------------------------------------
# Resource-key globbing
# ---------------------------------------------------------------------------

def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate a Sonar resourceKey glob to a regex.

    ``**`` crosses directory separators, ``*`` and ``?`` do not — the same
    semantics SonarQube applies to ``resourceKey``.
    """
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def resource_matches(pattern: str, path: str) -> bool:
    """True when a Sonar resourceKey glob selects ``path``."""
    return _glob_to_regex(pattern.replace("\\", "/")).match(path.replace("\\", "/")) is not None


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------

def _covers(suppression: Suppression, finding: Finding) -> bool:
    return (
        suppression.check in finding.checks
        and resource_matches(suppression.resource, finding.path)
    )


def audit(
    findings: Iterable[Finding],
    suppressions: Sequence[Suppression],
    sources: Sequence[str] = DEFAULT_SOURCES,
) -> AuditResult:
    """Cross-check findings against suppressions, both directions.

    A finding outside ``sources`` is recorded in ``unscoped``, which fails the
    audit: either the header filter regressed and the report now carries a
    dependency's findings, or the paths were never made relative to the
    workspace root, in which case the project's own findings are hiding there.
    """
    result = AuditResult()
    used: set[str] = set()

    for finding in findings:
        if not any(finding.path.startswith(prefix) for prefix in sources):
            result.unscoped.append(finding)
            continue
        covering = [s for s in suppressions if _covers(s, finding)]
        if covering:
            used.update(s.entry for s in covering)
        else:
            result.uncovered.append(finding)

    result.dead = [s for s in suppressions if s.entry not in used]
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _report(result: AuditResult, report_path: Path) -> None:
    if result.unscoped:
        print(f"{len(result.unscoped)} finding(s) fell outside the project sources:")
        print()
        for finding in result.unscoped[:10]:
            print(f"  {finding}")
        if len(result.unscoped) > 10:
            print(f"  ... and {len(result.unscoped) - 10} more")
        print()
        if result.root_looks_wrong:
            print("No finding path is under the workspace root, so none could be")
            print("matched against a suppression. Check --root: it must be the")
            print("directory the report's absolute paths start with.")
        else:
            print("clang-tidy's HeaderFilterRegex should keep dependency and system")
            print("headers out of the report. Re-scope it, or widen --sources if")
            print("the project really does own these paths.")
        print()

    if result.uncovered:
        print(f"{len(result.uncovered)} clang-tidy finding(s) are not accounted for:")
        print()
        for finding in result.uncovered:
            print(f"  {finding}")
        print()
        print(
            "Fix the code, or — if the finding is unavoidable — add a\n"
            "sonar.issue.ignore.multicriteria entry with a written rationale.\n"
            "Inline suppressions are forbidden (see CLAUDE.md)."
        )
        print()

    if result.dead:
        print(f"{len(result.dead)} suppression(s) matched no finding:")
        print()
        for suppression in result.dead:
            print(f"  {suppression}")
        print()
        print(
            "Each one is now inert. Either the code was fixed — in which case\n"
            "delete the entry — or the rule key names a check clang-tidy never\n"
            "emits (a wrong check-alias prefix does exactly this)."
        )
        print()

    if result.ok:
        print(
            "clang-tidy and sonar-project.properties agree: every finding is "
            "accounted for and every suppression is live."
        )
    else:
        print(f"Full report: {report_path}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reconcile a clang-tidy report with the project-level "
                    "suppressions in sonar-project.properties.",
    )
    parser.add_argument("report", type=Path, help="clang-tidy console output")
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="workspace root to make report paths relative to (default: repo root)",
    )
    parser.add_argument(
        "--properties",
        type=Path,
        default=None,
        help="path to sonar-project.properties (default: alongside the repo root)",
    )
    parser.add_argument(
        "--sources",
        default=",".join(DEFAULT_SOURCES),
        help="comma-separated path prefixes the project owns "
             f"(default: {','.join(DEFAULT_SOURCES)})",
    )
    args = parser.parse_args(argv)

    # Deliberately NOT resolve()d: --root is the workspace the report's paths
    # were written against, which need not exist on the machine running this
    # check.  Resolving it on another platform rewrites it (a POSIX workspace
    # picks up a drive letter on Windows) and then nothing matches.
    root = args.root or repo_root()
    properties = args.properties or (repo_root() / "sonar-project.properties")

    if not args.report.is_file():
        print(f"error: no clang-tidy report at {args.report}", file=sys.stderr)
        return 2
    if not properties.is_file():
        print(f"error: no properties file at {properties}", file=sys.stderr)
        return 2

    try:
        suppressions = parse_suppressions(properties.read_text(encoding="utf-8"))
    except SuppressionConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    findings = parse_report(args.report.read_text(encoding="utf-8"), root=root)
    sources = tuple(s for s in args.sources.split(",") if s)
    result = audit(findings, suppressions, sources=sources)

    print(
        f"clang-tidy findings: {len(findings)}  |  "
        f"clang-tidy suppressions in sonar-project.properties: {len(suppressions)}"
    )
    print()
    _report(result, args.report)
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
