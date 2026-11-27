"""Compare candidate review-sentiment models on exactly the data and split the real model uses.

Usage (from Backend/):
    python -m scripts.compare_models                     print the table and save ml/artifacts/model_comparison.json
    python -m scripts.compare_models --out results.json  save somewhere else

Read-only: it reads reviews from MongoDB and writes only the comparison file. It does not change the
database, the trained models (*.joblib) or metrics.json, so the website is not affected.

Every row uses the same steps as scripts/build_ml.py: same cleaning, Thai tokenisation, star-based labels
(4-5 positive, 1-2 negative, 3 left out) and the same stratified 70/10/20 split with random_state=42.
The last row is the model the website really uses (C6 with the decision threshold tuned on validation),
and is checked against ml/artifacts/metrics.json so the comparison is known to match production.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import scipy.sparse as sp  # noqa: E402
from pymongo import MongoClient  # noqa: E402
from sklearn.base import clone  # noqa: E402
from sklearn.dummy import DummyClassifier  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import f1_score, precision_score, recall_score  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402
from sklearn.naive_bayes import MultinomialNB  # noqa: E402
from sklearn.svm import LinearSVC  # noqa: E402

from app.config import settings  # noqa: E402
from ml.sentiment import RANDOM_STATE, SentimentModel, make_labels  # noqa: E402
from ml.text import clean_text, tokenize  # noqa: E402

THRESHOLD_GRID = np.round(np.arange(0.20, 0.81, 0.025), 3)  # same grid as ml/sentiment.py


def log(msg: str, t0: float) -> None:
    print(f"[{time.time() - t0:6.1f}s] {msg}", flush=True)


def load_reviews(db) -> pd.DataFrame:
    """Same query, cleaning and de-duplication as step 1 of ml/pipeline.py."""
    rows = list(db.reviews.find(
        {"source": "google", "has_text": True},
        {"_id": 1, "place_id": 1, "rating_5": 1, "text": 1, "source": 1, "linked": 1, "review_time": 1},
    ))
    df = pd.DataFrame(rows)
    df["clean"] = df["text"].map(clean_text)
    df = df[df["clean"].str.len() >= 2]
    df = df.drop_duplicates(subset=["place_id", "clean"])
    df["tokens"] = df["clean"].map(lambda s: " ".join(tokenize(s)))
    return df


def split(labelled: pd.DataFrame):
    """Same split as train_and_evaluate in ml/sentiment.py."""
    train_val, test = train_test_split(labelled, test_size=0.20, random_state=RANDOM_STATE, stratify=labelled["y"])
    train, val = train_test_split(train_val, test_size=0.125, random_state=RANDOM_STATE, stratify=train_val["y"])
    return train, val, test


def scores(y, pred) -> dict:
    return {
        "f1_macro": round(float(f1_score(y, pred, average="macro")), 4),
        "f1_negative": round(float(f1_score(y, pred, pos_label=0, zero_division=0)), 4),
        "recall_negative": round(float(recall_score(y, pred, pos_label=0, zero_division=0)), 4),
        "precision_negative": round(float(precision_score(y, pred, pos_label=0, zero_division=0)), 4),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Compare review-sentiment models")
    ap.add_argument("--out", type=Path, default=settings.ml_artifacts_dir / "model_comparison.json")
    args = ap.parse_args()
    t0 = time.time()

    db = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)[settings.mongodb_db]
    if db.reviews.estimated_document_count() == 0:
        raise SystemExit("No reviews in MongoDB. Run `python -m scripts.import_csv` first.")

    df = load_reviews(db)
    log(f"cleaned + tokenised {len(df):,} reviews (Thai tokenising is the slow part)", t0)
    train, val, test = split(make_labels(df))
    y_train, y_val, y_test = train["y"].values, val["y"].values, test["y"].values
    log(f"labelled split: train {len(train):,} / validation {len(val):,} / test {len(test):,}", t0)

    # The three feature sets, with exactly the vectoriser settings of the real model, fitted once on train.
    proto = SentimentModel()
    feats = {}
    for name, vec, column in (("word", proto.word_vec, "tokens"), ("bigram", proto.word_bigram_vec, "tokens"), ("char", proto.char_vec, "clean")):
        v = clone(vec)
        feats[name] = (v.fit_transform(train[column]), v.transform(val[column]), v.transform(test[column]))
    log("features ready: " + ", ".join(f"{k} {m[0].shape[1]:,}" for k, m in feats.items()), t0)

    def combo(*names):
        return [sp.hstack([feats[n][i] for n in names]).tocsr() for i in range(3)]

    word = combo("word")
    char = combo("char")
    everything = combo("word", "bigram", "char")  # same order as SentimentModel._features
    real_lr = proto.clf  # LogisticRegression(max_iter=3000, class_weight="balanced", C=4.0)

    candidates = [
        ("B1", "Majority (ทายบวกทุกข้อความ)", None, DummyClassifier(strategy="most_frequent")),
        ("B2", "สุ่มตามสัดส่วน", None, DummyClassifier(strategy="stratified", random_state=RANDOM_STATE)),
        ("C1", "คำ + Naive Bayes", word, MultinomialNB()),
        ("C2", "คำ + LogReg", word, LogisticRegression(max_iter=3000, C=4.0)),
        ("C3", "คำ + LogReg balanced", word, clone(real_lr)),
        ("C4", "ตัวอักษร + LogReg balanced", char, clone(real_lr)),
        ("C5", "ทั้งหมด + LinearSVC balanced", everything, LinearSVC(class_weight="balanced", C=1.0, max_iter=5000)),
        ("C6", "ทั้งหมด + LogReg balanced (เกณฑ์ 0.5)", everything, clone(real_lr)),
    ]

    rows = []
    c6 = None
    for key, name, X, model in candidates:
        Xtr, Xva, Xte = X if X is not None else ([[0]] * len(y_train), [[0]] * len(y_val), [[0]] * len(y_test))
        model.fit(Xtr, y_train)
        row = {"key": key, "name": name, "threshold": 0.5 if hasattr(model, "predict_proba") and X is not None else None,
               "validation": scores(y_val, model.predict(Xva)), "test": scores(y_test, model.predict(Xte))}
        rows.append(row)
        if key == "C6":
            c6 = (model, Xva, Xte)
        log(f"{key} done: F1 macro test {row['test']['f1_macro']}", t0)

    # C6 + threshold tuned on validation only = what the website uses.
    model, Xva, Xte = c6
    p_val, p_test = model.predict_proba(Xva)[:, 1], model.predict_proba(Xte)[:, 1]
    best_f1, best_t = max((f1_score(y_val, (p_val >= t).astype(int), average="macro"), t) for t in THRESHOLD_GRID)
    rows.append({
        "key": "C6*", "name": f"ทั้งหมด + LogReg balanced + ปรับเกณฑ์เป็น {best_t} (ใช้จริงบนเว็บ)", "threshold": float(best_t),
        "validation": scores(y_val, (p_val >= best_t).astype(int)), "test": scores(y_test, (p_test >= best_t).astype(int)),
    })
    log(f"C6* tuned threshold {best_t}: F1 macro test {rows[-1]['test']['f1_macro']}", t0)

    # Does this run reproduce the production model's published numbers?
    check = {"matches_metrics_json": None}
    metrics_path = settings.ml_artifacts_dir / "metrics.json"
    if metrics_path.exists():
        prod = json.loads(metrics_path.read_text(encoding="utf-8"))
        ours = rows[-1]
        diffs = {k: round(abs(ours["test"][k] - prod["test"][k]), 4) for k in ours["test"]}
        check = {
            "matches_metrics_json": prod.get("threshold") == ours["threshold"] and max(diffs.values()) <= 0.002,
            "production_threshold": prod.get("threshold"),
            "largest_difference": max(diffs.values()),
        }

    # A model is picked on validation F1 macro; the test column is only reported, never used to choose.
    chosen = max((r for r in rows if r["key"].startswith("C")), key=lambda r: r["validation"]["f1_macro"])
    result = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "data": {"train": len(train), "validation": len(val), "test": len(test),
                 "negative_share": round(float(1 - make_labels(df)["y"].mean()), 4)},
        "rows": rows,
        "chosen_on_validation": chosen["key"],
        "check_against_production": check,
        "notes": "Same cleaning, tokenisation, labels and split as scripts/build_ml.py (random_state=42). "
                 "Model choice uses validation F1 macro only.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 104)
    print(f"{'โมเดล':<52}{'F1 val':>9}{'F1 test':>9}{'F1 ลบ':>9}{'Recall ลบ':>11}{'Precision ลบ':>14}")
    print("-" * 104)
    for r in rows:
        v, t = r["validation"], r["test"]
        mark = "  <- เลือก" if r["key"] == chosen["key"] else ""
        label = f"{r['key']} {r['name']}"
        print(f"{label:<52}{v['f1_macro']:>9.3f}{t['f1_macro']:>9.3f}{t['f1_negative']:>9.3f}"
              f"{t['recall_negative']:>11.3f}{t['precision_negative']:>14.3f}{mark}")
    print("=" * 104)
    print(f"เลือกจาก F1 macro ของ validation: {chosen['key']}  (คอลัมน์ test ใช้รายงานผลเท่านั้น)")
    if check["matches_metrics_json"] is None:
        print("ไม่พบ metrics.json จึงยังเทียบกับโมเดลที่ใช้จริงไม่ได้")
    elif check["matches_metrics_json"]:
        print("แถว C6* ตรงกับ metrics.json ของโมเดลที่เว็บใช้จริง")
    else:
        print(f"⚠ แถว C6* ไม่ตรงกับ metrics.json (เกณฑ์ที่ใช้จริง {check['production_threshold']}, ต่างสูงสุด {check['largest_difference']})\n"
              "  โมเดลบนเว็บถูกเทรนไว้ก่อน ด้วยข้อมูลหรือเวอร์ชันไลบรารีที่อาจต่างจากตอนนี้\n"
              "  ถ้าต้องการให้ตรงกัน ให้รัน `python -m scripts.build_ml` ใหม่ (จะเปลี่ยนโมเดลที่เว็บใช้) แล้วรันสคริปต์นี้อีกครั้ง")
    print(f"บันทึกผลที่: {args.out}")
    log("finished", t0)


if __name__ == "__main__":
    main()
