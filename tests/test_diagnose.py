import json
from pathlib import Path

import pytest

from evaluation.diagnose import diagnose, stage

ROOT = Path(__file__).resolve().parents[1]


def case(**changes):
    base = {
        "group": "direct",
        "passed": False,
        "route_correct": True,
        "expected_status": "answered",
        "expected_citations": 1,
        "matched_citations": 1,
        "ranking": {"recall_at_k": 1.0},
        "response": {"status": "answered"},
    }
    return base | changes


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"passed": True}, "passed"),
        # An earlier failure wins even when later stages also went wrong.
        ({"route_correct": False, "ranking": {"recall_at_k": 0.0}}, "route"),
        (
            {"expected_status": "abstained", "expected_citations": 0, "ranking": None},
            "answered without evidence",
        ),
        ({"ranking": {"recall_at_k": 0.5}}, "retrieval"),
        (
            {"response": {"status": "abstained"}, "matched_citations": 0},
            "abstained with evidence",
        ),
        ({"matched_citations": 0}, "wrong quote"),
        ({}, "extra quotes"),
    ],
)
def test_stage_names_the_earliest_failure(changes, expected):
    assert stage(case(**changes)) == expected


def test_diagnose_counts_stages_per_group():
    cases = [
        case(passed=True),
        case(),
        case(group="table", ranking={"recall_at_k": 0.0}),
    ]
    groups = diagnose({"cases": cases})
    assert groups["direct"] == {"passed": 1, "extra quotes": 1}
    assert groups["table"] == {"retrieval": 1}


def test_saved_stress_report_matches_its_summary():
    report = json.loads(
        (ROOT / "frontend/public/evaluation/answers-v7-extended.json").read_text()
    )
    totals = sum(diagnose(report).values(), start=type(diagnose(report)["direct"])())
    assert totals["passed"] == report["summary"]["passed"]
    assert sum(totals.values()) == report["summary"]["questions"]
