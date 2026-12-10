import pytest

from app.engines.retrieval import retrieve
from app.engines.sentiment import LEXICON_ENGINE


SENTIMENT_CASES = [
    ("I love how simple this app is.", "positive"),
    ("Excellent service and very helpful support.", "positive"),
    ("The app is not bad.", "positive"),
    ("The app crashes every time I export.", "negative"),
    ("Terrible experience; support never replied.", "negative"),
    ("The battery is not good.", "negative"),
    ("The package arrived on Tuesday.", "neutral"),
    ("Good but slightly slow.", "neutral"),
]


@pytest.mark.parametrize(("text", "expected"), SENTIMENT_CASES)
def test_sentiment_evaluation_case(text, expected):
    assert LEXICON_ENGINE.analyze(text).label == expected


@pytest.mark.parametrize(
    ("query", "records", "expected_id"),
    [
        (
            "battery drains quickly",
            [
                {"id": "battery-1", "text": "Battery dies quickly and cannot last a day."},
                {"id": "export-1", "text": "Reports take too long to export."},
                {"id": "support-1", "text": "Customer support answered my question."},
            ],
            "battery-1",
        ),
        (
            "share invoice reports",
            [
                {"id": "billing-1", "text": "I need to share invoice reports with my accounting team."},
                {"id": "battery-1", "text": "Battery performance is excellent."},
                {"id": "search-1", "text": "Search results are hard to find."},
            ],
            "billing-1",
        ),
    ],
)
def test_workspace_retrieval_evaluation_ranks_relevant_evidence_first(query, records, expected_id):
    matches = retrieve(query, [record["text"] for record in records], top_k=len(records))

    assert matches
    assert records[matches[0][0]]["id"] == expected_id
    assert matches[0][1] > 0
