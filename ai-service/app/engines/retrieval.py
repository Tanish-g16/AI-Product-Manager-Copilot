from __future__ import annotations

from sklearn.feature_extraction.text import TfidfVectorizer


def retrieve(question: str, texts: list[str], top_k: int = 5, min_score: float = 0.05) -> list[tuple[int, float]]:
    """Return (index, cosine similarity) for the best matching texts."""
    try:
        vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        X = vec.fit_transform(texts + [question])
    except ValueError:
        return []
    sims = (X[:-1] @ X[-1].T).toarray().ravel()
    order = sims.argsort()[::-1][:top_k]
    return [(int(i), float(sims[i])) for i in order if sims[i] >= min_score]
