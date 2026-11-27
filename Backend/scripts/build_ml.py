"""Train the sentiment model, score reviews and build the recommender. Run after import_csv.

Usage (from backend/):
    python -m scripts.build_ml                          # WangchanBERTa if a trained model is installed, else TF-IDF
    python -m scripts.build_ml --sentiment tfidf        # always the TF-IDF model
    python -m scripts.build_ml --sentiment wangchanberta  # require WangchanBERTa (error if it is missing)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402
from ml.pipeline import run  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Train/score sentiment and build the recommender")
    ap.add_argument("--sentiment", choices=["auto", "tfidf", "wangchanberta"], default="auto")
    ap.add_argument("--train-csv", type=Path, default=None,
                    help="learn sentiment from this CSV and its own train/val/test split (e.g. ../data/places_with_reviews_clean.csv)")
    args = ap.parse_args()
    db = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)[settings.mongodb_db]
    if db.places.estimated_document_count() == 0:
        raise SystemExit("No places in MongoDB. Run `python -m scripts.import_csv` first.")
    try:
        m = run(db, settings.ml_artifacts_dir, sentiment=args.sentiment, train_csv=args.train_csv)
    except RuntimeError as e:
        raise SystemExit(str(e))
    t = m["test"]
    active = {"wangchanberta": "WangchanBERTa", "hybrid": m.get("model", "Hybrid TF-IDF + WangchanBERTa")}.get(
        m.get("active_model"), "TF-IDF + Logistic Regression")
    print(f"\n===== SENTIMENT MODEL in use: {active}, 3 classes (held-out test set) =====")
    print(f"F1 macro   : {t['f1_macro']}   Accuracy: {t['accuracy']}   neutral weight: {m['neutral_weight']}")
    print(f"F1 positive: {t['f1_positive']}   F1 neutral: {t['f1_neutral']}   F1 negative: {t['f1_negative']}")
    print(f"Positive vs negative only (1-2 vs 4-5 stars) F1 macro: {m['test_polarity_only']['f1_macro']}")
    if m.get("tfidf_baseline"):
        b = m["tfidf_baseline"]["test"]
        print(f"TF-IDF baseline F1 macro: {b['f1_macro']}  (neutral {b['f1_neutral']}, negative {b['f1_negative']})")
    print(f"Baseline (stratified random) F1 macro: {m['baseline_stratified_random_test']['f1_macro']}")
    print(f"Confusion matrix [neg, neutral, pos]: {m['confusion_matrix_test']['matrix']}")
    a = m.get("aspects") or {}
    print(f"Aspects: {a.get('reviews_split_into_clauses', 0):,} reviews split into clauses, "
          f"{a.get('aspect_labels_differing_from_review', 0):,} aspect labels differ from the whole-review label")
    print(f"Artifacts: {settings.ml_artifacts_dir}")


if __name__ == "__main__":
    main()
