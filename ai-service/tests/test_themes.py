from app.engines.themes import build_product_groups


def test_product_groups_normalize_paths_and_aggregate_theme_and_sentiment_counts():
    records = [
        ("r1", "/Case/Earbuds/", "negative"),
        ("r2", "case/earbuds", "negative"),
        ("r3", "/phone", "positive"),
    ]
    themes = [
        {"label": "Connectivity", "record_ids": ["r1"]},
        {"label": "Charging", "record_ids": ["r2"]},
        {"label": "Display", "record_ids": ["r3"]},
    ]

    groups = build_product_groups(records, themes)

    audio_group, phone_group = groups
    assert audio_group["product_group"] == "case/earbuds"
    assert audio_group["label"] == "Case / Earbuds"
    assert audio_group["count"] == 2
    assert audio_group["sentiment_counts"] == {"positive": 0, "neutral": 0, "negative": 2}
    assert audio_group["themes"] == [
        {"label": "Charging", "count": 1, "negative_share": 1.0},
        {"label": "Connectivity", "count": 1, "negative_share": 1.0},
    ]
    assert phone_group["label"] == "Phone"
    assert phone_group["count"] == 1
