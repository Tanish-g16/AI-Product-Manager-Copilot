from app.services.pipeline import _aspect_rows, _insights


def test_aspect_evidence_includes_every_mentioned_record():
    per_record = [
        (f"feedback-{index}", [{
            "aspect": "packaging",
            "label": "negative" if index % 2 == 0 else "positive",
            "score": -0.5 if index % 2 == 0 else 0.5,
        }])
        for index in range(8)
    ]

    aspect = _aspect_rows(per_record)[0]

    assert aspect["mentions"] == 8
    assert len(aspect["evidence_ids"]) == 8


def test_theme_finding_links_every_record_in_the_theme():
    ids = [f"delivery-{index}" for index in range(9)]
    themes = [{
        "label": "Delivery",
        "count": 9,
        "negative_share": 0.56,
        "record_ids": ids,
        "representative_ids": ids[:3],
    }]

    finding = _insights([], themes, [])[0]

    assert finding["evidence_ids"] == ids
