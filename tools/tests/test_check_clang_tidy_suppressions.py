"""Tests for the clang-tidy / Sonar suppression reconciler.

The reconciler exists because the two tools disagree by design: clang-tidy
reports every finding, while ``sonar-project.properties`` suppresses a
documented few.  CI needs a gate that fails on *either* a finding nobody has
accounted for or a suppression that no longer matches anything — the second
case is what hides a typo'd or aliased rule key.
"""
from __future__ import annotations

import textwrap

import pytest

import check_clang_tidy_suppressions as cc


# ---------------------------------------------------------------------------
# parse_suppressions
# ---------------------------------------------------------------------------

SONAR = textwrap.dedent("""\
    sonar.sources=src
    sonar.issue.ignore.multicriteria=e1,e2,e5

    # reinterpret_cast in the raw-socket layer.
    sonar.issue.ignore.multicriteria.e1.ruleKey=clangtidy:cppcoreguidelines-pro-type-reinterpret-cast
    sonar.issue.ignore.multicriteria.e1.resourceKey=**/ipx_port.cpp
    sonar.issue.ignore.multicriteria.e2.ruleKey=clangtidy:cppcoreguidelines-pro-type-vararg
    sonar.issue.ignore.multicriteria.e2.resourceKey=**/tcp_server.cpp
    # A sonar-cxx rule, not a clang-tidy one.
    sonar.issue.ignore.multicriteria.e5.ruleKey=cxx:ClassName
    sonar.issue.ignore.multicriteria.e5.resourceKey=**/device_registry.h
""")


def test_parse_suppressions_keeps_only_clangtidy_rules():
    """A cxx: rule cannot be produced by clang-tidy, so it is not auditable."""
    sup = cc.parse_suppressions(SONAR)
    assert [s.entry for s in sup] == ["e1", "e2"]


def test_parse_suppressions_splits_rule_prefix_from_check_name():
    sup = cc.parse_suppressions(SONAR)
    assert sup[0].check == "cppcoreguidelines-pro-type-reinterpret-cast"
    assert sup[0].resource == "**/ipx_port.cpp"


def test_parse_suppressions_ignores_entries_absent_from_multicriteria_list():
    """An orphaned e9 block is dead config, not a suppression."""
    text = SONAR + (
        "sonar.issue.ignore.multicriteria.e9.ruleKey=clangtidy:readability-magic-numbers\n"
        "sonar.issue.ignore.multicriteria.e9.resourceKey=**/main.cpp\n"
    )
    assert [s.entry for s in cc.parse_suppressions(text)] == ["e1", "e2"]


def test_parse_suppressions_rejects_entry_missing_a_resource_key():
    text = (
        "sonar.issue.ignore.multicriteria=e1\n"
        "sonar.issue.ignore.multicriteria.e1.ruleKey=clangtidy:bugprone-branch-clone\n"
    )
    with pytest.raises(cc.SuppressionConfigError) as exc:
        cc.parse_suppressions(text)
    assert "e1" in str(exc.value)


# ---------------------------------------------------------------------------
# parse_report
# ---------------------------------------------------------------------------

def test_parse_report_extracts_path_line_and_check():
    report = (
        "/home/runner/work/openphast/openphast/src/panja/tcp_server.cpp:84:19: "
        "warning: do not call c-style vararg functions "
        "[cppcoreguidelines-pro-type-vararg]\n"
    )
    findings = cc.parse_report(report, root="/home/runner/work/openphast/openphast")
    assert len(findings) == 1
    assert findings[0].path == "src/panja/tcp_server.cpp"
    assert findings[0].line == 84
    assert findings[0].checks == {"cppcoreguidelines-pro-type-vararg"}


def test_parse_report_handles_an_aliased_finding_listing_several_checks():
    """clang-tidy prints every alias that matched; any one of them may be the
    name a suppression was written against."""
    report = (
        "/w/src/panja/device_registry.h:31:7: warning: member variable is non-private "
        "[cppcoreguidelines-non-private-member-variables-in-classes,"
        "misc-non-private-member-variables-in-classes]\n"
    )
    findings = cc.parse_report(report, root="/w")
    assert findings[0].checks == {
        "cppcoreguidelines-non-private-member-variables-in-classes",
        "misc-non-private-member-variables-in-classes",
    }


def test_parse_report_keeps_errors_as_well_as_warnings():
    report = "/w/src/main.cpp:1:1: error: broken [clang-diagnostic-error]\n"
    assert len(cc.parse_report(report, root="/w")) == 1


def test_parse_report_ignores_notes_snippets_and_summaries():
    report = textwrap.dedent("""\
        3 warnings generated.
        /w/src/main.cpp:12:5: note: expanded from macro FOO
            int x = reinterpret_cast<int>(p);
                    ^
        Suppressed 2 warnings (2 in non-user code).
    """)
    assert cc.parse_report(report, root="/w") == []


def test_parse_report_deduplicates_a_header_finding_seen_from_several_tus():
    """A finding in a header is re-reported once per translation unit that
    includes it; counting it twice would be noise, not signal."""
    line = (
        "/w/src/panja/device_registry.h:31:7: warning: member variable is non-private "
        "[cppcoreguidelines-non-private-member-variables-in-classes]\n"
    )
    assert len(cc.parse_report(line * 3, root="/w")) == 1


def test_parse_report_leaves_paths_outside_the_root_absolute():
    report = "/usr/include/x86_64-linux-gnu/sys/socket.h:9:1: warning: x [bugprone-y]\n"
    findings = cc.parse_report(report, root="/w")
    assert findings[0].path == "/usr/include/x86_64-linux-gnu/sys/socket.h"


# ---------------------------------------------------------------------------
# audit
# ---------------------------------------------------------------------------

def _sup(check: str, resource: str, entry: str = "e1") -> cc.Suppression:
    return cc.Suppression(entry=entry, check=check, resource=resource)


def _finding(path: str, check: str, line: int = 1) -> cc.Finding:
    return cc.Finding(path=path, line=line, column=1, checks=frozenset({check}),
                      message="m", level="warning")


def test_audit_clean_when_every_finding_is_covered_and_every_entry_used():
    result = cc.audit(
        findings=[_finding("src/panja/tcp_server.cpp", "cppcoreguidelines-pro-type-vararg")],
        suppressions=[_sup("cppcoreguidelines-pro-type-vararg", "**/tcp_server.cpp")],
    )
    assert result.uncovered == []
    assert result.dead == []
    assert result.ok


def test_audit_reports_a_finding_no_entry_covers():
    f = _finding("src/panja/protocol.cpp", "bugprone-branch-clone")
    result = cc.audit(findings=[f], suppressions=[])
    assert result.uncovered == [f]
    assert not result.ok


def test_audit_reports_an_entry_that_matched_nothing():
    """The dead-suppression case: the rule key names a check clang-tidy never
    emits, so the suppression silently protects nothing."""
    s = _sup("misc-non-private-member-variables-in-classes", "**/device_registry.h")
    result = cc.audit(findings=[], suppressions=[s])
    assert result.dead == [s]
    assert not result.ok


def test_audit_matches_on_any_alias_in_an_aliased_finding():
    f = cc.Finding(
        path="src/panja/device_registry.h", line=31, column=7,
        checks=frozenset({"cppcoreguidelines-non-private-member-variables-in-classes",
                          "misc-non-private-member-variables-in-classes"}),
        message="m", level="warning",
    )
    result = cc.audit(
        findings=[f],
        suppressions=[_sup("misc-non-private-member-variables-in-classes",
                           "**/device_registry.h")],
    )
    assert result.ok


def test_audit_entry_does_not_cover_a_different_file():
    """Suppressions are file-scoped on purpose — the same check elsewhere is
    a real finding."""
    f = _finding("src/panja/protocol.cpp", "cppcoreguidelines-pro-type-vararg")
    result = cc.audit(
        findings=[f],
        suppressions=[_sup("cppcoreguidelines-pro-type-vararg", "**/tcp_server.cpp")],
    )
    assert result.uncovered == [f]
    assert result.dead != []


def test_audit_counts_one_entry_as_used_by_many_findings():
    findings = [
        _finding("src/panja/tcp_server.cpp", "cppcoreguidelines-pro-type-vararg", line=n)
        for n in (10, 20, 30)
    ]
    result = cc.audit(
        findings=findings,
        suppressions=[_sup("cppcoreguidelines-pro-type-vararg", "**/tcp_server.cpp")],
    )
    assert result.ok


def test_audit_fails_on_a_finding_outside_the_analysed_sources():
    """Out-of-scope findings must fail closed.

    Treating them as informational is a fail-open hole: a path that was never
    made relative to the workspace root matches no source prefix, so the
    project's own findings get filed as somebody else's and the audit passes.
    """
    f = _finding("/usr/include/bits/socket.h", "bugprone-macro-parentheses")
    result = cc.audit(findings=[f], suppressions=[], sources=("src/",))
    assert result.unscoped == [f]
    assert not result.ok


def test_audit_flags_a_wrong_root_when_no_finding_is_in_scope():
    """The specific diagnostic for the fail-open case above."""
    result = cc.audit(
        findings=[_finding("/elsewhere/src/panja/protocol.cpp", "bugprone-branch-clone")],
        suppressions=[],
        sources=("src/",),
    )
    assert result.root_looks_wrong


def test_audit_does_not_blame_the_root_when_some_findings_are_in_scope():
    """A genuine header-filter leak alongside real in-scope findings."""
    result = cc.audit(
        findings=[
            _finding("src/panja/protocol.cpp", "bugprone-branch-clone"),
            _finding("/usr/include/bits/socket.h", "bugprone-macro-parentheses"),
        ],
        suppressions=[],
        sources=("src/",),
    )
    assert result.unscoped and not result.root_looks_wrong


# ---------------------------------------------------------------------------
# resource-key globbing
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pattern,path,expected", [
    ("**/tcp_server.cpp", "src/panja/tcp_server.cpp", True),
    ("**/tcp_server.cpp", "tcp_server.cpp", True),
    ("**/tcp_server.cpp", "src/panja/tcp_server.h", False),
    ("**/tcp_server.cpp", "src/panja/my_tcp_server.cpp", False),
    ("src/panja/*.cpp", "src/panja/protocol.cpp", True),
    ("src/panja/*.cpp", "src/panja/sub/protocol.cpp", False),
    ("**/panja/**", "src/panja/sub/protocol.cpp", True),
])
def test_resource_key_matching(pattern, path, expected):
    assert cc.resource_matches(pattern, path) is expected


# ---------------------------------------------------------------------------
# end-to-end over the real repository config
# ---------------------------------------------------------------------------

def test_real_sonar_properties_parse_and_are_well_formed():
    """Guards the config itself: every listed entry must have both keys."""
    text = (cc.repo_root() / "sonar-project.properties").read_text(encoding="utf-8")
    sup = cc.parse_suppressions(text)
    assert sup, "no clang-tidy suppressions found — has the file moved?"
    for s in sup:
        assert s.check and not s.check.startswith("clangtidy:")
        assert s.resource
