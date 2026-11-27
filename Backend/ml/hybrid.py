"""Combining TF-IDF and WangchanBERTa: a weighted average of their class probabilities.

The weight (how much WangchanBERTa counts) and the neutral weight are tuned on the validation split by
scripts/compare_sentiment_models.py, which writes ml/artifacts/hybrid_sentiment.json. A weight of 0 means
"TF-IDF alone is best". Each model keeps doing what it does well: TF-IDF is very sure on clear positive
reviews; WangchanBERTa finds more negative and neutral ones.
"""
from __future__ import annotations

import numpy as np
from sklearn.metrics import f1_score

from .sentiment import NEUTRAL_WEIGHTS, pick_labels

HYBRID_FILE = "hybrid_sentiment.json"
BERT_WEIGHTS = np.round(np.arange(0.0, 1.0001, 0.1), 2)


def blend(p_tfidf: np.ndarray, p_bert: np.ndarray, bert_weight: float) -> np.ndarray:
    return (1.0 - bert_weight) * p_tfidf + bert_weight * p_bert


def tune_blend(y: np.ndarray, p_tfidf: np.ndarray, p_bert: np.ndarray) -> tuple[float, float]:
    """(bert weight, neutral weight) with the best macro F1 on the given (validation) data.
    Ties go to the smaller BERT weight, so TF-IDF is kept unless WangchanBERTa really helps."""
    best = max(
        (f1_score(y, pick_labels(blend(p_tfidf, p_bert, w), nw), average="macro"), -float(w), float(nw))
        for w in BERT_WEIGHTS for nw in NEUTRAL_WEIGHTS
    )
    return -best[1], best[2]
