from itertools import pairwise

import pytest

from app.evidence_units import split_units


def units(text):
    return [text[start:end] for start, end in split_units(text)]


def test_prose_divides_into_sentences():
    text = "Retry after 20 seconds. Entries are kept for 400 days! Is it safe? Yes."

    assert units(text) == [
        "Retry after 20 seconds.",
        "Entries are kept for 400 days!",
        "Is it safe?",
        "Yes.",
    ]


def test_a_wrapped_sentence_stays_one_unit_with_its_line_break():
    text = "Older history entries are removed by the nightly task, which\nstarts at 01:30 UTC. It takes\nabout 5 minutes."

    assert units(text) == [
        "Older history entries are removed by the nightly task, which\nstarts at 01:30 UTC.",
        "It takes\nabout 5 minutes.",
    ]


def test_numbers_versions_and_lowercase_starts_do_not_end_a_sentence():
    text = (
        "Bridge 3.4 can be installed over 3.1 or later. calderctl checks every 12 days."
    )

    assert units(text) == [text]


def test_list_items_table_rows_and_headings_are_separate_units():
    text = (
        "## Roles\n"
        "- Viewer: can read dashboards.\n"
        "- Operator: can start rollouts. Can pause them.\n"
        "1. Stop the node.\n"
        "2) Wait for zero connections.\n"
        "\n"
        "| Ring | Soak time |\n"
        "| --- | :---: |\n"
        "| Canary | 6 hours |"
    )

    assert units(text) == [
        "## Roles",
        "- Viewer: can read dashboards.",
        "- Operator: can start rollouts. Can pause them.",
        "1. Stop the node.",
        "2) Wait for zero connections.",
        "| Ring | Soak time |",
        "| Canary | 6 hours |",
    ]


def test_a_code_block_gives_its_lines_without_the_fences():
    text = "Run the command.\n\n```sh\nvbridge status --verbose\n  - not a list\n```\nThen wait."

    assert units(text) == [
        "Run the command.",
        "vbridge status --verbose",
        "- not a list",
        "Then wait.",
    ]


@pytest.mark.parametrize("text", ["", "\n\n", "```\n```", "| --- | --- |"])
def test_text_without_content_has_no_units(text):
    assert split_units(text) == []


def test_units_are_trimmed_ordered_slices_of_the_passage():
    text = "  First point.  Second point.\n\n  - item one  \n\tTail line.\n"

    spans = split_units(text)

    assert [text[start:end] for start, end in spans] == [
        "First point.",
        "Second point.",
        "- item one",
        "Tail line.",
    ]
    assert all(earlier[1] <= later[0] for earlier, later in pairwise(spans))
