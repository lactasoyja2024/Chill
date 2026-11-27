"""Review sentiment classifier: TF-IDF (Thai words + char n-grams) + Logistic Regression.

Labels (weak supervision from the reviewer's own star rating, Google reviews only), three classes:
    rating_5 <= 2 -> negative (0)      rating_5 == 3 -> neutral (1)      rating_5 >= 4 -> positive (2)
Booking.com reviews are not used for training: the dataset has only ~91 negative Booking reviews,
which made the model worse in experiments (see README > ML).

Each review gets P(negative), P(neutral), P(positive) and a single positivity score
    score = P(positive) + 0.5 * P(neutral)        (0 = clearly negative, 1 = clearly positive)
which is what places are ranked by. The label is the most likely class after a neutral weight that is
tuned on the validation split for macro-F1 (neutral is the hardest class: few reviews, mixed wording).

Evaluation: stratified split train 70 / validation 10 / test 20; all reported scores come from the
untouched test split. make_labels (the older 2-class labelling, 3 stars excluded) is kept for the
comparison scripts in scripts/.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import joblib
import numpy as np
import pandas as pd
import scipy.sparse as sp
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split

from .text import split_tokens

RANDOM_STATE = 42
CLASSES = ["negative", "neutral", "positive"]
NEUTRAL_WEIGHTS = np.round(np.arange(0.5, 2.51, 0.1), 2)  # validation grid for the neutral weight


@dataclass
class SentimentModel:
    word_vec: TfidfVectorizer = field(
        default_factory=lambda: TfidfVectorizer(
            analyzer=split_tokens, min_df=2, sublinear_tf=True
        )
    )
    word_bigram_vec: TfidfVectorizer = field(
        default_factory=lambda: TfidfVectorizer(
            tokenizer=split_tokens, token_pattern=None, lowercase=False, ngram_range=(2, 2), min_df=3, sublinear_tf=True
        )
    )
    char_vec: TfidfVectorizer = field(
        default_factory=lambda: TfidfVectorizer(
            analyzer="char_wb", ngram_range=(2, 4), min_df=3, sublinear_tf=True, max_features=300_000
        )
    )
    clf: LogisticRegression = field(
        default_factory=lambda: LogisticRegression(max_iter=3000, class_weight="balanced", C=4.0)
    )
    threshold: float = 0.5  # 2-class models only
    neutral_weight: float = 1.0  # 3-class models: multiplies P(neutral) before picking the label

    def _features(self, cleaned: pd.Series, tokens: pd.Series, fit: bool = False):
        if fit:
            parts = [
                self.word_vec.fit_transform(tokens),
                self.word_bigram_vec.fit_transform(tokens),
                self.char_vec.fit_transform(cleaned),
            ]
        else:
            parts = [
                self.word_vec.transform(tokens),
                self.word_bigram_vec.transform(tokens),
                self.char_vec.transform(cleaned),
            ]
        return sp.hstack(parts).tocsr()

    def fit(self, cleaned: pd.Series, tokens: pd.Series, y: np.ndarray) -> "SentimentModel":
        X = self._features(cleaned, tokens, fit=True)
        self.clf.fit(X, y)
        return self

    def proba(self, cleaned: pd.Series, tokens: pd.Series) -> np.ndarray:
        """All class probabilities, columns in class order (3-class: negative, neutral, positive)."""
        return self.clf.predict_proba(self._features(cleaned, tokens))

    def predict_proba(self, cleaned: pd.Series, tokens: pd.Series) -> np.ndarray:
        """Probability that each review is positive (the last class), for 2- and 3-class models alike."""
        return self.proba(cleaned, tokens)[:, -1]

    def labels_from(self, proba: np.ndarray) -> np.ndarray:
        """Class index per review: 3-class -> argmax with the tuned neutral weight; 2-class -> threshold."""
        if proba.shape[1] == 2:
            return (proba[:, 1] >= self.threshold).astype(int)
        return pick_labels(proba, self.neutral_weight)

    def predict(self, cleaned: pd.Series, tokens: pd.Series) -> np.ndarray:
        return self.labels_from(self.proba(cleaned, tokens))

    def save(self, path) -> None:
        joblib.dump(self, path)

    @staticmethod
    def load(path) -> "SentimentModel":
        return joblib.load(path)


def pick_labels(proba: np.ndarray, neutral_weight: float) -> np.ndarray:
    return np.argmax(proba * np.array([1.0, neutral_weight, 1.0]), axis=1)


def positivity(proba: np.ndarray) -> np.ndarray:
    """One 0..1 score per review from the class probabilities (neutral counts half)."""
    if proba.shape[1] == 2:
        return proba[:, 1]
    return proba[:, 2] + 0.5 * proba[:, 1]


def make_labels(df: pd.DataFrame) -> pd.DataFrame:
    """2-class labels (3 stars excluded). df needs columns: source, rating_5, clean, tokens."""
    g = df[(df["source"] == "google") & (df["clean"].str.len() > 0)]
    g = g[(g["rating_5"] >= 4) | (g["rating_5"] <= 2)].copy()
    g["y"] = (g["rating_5"] >= 4).astype(int)
    return g


def make_labels_3class(df: pd.DataFrame) -> pd.DataFrame:
    """3-class labels: 0 negative (<= 2 stars), 1 neutral (3 stars), 2 positive (>= 4 stars)."""
    g = df[(df["source"] == "google") & (df["clean"].str.len() > 0) & df["rating_5"].notna()].copy()
    g["y"] = np.select([g["rating_5"] <= 2, g["rating_5"] >= 4], [0, 2], default=1)
    return g


def _scores(y_true, y_pred) -> dict:
    """Per-class F1 plus macro averages; works for 2 classes (0, 1) and 3 classes (0, 1, 2)."""
    pos = max(int(np.max(y_true)), int(np.max(y_pred)), 1)
    one = lambda fn, label: round(float(fn(y_true, y_pred, labels=[label], average="macro", zero_division=0)), 4)  # noqa: E731
    out = {
        "f1_macro": round(float(f1_score(y_true, y_pred, average="macro")), 4),
        "f1_positive": one(f1_score, pos),
        "f1_negative": one(f1_score, 0),
        "precision_negative": one(precision_score, 0),
        "recall_negative": one(recall_score, 0),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
    }
    if pos == 2:
        out["f1_neutral"] = one(f1_score, 1)
        out["recall_neutral"] = one(recall_score, 1)
    return out


def _polarity_scores(y_true, proba) -> dict:
    """Comparable with the old 2-class model: only 1-2 and 4-5 star reviews, positive if score >= 0.5."""
    keep = y_true != 1
    y = (y_true[keep] == 2).astype(int)
    pred = (positivity(proba[keep]) >= 0.5).astype(int)
    return _scores(y, pred)


def train_and_evaluate(labelled: pd.DataFrame) -> tuple[SentimentModel, dict]:
    """labelled comes from make_labels_3class: y is 0 negative, 1 neutral, 2 positive.
    With a "split" column (train / val / test, e.g. from ml/training_data.load_split_csv) that split is used
    as given; otherwise a stratified random 70 / 10 / 20 split."""
    if "split" in labelled.columns:
        train, val, test = (labelled[labelled["split"] == s] for s in ("train", "val", "test"))
        train_val = pd.concat([train, val])
        split_method = "given (time-based from the training CSV)"
    else:
        train_val, test = train_test_split(
            labelled, test_size=0.20, random_state=RANDOM_STATE, stratify=labelled["y"]
        )
        train, val = train_test_split(
            train_val, test_size=0.125, random_state=RANDOM_STATE, stratify=train_val["y"]
        )  # 0.125 * 0.8 = 10%
        split_method = "stratified random 70/10/20"

    model = SentimentModel().fit(train["clean"], train["tokens"], train["y"].values)

    # Tune the neutral weight on validation only.
    val_p = model.proba(val["clean"], val["tokens"])
    val_f1 = [(f1_score(val["y"], pick_labels(val_p, w), average="macro"), float(w)) for w in NEUTRAL_WEIGHTS]
    best_f1, best_w = max(val_f1)
    model.neutral_weight = best_w

    test_y = test["y"].values
    test_p = model.proba(test["clean"], test["tokens"])
    test_pred = pick_labels(test_p, model.neutral_weight)

    baseline = DummyClassifier(strategy="stratified", random_state=RANDOM_STATE).fit(train[["y"]], train["y"])
    base_pred = baseline.predict(test[["y"]])
    counts = labelled["y"].value_counts()

    metrics = {
        "model": "TF-IDF (PyThaiNLP newmm word uni+bigram + char_wb 2-4) + LogisticRegression(C=4, class_weight=balanced), 3 classes",
        "labeling": "Google reviews: rating>=4 positive, rating==3 neutral, rating<=2 negative",
        "classes": CLASSES,
        "n_labelled": int(len(labelled)),
        "class_counts": {name: int(counts.get(i, 0)) for i, name in enumerate(CLASSES)},
        "split": {"train": int(len(train)), "validation": int(len(val)), "test": int(len(test))},
        "split_method": split_method,
        "neutral_weight": model.neutral_weight,
        "validation_f1_macro": round(float(best_f1), 4),
        "test": _scores(test_y, test_pred),
        "test_neutral_weight_1": _scores(test_y, pick_labels(test_p, 1.0)),
        "test_polarity_only": _polarity_scores(test_y, test_p),
        "baseline_stratified_random_test": _scores(test_y, base_pred),
        "confusion_matrix_test": {
            "labels": CLASSES,
            "matrix": confusion_matrix(test_y, test_pred, labels=[0, 1, 2]).tolist(),
        },
        "classification_report_test": classification_report(
            test_y, test_pred, labels=[0, 1, 2], target_names=CLASSES, output_dict=True, zero_division=0
        ),
        "feature_count": int(
            len(model.word_vec.vocabulary_) + len(model.word_bigram_vec.vocabulary_) + len(model.char_vec.vocabulary_)
        ),
    }
    # Refit on train+val with the chosen neutral weight for production use (test stays held out of reporting).
    final = SentimentModel(neutral_weight=model.neutral_weight).fit(
        train_val["clean"], train_val["tokens"], train_val["y"].values
    )
    return final, metrics


def top_terms(model: SentimentModel, k: int = 25) -> dict:
    """Most indicative word features for each class (for explainability in README / API)."""
    n_w = len(model.word_vec.vocabulary_)
    n_b = len(model.word_bigram_vec.vocabulary_)
    coef = model.clf.coef_
    coefs = coef[0] if coef.shape[0] == 1 else coef[-1] - coef[0]  # 3-class: positive vs negative
    names = np.concatenate([
        model.word_vec.get_feature_names_out(),
        model.word_bigram_vec.get_feature_names_out(),
    ])
    word_coefs = coefs[: n_w + n_b]
    order = np.argsort(word_coefs)
    return {
        "negative": [str(names[i]) for i in order[:k]],
        "positive": [str(names[i]) for i in order[::-1][:k]],
    }
