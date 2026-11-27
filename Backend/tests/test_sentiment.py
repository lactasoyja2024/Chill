"""3-class sentiment model: labelling, the positivity score, the neutral weight and an end-to-end fit.
Runs on small synthetic reviews, so it needs no database."""
import numpy as np
import pandas as pd

from ml.sentiment import (
    CLASSES, SentimentModel, make_labels, make_labels_3class, pick_labels, positivity, train_and_evaluate,
)


def _df(rows):
    return pd.DataFrame(rows, columns=["source", "rating_5", "clean", "tokens"])


def test_three_star_reviews_become_neutral():
    df = _df([
        ("google", 1.0, "แย่", "แย่"), ("google", 2.0, "ไม่ดี", "ไม่ ดี"), ("google", 3.0, "พอใช้", "พอใช้"),
        ("google", 4.0, "ดี", "ดี"), ("google", 5.0, "ดีมาก", "ดี มาก"),
        ("booking", 3.0, "x", "x"), ("google", None, "y", "y"), ("google", 5.0, "", ""),
    ])
    lab = make_labels_3class(df)
    assert lab["y"].tolist() == [0, 0, 1, 2, 2]  # Booking, no rating and empty text are left out
    assert len(make_labels(df)) == 4  # the old 2-class labelling still skips 3 stars


def test_positivity_counts_neutral_as_half():
    proba = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [0.2, 0.4, 0.4]])
    assert positivity(proba).tolist() == [0.0, 0.5, 1.0, 0.6000000000000001]
    assert positivity(np.array([[0.3, 0.7]])).tolist() == [0.7]  # 2-class: P(positive)


def test_neutral_weight_moves_close_calls_to_neutral():
    proba = np.array([[0.45, 0.40, 0.15]])
    assert CLASSES[pick_labels(proba, 1.0)[0]] == "negative"
    assert CLASSES[pick_labels(proba, 1.2)[0]] == "neutral"


def _synthetic(n_per_class=120, seed=0):
    rng = np.random.default_rng(seed)
    words = {0: ["แย่", "สกปรก", "ไม่", "แนะนำ", "ผิดหวัง"], 1: ["พอใช้", "ธรรมดา", "เฉยๆ", "ก็ได้", "กลางๆ"],
             2: ["ดีมาก", "สวย", "ชอบ", "ประทับใจ", "สะอาด"]}
    stars = {0: 1.0, 1: 3.0, 2: 5.0}
    rows = []
    for y, vocab in words.items():
        for _ in range(n_per_class):
            text = " ".join(rng.choice(vocab, 4)) + " " + rng.choice(["ที่นี่", "ร้าน", "วิว"])
            rows.append(("google", stars[y], text, text))
    return make_labels_3class(_df(rows))


def test_end_to_end_three_class_training():
    model, metrics = train_and_evaluate(_synthetic())
    assert metrics["classes"] == CLASSES
    assert metrics["class_counts"] == {"negative": 120, "neutral": 120, "positive": 120}
    assert len(metrics["confusion_matrix_test"]["matrix"]) == 3
    assert metrics["test"]["f1_macro"] > 0.9 and "f1_neutral" in metrics["test"]
    assert metrics["test_polarity_only"]["f1_macro"] > 0.9
    assert 0.5 <= model.neutral_weight <= 2.5

    texts = pd.Series(["ดีมาก สวย ชอบ", "เฉยๆ ธรรมดา พอใช้", "แย่ สกปรก ผิดหวัง"])
    proba = model.proba(texts, texts)
    assert proba.shape == (3, 3)
    assert [CLASSES[i] for i in model.labels_from(proba)] == ["positive", "neutral", "negative"]
    assert np.allclose(model.predict_proba(texts, texts), proba[:, 2])  # P(positive), as before


def test_two_class_models_still_work():
    lab = _synthetic()
    lab = lab[lab["y"] != 1].assign(y=lambda d: (d["y"] == 2).astype(int))
    model = SentimentModel().fit(lab["clean"], lab["tokens"], lab["y"].values)
    p = model.predict_proba(lab["clean"].head(3), lab["tokens"].head(3))
    assert p.shape == (3,)
