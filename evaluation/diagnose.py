"""Name the first stage that failed for each case in a workflow report."""

import argparse
import json
from collections import Counter
from pathlib import Path

STAGES = (
    "passed",
    "route",
    "answered without evidence",
    "retrieval",
    "abstained with evidence",
    "wrong quote",
    "extra quotes",
)


def stage(case: dict) -> str:
    """Follow the pipeline order so a case is charged to its earliest failure."""
    if case["passed"]:
        return "passed"
    if not case["route_correct"]:
        return "route"
    if case["expected_status"] == "abstained":
        return "answered without evidence"
    if case["ranking"]["recall_at_k"] < 1:
        return "retrieval"
    if case["response"]["status"] == "abstained":
        return "abstained with evidence"
    if case["matched_citations"] < case["expected_citations"]:
        return "wrong quote"
    return "extra quotes"


def diagnose(report: dict) -> dict[str, Counter]:
    groups: dict[str, Counter] = {}
    for case in report["cases"]:
        groups.setdefault(case.get("group", "all"), Counter())[stage(case)] += 1
    return groups


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    report = json.loads(parser.parse_args().report.read_text(encoding="utf-8"))
    groups = diagnose(report)
    used = [name for name in STAGES if any(counts[name] for counts in groups.values())]
    print("| Group | Cases | " + " | ".join(name.capitalize() for name in used) + " |")
    print("| --- | ---: |" + " ---: |" * len(used))
    for group, counts in sorted(groups.items()):
        cells = " | ".join(str(counts[name]) for name in used)
        print(f"| {group} | {sum(counts.values())} | {cells} |")
    totals = sum(groups.values(), Counter())
    print(
        f"| Total | {sum(totals.values())} | "
        + " | ".join(str(totals[name]) for name in used)
        + " |"
    )
    for case in report["cases"]:
        if not case["passed"]:
            print(f"{case['id']}: {stage(case)}")


if __name__ == "__main__":
    main()
