
"""Tests for ProjectMind impact-report models."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from projectmind.memory.change_event import ChangeKind
from projectmind.memory.impact import (
    ImpactSeverity,
    ImpactReport,
    ImpactedMemory,
    MatchKind,
    MatchReason,
)


def make_reason(
    kind: MatchKind = MatchKind.FILE,
    evidence_id: str | None = "E001",
    matched_value: str = "src/main.py",
) -> MatchReason:
    return MatchReason(
        kind=kind,
        evidence_id=evidence_id,
        matched_value=matched_value,
    )


def make_impacted_memory(
    memory_id: str = "M001",
    severity: ImpactSeverity = ImpactSeverity.MEDIUM,
    importance: float = 0.5,
    reasons: list[MatchReason] | None = None,
) -> ImpactedMemory:
    return ImpactedMemory(
        memory_id=memory_id,
        severity=severity,
        importance=importance,
        reasons=reasons if reasons is not None else [make_reason()],
    )


def make_report(
    impacted: list[ImpactedMemory] | None = None,
) -> ImpactReport:
    return ImpactReport(
        commit="abc123",
        file="src/main.py",
        change=ChangeKind.MODIFIED,
        impacted=impacted if impacted is not None else [],
    )


def test_valid_match_reason():
    reason = make_reason()

    assert reason.kind == MatchKind.FILE
    assert reason.evidence_id == "E001"
    assert reason.matched_value == "src/main.py"


def test_match_reason_allows_null_evidence_id():
    reason = make_reason(evidence_id=None)

    assert reason.evidence_id is None


def test_match_reason_rejects_empty_matched_value():
    with pytest.raises(ValidationError):
        MatchReason(
            kind=MatchKind.FILE,
            matched_value="",
        )


def test_match_reason_rejects_unknown_kind():
    with pytest.raises(ValidationError):
        MatchReason(
            kind="UNKNOWN",
            matched_value="src/main.py",
        )


def test_impacted_memory_defaults():
    memory = ImpactedMemory(
        memory_id="M001",
        severity=ImpactSeverity.HIGH,
    )

    assert memory.reasons == []
    assert memory.is_indirect is False
    assert memory.requires_verification is True
    assert memory.importance == 0.5


def test_impacted_memory_rejects_invalid_importance():
    with pytest.raises(ValidationError):
        make_impacted_memory(importance=1.5)


def test_impacted_memory_rejects_empty_memory_id():
    with pytest.raises(ValidationError):
        make_impacted_memory(memory_id="")


def test_severity_ordering():
    assert ImpactSeverity.CRITICAL.rank < ImpactSeverity.HIGH.rank
    assert ImpactSeverity.HIGH.rank < ImpactSeverity.MEDIUM.rank
    assert ImpactSeverity.MEDIUM.rank < ImpactSeverity.LOW.rank
    assert ImpactSeverity.LOW.rank < ImpactSeverity.INFO.rank


def test_report_contains_event_reference():
    report = make_report()

    assert report.commit == "abc123"
    assert report.file == "src/main.py"
    assert report.change == ChangeKind.MODIFIED


def test_report_sorts_by_severity():
    report = make_report(
        [
            make_impacted_memory("M_LOW", ImpactSeverity.LOW),
            make_impacted_memory("M_CRITICAL", ImpactSeverity.CRITICAL),
            make_impacted_memory("M_HIGH", ImpactSeverity.HIGH),
        ]
    )

    assert [item.memory_id for item in report.impacted] == [
        "M_CRITICAL",
        "M_HIGH",
        "M_LOW",
    ]


def test_report_sorts_equal_severity_by_importance():
    report = make_report(
        [
            make_impacted_memory(
                "M_LOW_IMPORTANCE", ImpactSeverity.HIGH, 0.2
            ),
            make_impacted_memory(
                "M_HIGH_IMPORTANCE", ImpactSeverity.HIGH, 0.9
            ),
        ]
    )

    assert [item.memory_id for item in report.impacted] == [
        "M_HIGH_IMPORTANCE",
        "M_LOW_IMPORTANCE",
    ]


def test_report_uses_memory_id_as_final_sort_tiebreaker():
    report = make_report(
        [
            make_impacted_memory("M002", ImpactSeverity.HIGH, 0.8),
            make_impacted_memory("M001", ImpactSeverity.HIGH, 0.8),
        ]
    )

    assert [item.memory_id for item in report.impacted] == [
        "M001",
        "M002",
    ]


def test_report_counts_each_severity():
    report = make_report(
        [
            make_impacted_memory("M1", ImpactSeverity.HIGH),
            make_impacted_memory("M2", ImpactSeverity.HIGH),
            make_impacted_memory("M3", ImpactSeverity.LOW),
        ]
    )

    assert report.counts == {
        "CRITICAL": 0,
        "HIGH": 2,
        "MEDIUM": 0,
        "LOW": 1,
        "INFO": 0,
    }


def test_empty_report_has_zero_counts():
    report = make_report()

    assert report.impacted == []
    assert all(count == 0 for count in report.counts.values())


def test_generated_at_defaults_to_utc():
    report = make_report()

    assert report.generated_at.tzinfo is not None
    assert report.generated_at.utcoffset().total_seconds() == 0


def test_report_rejects_naive_generated_at():
    with pytest.raises(ValidationError):
        ImpactReport(
            commit="abc123",
            file="src/main.py",
            change=ChangeKind.MODIFIED,
            generated_at=datetime(2026, 1, 1, 12, 0, 0),
        )


def test_report_rejects_extra_fields():
    with pytest.raises(ValidationError):
        ImpactReport(
            commit="abc123",
            file="src/main.py",
            change=ChangeKind.MODIFIED,
            unexpected_field="not allowed",
        )


def test_report_json_export():
    report = make_report(
        [
            make_impacted_memory(
                "M001",
                ImpactSeverity.CRITICAL,
                reasons=[
                    make_reason(
                        MatchKind.SYMBOL,
                        "E001",
                        "PaymentService.process",
                    )
                ],
            )
        ]
    )

    exported = report.model_dump(mode="json")

    assert exported["commit"] == "abc123"
    assert exported["change"] == "MODIFIED"
    assert exported["impacted"][0]["memory_id"] == "M001"
    assert exported["impacted"][0]["reasons"][0]["kind"] == "SYMBOL"
    assert exported["counts"]["CRITICAL"] == 1


def test_report_json_string_export():
    report = make_report()

    exported = report.model_dump_json()

    assert '"commit":"abc123"' in exported
    assert '"counts"' in exported
