"""Export the exact train / validation / test split the sentiment model uses, for fine-tuning WangchanBERTa
(scripts/train_wangchanberta.py, here or on Google Colab with notebooks/wangchanberta_sentiment.ipynb).

Same cleaning, 3-class labelling and random_state as ml/pipeline.py + ml/sentiment.py, so scores are
comparable with the TF-IDF model. Read-only on MongoDB. Writes (both git-ignored):
    data/sentiment_split.csv      split, text, label (0 negative, 1 neutral, 2 positive), stars, review_id
    data/wangchanberta_colab.zip  that CSV + the training code, to upload to Colab in one go

Run from Backend/:  python -m scripts.export_sentiment_split
"""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

import pandas as pd
from pymongo import MongoClient
from sklearn.model_selection import train_test_split

from app.config import settings
from ml.sentiment import RANDOM_STATE, make_labels_3class
from ml.text import clean_text
from ml.training_data import load_split_csv

BACKEND = Path(__file__).resolve().parents[1]
DATA = BACKEND.parent / "data"
OUT = DATA / "sentiment_split.csv"
BUNDLE = DATA / "wangchanberta_colab.zip"


def build_split(db) -> pd.DataFrame:
    """Mirrors ml/pipeline.py step 1 + ml/sentiment.train_and_evaluate's split exactly."""
    df = pd.DataFrame(list(db.reviews.find({"source": "google", "has_text": True},
                                           {"_id": 1, "place_id": 1, "rating_5": 1, "text": 1, "source": 1})))
    df["clean"] = df["text"].map(clean_text)
    df = df[df["clean"].str.len() >= 2].drop_duplicates(subset=["place_id", "clean"])
    lab = make_labels_3class(df)
    train_val, test = train_test_split(lab, test_size=0.20, random_state=RANDOM_STATE, stratify=lab["y"])
    train, val = train_test_split(train_val, test_size=0.125, random_state=RANDOM_STATE, stratify=train_val["y"])
    out = pd.concat([train.assign(split="train"), val.assign(split="val"), test.assign(split="test")])
    return out[["split", "clean", "y", "rating_5", "_id"]].rename(
        columns={"clean": "text", "y": "label", "rating_5": "stars", "_id": "review_id"})


def write_bundle() -> None:
    """The CSV plus the code the training script imports (ml/*.py, scripts/train_wangchanberta.py)."""
    with zipfile.ZipFile(BUNDLE, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(OUT, "data/sentiment_split.csv")
        for f in sorted((BACKEND / "ml").glob("*.py")):
            z.write(f, f"ml/{f.name}")
        z.write(BACKEND / "scripts" / "__init__.py", "scripts/__init__.py")
        z.write(BACKEND / "scripts" / "train_wangchanberta.py", "scripts/train_wangchanberta.py")


def build_split_from_csv(path: Path) -> pd.DataFrame:
    """The given train / val / test split of a prepared CSV (ml/training_data.py), same as build_ml --train-csv."""
    lab = make_labels_3class(load_split_csv(path))
    return pd.DataFrame({"split": lab["split"], "text": lab["clean"], "label": lab["y"], "stars": lab["rating_5"],
                         "review_id": range(len(lab))})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from-csv", type=Path, default=None,
                    help="use this prepared CSV and its own split (same as build_ml --train-csv) instead of MongoDB")
    args = ap.parse_args()
    if args.from_csv:
        out = build_split_from_csv(args.from_csv)
    else:
        out = build_split(MongoClient(settings.mongodb_uri)[settings.mongodb_db])
    DATA.mkdir(exist_ok=True)
    out.to_csv(OUT, index=False, encoding="utf-8")
    write_bundle()
    sizes = out.groupby(["split", "label"]).size().unstack(fill_value=0)
    print(f"wrote {OUT}\n{sizes}\nwrote {BUNDLE} (upload this to Colab)")


if __name__ == "__main__":
    main()
