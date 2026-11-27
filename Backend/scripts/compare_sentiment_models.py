"""Where does WangchanBERTa beat TF-IDF? Scores the validation + test split with both models and compares
ways of combining them. Every choice (blend weight, neutral weight, thresholds) is tuned on validation;
every number reported comes from the untouched test split.

Run from Backend/ after build_ml (TF-IDF model) and train_wangchanberta (BERT model):
    python -m scripts.compare_sentiment_models            # ~25 min on CPU the first time
Probabilities are cached in data/sentiment_compare_proba.npz, so re-runs take seconds.
Writes ml/artifacts/hybrid_sentiment.json, which ml/pipeline.py reads to combine the two models.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import confusion_matrix, f1_score  # noqa: E402

from ml import bert_sentiment  # noqa: E402
from ml.hybrid import HYBRID_FILE, blend, tune_blend  # noqa: E402
from ml.sentiment import CLASSES, NEUTRAL_WEIGHTS, SentimentModel, _polarity_scores, _scores, pick_labels  # noqa: E402
from ml.text import tokenize  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
ARTIFACTS = BACKEND / "ml" / "artifacts"
CSV = BACKEND.parent / "data" / "sentiment_split.csv"
CACHE = BACKEND.parent / "data" / "sentiment_compare_proba.npz"
LENGTH_BUCKETS = [(0, 40, "short (<40 chars, like one clause)"), (40, 150, "medium (40-149)"), (150, 10**9, "long (150+)")]


def tfidf_proba(train: pd.DataFrame, df: pd.DataFrame) -> np.ndarray:
    """TF-IDF fit on the train split only, exactly as ml/sentiment.train_and_evaluate does before it reports
    scores. (The saved sentiment_model.joblib is refit on train+validation, so it has seen the validation
    reviews and cannot be used to tune anything on them.)"""
    def tok(s: pd.Series) -> pd.Series:
        return s.map(lambda x: " ".join(tokenize(x)))
    model = SentimentModel().fit(train["text"], tok(train["text"]), train["label"].to_numpy())
    return model.proba(df["text"], tok(df["text"]))


def bert_proba(df: pd.DataFrame, trained_at: str | None) -> np.ndarray:
    if CACHE.exists():
        z = np.load(CACHE)
        if len(z["bert"]) == len(df) and str(z.get("trained_at", "")) == str(trained_at):
            return z["bert"]
    print("WangchanBERTa scoring (slow on CPU)...", flush=True)
    bert = bert_sentiment.BertSentiment.load(bert_sentiment.model_dir(ARTIFACTS))
    p = bert.proba(df["text"].tolist())
    np.savez(CACHE, bert=p, trained_at=np.array(str(trained_at)))
    return p


def best_neutral_weight(y, p) -> float:
    return max((f1_score(y, pick_labels(p, w), average="macro"), float(w)) for w in NEUTRAL_WEIGHTS)[1]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    full = pd.read_csv(CSV)
    full["text"] = full["text"].fillna("").astype(str)
    df = full[full["split"].isin(["val", "test"])].reset_index(drop=True)
    trained_at = json.loads((bert_sentiment.model_dir(ARTIFACTS) / bert_sentiment.META_FILE)
                            .read_text(encoding="utf-8")).get("trained_at")
    print("fitting TF-IDF on the train split...", flush=True)
    p_t = tfidf_proba(full[full["split"] == "train"], df)
    p_b = bert_proba(df, trained_at)
    val, test = (df["split"] == "val").to_numpy(), (df["split"] == "test").to_numpy()
    y = df["label"].to_numpy()

    w_bert, nw_blend = tune_blend(y[val], p_t[val], p_b[val])
    candidates = {
        "tfidf": (p_t, best_neutral_weight(y[val], p_t[val])),
        "wangchanberta": (p_b, best_neutral_weight(y[val], p_b[val])),
        f"blend (bert weight {w_bert})": (blend(p_t, p_b, w_bert), nw_blend),
    }
    rows = {}
    for name, (p, nw) in candidates.items():
        pred = pick_labels(p[test], nw)
        rows[name] = {"neutral_weight": nw, "test": _scores(y[test], pred),
                      "test_polarity_only": _polarity_scores(y[test], p[test])}
        lengths = df.loc[test, "text"].fillna("").str.len().to_numpy()
        rows[name]["by_length_f1_macro"] = {
            label: round(float(f1_score(y[test][(lengths >= lo) & (lengths < hi)],
                                        pred[(lengths >= lo) & (lengths < hi)], average="macro")), 4)
            for lo, hi, label in LENGTH_BUCKETS}

    print(f"{'model':28} {'F1 macro':>8} {'acc':>6} {'pos':>6} {'neu':>6} {'neg':>6} {'pos/neg':>8}   by length")
    for name, r in rows.items():
        t = r["test"]
        print(f"{name:28} {t['f1_macro']:8.4f} {t['accuracy']:6.3f} {t['f1_positive']:6.3f} {t['f1_neutral']:6.3f} "
              f"{t['f1_negative']:6.3f} {r['test_polarity_only']['f1_macro']:8.4f}   "
              + "  ".join(f"{v:.3f}" for v in r["by_length_f1_macro"].values()))

    tfidf_f1 = rows["tfidf"]["test"]["f1_macro"]
    blend_name = next(k for k in rows if k.startswith("blend"))
    out = {"bert_weight": w_bert, "neutral_weight": nw_blend, "tfidf_test_f1_macro": tfidf_f1,
           "blend_test": rows[blend_name]["test"], "blend_test_polarity_only": rows[blend_name]["test_polarity_only"],
           "blend_confusion_matrix_test": {"labels": CLASSES, "matrix": confusion_matrix(
               y[test], pick_labels(blend(p_t, p_b, w_bert)[test], nw_blend), labels=[0, 1, 2]).tolist()},
           "comparison": rows, "bert_trained_at": trained_at,
           "use": w_bert > 0 and rows[blend_name]["test"]["f1_macro"] > tfidf_f1}
    (ARTIFACTS / HYBRID_FILE).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nwrote {ARTIFACTS / HYBRID_FILE} (use={out['use']}, bert weight {w_bert}, neutral weight {nw_blend})")


if __name__ == "__main__":
    main()
