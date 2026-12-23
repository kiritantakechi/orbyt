"""The findings of an audit (scripts/lib/audit.sh)."""

from orbyt_tests.model.shell import library


def test_an_audit_names_every_finding_that_does_not_hold() -> None:
    audit = """
        audit_expect "one holds" "one fails" true
        audit_expect "two holds" "two fails" false
        audit_note "three cannot be told"
        audit_fail "four fails"
        audit_end "all hold" "the audit found"
    """
    result = library("audit", audit)
    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "ok    one holds",
        "FAIL  two fails",
        "note  three cannot be told",
        "FAIL  four fails",
    ]
    assert result.stderr.splitlines() == [
        "error: the audit found:",
        "  two fails",
        "  four fails",
    ]


def test_an_audit_whose_findings_hold_passes() -> None:
    audit = 'audit_expect "one holds" "one fails" true; audit_end "all hold" "found"'
    result = library("audit", audit)
    assert (result.returncode, result.stderr) == (0, "==> all hold\n")
