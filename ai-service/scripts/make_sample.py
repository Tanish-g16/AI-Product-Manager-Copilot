"""Generates sample_data/sample_request.json (synthetic reviews, no real customer data)."""
import json, random
from datetime import datetime, timedelta, timezone

random.seed(7)
topics = {
    "battery": ("Battery lasts two days, impressive.", "Battery drains very quickly and I charge it twice a day."),
    "display": ("The display is bright and sharp.", "The screen is dim and blurry outdoors."),
    "delivery": ("Delivery was prompt and the packaging was good.", "Delivery was late and the box was damaged."),
    "strap": ("The strap is comfortable and sturdy.", "The strap cracked after two months, it feels flimsy."),
    "price": ("Worth the price, great value.", "Too expensive for what it offers."),
}
sources = ["Amazon", "Flipkart", "Snapdeal", "Uploaded CSV"]
start = datetime(2026, 8, 3, 10, tzinfo=timezone.utc)
records = []
for i in range(80):
    week = i * 12 // 80
    day = start + timedelta(days=week * 7 + random.randint(0, 6))
    topic = random.choice(list(topics))
    neg_bias = 0.75 if (topic == "battery" and week >= 6) else 0.3
    neg = random.random() < neg_bias
    opener = random.choice(["Used it for", "Had it for", "Owned it for", "Tried it for"])
    days_used = random.randint(3, 120)
    text = f"{opener} {days_used} days. {topics[topic][1 if neg else 0]}"
    rating = random.choice([1, 2]) if neg else random.choice([4, 5])
    records.append({"id": f"r-{1000 + i}", "text": text, "source": random.choice(sources),
                    "timestamp": day.isoformat(), "rating": rating, "product_id": "watch-10"})
records.append(dict(records[0], id="r-dup-1"))  # deliberate duplicate
json.dump({"records": records, "granularity": "week", "max_themes": 4, "min_bucket_size": 5},
          open("sample_data/sample_request.json", "w"), indent=2)
print("wrote", len(records), "records")
