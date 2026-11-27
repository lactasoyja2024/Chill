"""Labelled training data from a prepared CSV with its own train / val / test split
(places_with_reviews_clean.csv: one row per place, up to 5 reviews in review_1..review_5 with
review_k_rating, review_k_time and review_k_split).

Its split is by time (train: reviews before April 2026, val: April-June 2026, test: from July 2026), so the
reported scores answer "how well does a model trained on the past label next season's reviews". The website's
reviews in MongoDB are still the ones that get scored; this file only decides what the models learn from and
how they are tested.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .text import clean_text

SPLIT_NAMES = {"train": "train", "val": "val", "valid": "val", "validation": "val", "test": "test"}
MAX_SLOTS = 5


def load_split_csv(path: Path) -> pd.DataFrame:
    """Long format: place_id, text, rating_5, review_time, split (train|val|test), clean, source='google'."""
    wide = pd.read_csv(path, low_memory=False)
    slots = [k for k in range(1, MAX_SLOTS + 1) if f"review_{k}" in wide.columns]
    if not slots or "place_id" not in wide.columns:
        raise ValueError(f"{path}: expected place_id and review_1..review_{MAX_SLOTS} columns")
    parts = []
    for k in slots:
        need = [f"review_{k}", f"review_{k}_rating", f"review_{k}_split"]
        missing = [c for c in need if c not in wide.columns]
        if missing:
            raise ValueError(f"{path}: missing columns {missing}")
        part = wide[["place_id", *need]].copy()
        part.columns = ["place_id", "text", "rating_5", "split"]
        part["review_time"] = wide.get(f"review_{k}_time")
        parts.append(part)
    df = pd.concat(parts, ignore_index=True)
    df = df[df["text"].notna() & df["rating_5"].notna()].copy()
    df["split"] = df["split"].astype(str).str.strip().str.lower().map(SPLIT_NAMES)
    if df["split"].isna().any():
        raise ValueError(f"{path}: unknown split values; expected train / val / test")
    df["clean"] = df["text"].astype(str).map(clean_text)
    df = df[df["clean"].str.len() >= 2].drop_duplicates(subset=["place_id", "clean"])
    df["source"] = "google"
    return df.reset_index(drop=True)
