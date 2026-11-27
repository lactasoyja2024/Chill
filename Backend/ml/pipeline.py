"""End-to-end ML pipeline: clean reviews -> train/evaluate sentiment -> score reviews ->
aggregate per place (sentiment, aspects, highlights) -> build content model -> write to MongoDB.

Sentiment (auto mode), in order of preference:
  1. hybrid: TF-IDF and WangchanBERTa class probabilities averaged with the weight that
     scripts/compare_sentiment_models.py tuned on validation (ml/artifacts/hybrid_sentiment.json), if it beats TF-IDF;
  2. WangchanBERTa alone, if its test F1 beats TF-IDF;
  3. TF-IDF + Logistic Regression, which is always trained: baseline in metrics.json and fallback.
The recommender's content model is always TF-IDF.

Run via:  python -m scripts.build_ml [--sentiment auto|tfidf|wangchanberta]
"""
from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from pymongo import UpdateOne

from . import bert_sentiment
from .hybrid import HYBRID_FILE, blend
from .aspects import ASPECTS, aspect_clauses
from .interests import INTERESTS
from .recommender import build_content_model, place_profile_text, save_content_model
from .sentiment import CLASSES, SentimentModel, pick_labels, make_labels_3class, positivity, top_terms, train_and_evaluate
from .text import clean_text, tokenize
from .training_data import load_split_csv

SENTIMENT_FILE = "sentiment_model.joblib"
CONTENT_FILE = "content_model.joblib"
METRICS_FILE = "metrics.json"

SENTIMENT_PRIOR_M = 5      # pseudo-reviews for Bayesian smoothing of sentiment
RATING_PRIOR_M = 20        # pseudo-ratings for Bayesian smoothing of Google rating
MAX_REVIEWS_IN_PROFILE = 40


def _log(msg: str, t0: float) -> None:
    print(f"[ml {time.time() - t0:6.1f}s] {msg}", flush=True)


def _bulk(coll, ops, batch=2000):
    for i in range(0, len(ops), batch):
        coll.bulk_write(ops[i : i + batch], ordered=False)


class Scorer:
    """The model that scores reviews: proba(cleaned texts) -> (n, 3) in CLASSES order, plus its label rule."""

    def __init__(self, name: str, proba: Callable[[list[str]], np.ndarray], labels_from: Callable[[np.ndarray], np.ndarray]):
        self.name, self.proba, self.labels_from = name, proba, labels_from


def _tfidf_scorer(model: SentimentModel) -> Scorer:
    def proba(texts: list[str]) -> np.ndarray:
        clean = pd.Series(list(texts))
        return model.proba(clean, clean.map(lambda s: " ".join(tokenize(s))))
    return Scorer("tfidf_logreg_3class_v2", proba, model.labels_from)


TFIDF_SUMMARY_KEYS = ("model", "neutral_weight", "validation_f1_macro", "test", "test_polarity_only",
                      "confusion_matrix_test", "split")


def _hybrid_config(artifacts_dir: Path, bert, tfidf_metrics: dict, log) -> dict | None:
    """hybrid_sentiment.json from scripts/compare_sentiment_models.py, if it is still valid: written for this
    WangchanBERTa model and this TF-IDF model (same test F1 = same data and training), and the blend helps."""
    path = artifacts_dir / HYBRID_FILE
    if not path.exists():
        return None
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if cfg.get("bert_trained_at") != bert.meta.get("trained_at") or             cfg.get("tfidf_test_f1_macro") != tfidf_metrics.get("test", {}).get("f1_macro"):
        log("sentiment: hybrid_sentiment.json is out of date (models retrained); re-run scripts.compare_sentiment_models")
        return None
    return cfg if cfg.get("use") and float(cfg.get("bert_weight", 0)) > 0 else None


def choose_scorer(mode: str, artifacts_dir: Path, tfidf: SentimentModel, tfidf_metrics: dict, log) -> tuple[Scorer, dict]:
    """Pick the review scorer and build the metrics that describe it.
    mode: "auto" (WangchanBERTa if a fully trained model is installed and its test F1 macro beats TF-IDF's),
    "tfidf", or "wangchanberta" (forced, whatever its score)."""
    tfidf_metrics = {**tfidf_metrics, "active_model": "tfidf"}
    if mode == "tfidf":
        return _tfidf_scorer(tfidf), tfidf_metrics
    path = bert_sentiment.model_dir(artifacts_dir)
    if not bert_sentiment.is_available(artifacts_dir):
        why = (f"no fine-tuned model in {path}" if not (path / "config.json").exists()
               else "torch / transformers are not installed (pip install -r requirements-bert.txt)")
        if mode == "wangchanberta":
            raise RuntimeError(f"WangchanBERTa requested but {why}. Train it with scripts/train_wangchanberta.py.")
        log(f"sentiment: TF-IDF ({why})")
        return _tfidf_scorer(tfidf), tfidf_metrics

    bert = bert_sentiment.BertSentiment.load(path)
    if bert.meta.get("smoke_test") and mode == "auto":
        log(f"sentiment: TF-IDF (the model in {path} is only a smoke test; use --sentiment wangchanberta to force it)")
        return _tfidf_scorer(tfidf), tfidf_metrics
    bm = dict(bert.meta.get("metrics") or {})
    # validation + test must match; train may be smaller (--max-train-per-class caps it for CPU training)
    same_split = all((bm.get("split") or {}).get(k) == (tfidf_metrics.get("split") or {}).get(k) for k in ("validation", "test"))
    if not same_split:
        log("warning: WangchanBERTa was trained on a different data split (other training data, or reviews changed "
            "since the export); its test scores are not directly comparable with TF-IDF and it may have seen TF-IDF's "
            "test reviews. Re-export (scripts.export_sentiment_split) and retrain to fix.")
        if mode == "auto":
            log("sentiment: TF-IDF (WangchanBERTa is from a different split; use --sentiment wangchanberta to force it)")
            return _tfidf_scorer(tfidf), {**tfidf_metrics, "wangchanberta_not_used": {
                "reason": "trained on a different data split", "test_f1_macro": (bm.get("test") or {}).get("f1_macro"),
                "trained_at": bert.meta.get("trained_at"), "same_split_as_tfidf": False}}
    hybrid = _hybrid_config(artifacts_dir, bert, tfidf_metrics, log) if mode == "auto" else None
    if hybrid:
        w = float(hybrid["bert_weight"])
        tfidf_scorer = _tfidf_scorer(tfidf)
        nw = float(hybrid["neutral_weight"])
        log(f"sentiment: hybrid TF-IDF {1 - w:.0%} + WangchanBERTa {w:.0%} on {bert.device} (test F1 macro "
            f"{hybrid['blend_test']['f1_macro']} vs TF-IDF {tfidf_metrics['test']['f1_macro']})")
        return Scorer(f"hybrid_tfidf_wangchanberta_w{w}",
                      lambda texts: blend(tfidf_scorer.proba(texts), bert.proba(list(texts)), w),
                      lambda p: pick_labels(p, nw)), {
            **tfidf_metrics,
            "model": f"Hybrid: TF-IDF {1 - w:.0%} + WangchanBERTa {w:.0%} (averaged class probabilities)",
            "active_model": "hybrid", "neutral_weight": nw, "bert_weight": w,
            "test": hybrid["blend_test"], "test_polarity_only": hybrid["blend_test_polarity_only"],
            "confusion_matrix_test": hybrid.get("blend_confusion_matrix_test"),
            "comparison": hybrid.get("comparison"),
            "tfidf_baseline": {k: tfidf_metrics.get(k) for k in TFIDF_SUMMARY_KEYS},
        }
    bert_f1 = (bm.get("test") or {}).get("f1_macro")
    tfidf_f1 = (tfidf_metrics.get("test") or {}).get("f1_macro")
    if mode == "auto" and bert_f1 is not None and tfidf_f1 is not None and bert_f1 <= tfidf_f1:
        log(f"sentiment: TF-IDF (WangchanBERTa test F1 macro {bert_f1} does not beat TF-IDF {tfidf_f1}; "
            "use --sentiment wangchanberta to force it)")
        return _tfidf_scorer(tfidf), {**tfidf_metrics, "wangchanberta_not_used": {
            "reason": "lower test F1 macro than TF-IDF", "test_f1_macro": bert_f1,
            "trained_at": bert.meta.get("trained_at"), "same_split_as_tfidf": same_split}}
    metrics = {
        **bm,
        "active_model": "wangchanberta",
        "wangchanberta": {k: bert.meta.get(k) for k in ("base_model", "trained_at", "best_epoch", "device", "epochs",
                                                        "max_train_per_class", "smoke_test", "max_length")},
        "same_split_as_tfidf": same_split,
        "tfidf_baseline": {k: tfidf_metrics.get(k) for k in TFIDF_SUMMARY_KEYS},
        "baseline_stratified_random_test": tfidf_metrics.get("baseline_stratified_random_test"),
    }
    log(f"sentiment: WangchanBERTa on {bert.device} (test F1 macro {bm.get('test', {}).get('f1_macro')} vs "
        f"TF-IDF {tfidf_metrics['test']['f1_macro']})")
    return Scorer("wangchanberta_3class_v1", lambda texts: bert.proba(list(texts)), bert.labels_from), metrics


def clause_aspect_labels(texts: list[str], review_labels: list[str], scorer: Scorer) -> tuple[list[dict], dict]:
    """Per review, {aspect: label}. A review that changes direction ("วิวสวย แต่ห้องน้ำสกปรก") is split
    into clauses and each aspect takes the label of the clause(s) mentioning it (probabilities averaged
    when several do). Single-clause reviews keep the review's own label, so no extra scoring is needed."""
    out: list[dict] = [{} for _ in texts]
    jobs: list[tuple[int, str, list[int]]] = []  # (review index, aspect, clause indexes into `pending`)
    pending: list[str] = []
    split_reviews = 0
    for i, text in enumerate(texts):
        clauses, where = aspect_clauses(text)
        if not where:
            continue
        if len(clauses) < 2:
            out[i] = {k: review_labels[i] for k in where}
            continue
        split_reviews += 1
        local: dict[int, int] = {}
        for key, idxs in where.items():
            refs = []
            for c in idxs:
                clean = clean_text(clauses[c])
                if len(clean) < 2:
                    continue
                if c not in local:
                    local[c] = len(pending)
                    pending.append(clean)
                refs.append(local[c])
            if refs:
                jobs.append((i, key, refs))
            else:
                out[i][key] = review_labels[i]
    if pending:
        proba = scorer.proba(pending)
        for i, key, refs in jobs:
            out[i][key] = CLASSES[int(scorer.labels_from(proba[refs].mean(axis=0, keepdims=True))[0])]
    differing = sum(1 for i, d in enumerate(out) for v in d.values() if v != review_labels[i])
    stats = {"reviews_with_aspects": sum(1 for d in out if d), "reviews_split_into_clauses": split_reviews,
             "clauses_scored": len(pending), "aspect_mentions": sum(len(d) for d in out),
             "aspect_labels_differing_from_review": differing}
    return out, stats


def run(db, artifacts_dir: Path, sentiment: str = "auto", train_csv: Path | None = None) -> dict:
    """train_csv: learn sentiment from this prepared CSV and its own train/val/test split
    (ml/training_data.py) instead of a random split of the MongoDB reviews. MongoDB reviews are scored either way."""
    t0 = time.time()
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    # ---------------- 1. load + clean reviews (linked Google reviews with text)
    rows = list(
        db.reviews.find(
            {"source": "google", "has_text": True},
            {"_id": 1, "place_id": 1, "rating_5": 1, "text": 1, "source": 1, "linked": 1, "review_time": 1},
        )
    )
    df = pd.DataFrame(rows)
    _log(f"loaded {len(df):,} Google reviews with text", t0)
    df["clean"] = df["text"].map(clean_text)
    before = len(df)
    df = df[df["clean"].str.len() >= 2]
    # drop exact duplicate texts for the same place (spam/copies) before training & aggregation
    df = df.drop_duplicates(subset=["place_id", "clean"])
    cleaning = {"loaded": before, "after_empty_and_duplicate_removal": len(df)}
    df["tokens"] = df["clean"].map(lambda s: " ".join(tokenize(s)))
    _log(f"cleaned + tokenised {len(df):,} reviews", t0)

    # ---------------- 2. train + evaluate the TF-IDF sentiment model (baseline + fallback), pick the scorer
    if train_csv:
        tr = load_split_csv(train_csv)
        tr["tokens"] = tr["clean"].map(lambda s: " ".join(tokenize(s)))
        labelled = make_labels_3class(tr)
        _log(f"training data: {train_csv.name} ({len(labelled):,} labelled reviews, "
             + ", ".join(f"{k} {v:,}" for k, v in labelled["split"].value_counts().items()) + ")", t0)
    else:
        labelled = make_labels_3class(df)
    model, tfidf_metrics = train_and_evaluate(labelled)
    tfidf_metrics["training_data"] = train_csv.name if train_csv else "MongoDB reviews (random split)"
    model.save(artifacts_dir / SENTIMENT_FILE)
    _log(
        f"TF-IDF sentiment test F1 macro={tfidf_metrics['test']['f1_macro']} (neg F1={tfidf_metrics['test']['f1_negative']}, "
        f"neutral F1={tfidf_metrics['test']['f1_neutral']}, pos F1={tfidf_metrics['test']['f1_positive']}) "
        f"neutral weight={model.neutral_weight}",
        t0,
    )
    scorer, metrics = choose_scorer(sentiment, artifacts_dir, model, tfidf_metrics, lambda m: _log(m, t0))
    metrics["cleaning"] = cleaning
    metrics["indicative_terms"] = top_terms(model)  # words the TF-IDF model leans on (explainability)

    # ---------------- 3. score all reviews (3 class probabilities + one 0..1 positivity score)
    proba = model.proba(df["clean"], df["tokens"]) if scorer.name.startswith("tfidf") else scorer.proba(df["clean"].tolist())
    df["neg_prob"], df["neu_prob"], df["pos_prob"] = proba[:, 0], proba[:, 1], proba[:, 2]
    df["score"] = positivity(proba)
    df["label"] = np.array(CLASSES)[scorer.labels_from(proba)]
    ops = [
        UpdateOne(
            {"_id": int(r.rid)},
            {"$set": {"sentiment": {"label": r.label, "score": round(float(r.score), 4),
                                    "pos_prob": round(float(r.pos_prob), 4), "neu_prob": round(float(r.neu_prob), 4),
                                    "neg_prob": round(float(r.neg_prob), 4), "model": scorer.name}}},
        )
        for r in df[["_id", "label", "score", "pos_prob", "neu_prob", "neg_prob"]].rename(columns={"_id": "rid"}).itertuples(index=False)
    ]
    _bulk(db.reviews, ops)
    _log(f"wrote sentiment for {len(ops):,} reviews", t0)

    # ---------------- 4. aggregate per place
    linked = df[df["place_id"].notna()].copy()
    aspect_labels, aspect_stats = clause_aspect_labels(linked["text"].tolist(), linked["label"].tolist(), scorer)
    linked["aspect_labels"] = aspect_labels
    metrics["aspects"] = aspect_stats
    _log(f"aspects: {aspect_stats['reviews_split_into_clauses']:,} reviews split into clauses, "
         f"{aspect_stats['aspect_labels_differing_from_review']:,} aspect labels differ from their review's label", t0)
    global_mean = float(linked["score"].mean())

    def shares(labels, digits: int = 4) -> dict:
        labels = pd.Series(list(labels))
        return {f"{c}_share": round(float((labels == c).mean()), digits) for c in CLASSES}

    agg: dict[str, dict] = {}
    for pid, g in linked.groupby("place_id", sort=False):
        n = len(g)
        scores = g["score"].values
        smoothed = (scores.sum() + SENTIMENT_PRIOR_M * global_mean) / (n + SENTIMENT_PRIOR_M)
        aspect_rows = []
        for key in ASPECTS:
            labels = [d[key] for d in g["aspect_labels"] if key in d]
            if len(labels) >= 2:
                aspect_rows.append({"key": key, "label": ASPECTS[key]["label"], "mentions": len(labels), **shares(labels, 3)})
        aspect_rows.sort(key=lambda a: -a["mentions"])
        best = [a for a in aspect_rows if a["mentions"] >= 3 and a["positive_share"] >= 0.8]
        # a concern: at least as many complaints as praise about it
        concern = [a for a in aspect_rows if a["mentions"] >= 2 and a["negative_share"] > 0 and a["negative_share"] >= a["positive_share"]]
        g_len = g[(g["text"].str.len() >= 30) & (g["text"].str.len() <= 400)]
        pos_h = g_len[g_len["label"] == "positive"].sort_values("score", ascending=False).head(3)
        neg_h = g_len[g_len["label"] == "negative"].sort_values("score").head(2)
        agg[pid] = {
            "n_analyzed": n,
            **shares(g["label"]),
            "mean_pos_prob": round(float(g["pos_prob"].mean()), 4),
            "mean_score": round(float(scores.mean()), 4),
            "score": round(float(smoothed), 4),
            "aspects": aspect_rows[:8],
            "best_aspect": best[0]["key"] if best else None,
            "concern_aspects": [a["key"] for a in concern[:3]],
            "highlight_review_ids": {"positive": [int(x) for x in pos_h["_id"]],
                                     "negative": [int(x) for x in neg_h["_id"]]},
        }
    _log(f"aggregated sentiment/aspects for {len(agg):,} places", t0)

    # ---------------- 5. place profiles + content model
    places = list(db.places.find({}, {"name": 1, "primary_type": 1, "types": 1, "rating": 1, "rating_count": 1}))
    rev_tokens = (
        linked.sort_values("review_time", ascending=False)
        .groupby("place_id")["tokens"]
        .apply(lambda s: " ".join(s.head(MAX_REVIEWS_IN_PROFILE)))
        .to_dict()
    )
    place_ids = [p["_id"] for p in places]
    profiles = [place_profile_text(p, rev_tokens.get(p["_id"], "")) for p in places]
    content = build_content_model(place_ids, profiles)
    save_content_model(content, artifacts_dir / CONTENT_FILE)
    _log(f"content model: {content['matrix'].shape[0]:,} places × {content['matrix'].shape[1]:,} terms", t0)

    # interest affinity per place (normalised by the 99th percentile so 1.0 ≈ top 1%)
    X = content["matrix"]
    interest_scores = {}
    for key, v in content["interest_vectors"].items():
        sims = np.asarray((X @ v.T).todense()).ravel()
        p99 = np.percentile(sims[sims > 0], 99) if (sims > 0).any() else 1.0
        interest_scores[key] = np.clip(sims / p99, 0, 1)

    # ---------------- 6. quality / popularity + write places.ml
    ratings = [(p.get("rating"), p.get("rating_count") or 0) for p in places]
    rated = [(r, c) for r, c in ratings if r is not None]
    c_mean = sum(r * c for r, c in rated) / max(1, sum(c for _, c in rated))
    max_log = math.log1p(max(c for _, c in ratings) or 1)
    ops, hotel_ops = [], []
    for i, p in enumerate(places):
        r, c = ratings[i]
        if r is None:
            quality = None
            quality_norm = 0.5  # unknown -> neutral; explained in reasons
        else:
            quality = (c * r + RATING_PRIOR_M * c_mean) / (c + RATING_PRIOR_M)
            quality_norm = min(1.0, max(0.0, (quality - 3.0) / 2.0))
        sent = agg.get(p["_id"])
        sscore = sent["score"] if sent else global_mean
        iscores = {k: round(float(v[i]), 4) for k, v in interest_scores.items()}
        top_interest = max(iscores, key=iscores.get)
        ml = {
            "quality_bayes": round(quality, 4) if quality is not None else None,
            "quality_score": round(quality_norm, 4),
            "popularity_score": round(math.log1p(c) / max_log, 4),
            "sentiment": sent or {"n_analyzed": 0, "score": round(global_mean, 4), "positive_share": None,
                                  "neutral_share": None, "negative_share": None,
                                  "mean_pos_prob": None, "mean_score": None, "aspects": [], "best_aspect": None,
                                  "concern_aspects": [], "highlight_review_ids": {"positive": [], "negative": []}},
            "sentiment_score": round(float(sscore), 4),
            "interest_scores": iscores,
            "top_interest": top_interest if iscores[top_interest] >= 0.25 else None,
            "updated_at": datetime.now(timezone.utc),
        }
        ops.append(UpdateOne({"_id": p["_id"]}, {"$set": {"ml": ml}}))
        hotel_ops.append(UpdateOne({"_id": p["_id"]}, {"$set": {"ml": ml}}))
    _bulk(db.places, ops)
    # propagate to hotels collection (same _id; non-hotel ids simply match nothing)
    _bulk(db.hotels, hotel_ops)
    _log(f"wrote ml fields for {len(ops):,} places", t0)

    metrics["recommender"] = {
        "places": int(X.shape[0]),
        "vocabulary": int(X.shape[1]),
        "places_with_review_text": len(rev_tokens),
        "global_mean_score": round(global_mean, 4),
        "rating_prior_mean": round(c_mean, 4),
        "interests": {k: v["label"] for k, v in INTERESTS.items()},
    }
    metrics["built_at"] = datetime.now(timezone.utc).isoformat()
    (artifacts_dir / METRICS_FILE).write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    db.ml_runs.insert_one({**json.loads(json.dumps(metrics, ensure_ascii=False)), "created_at": datetime.now(timezone.utc)})
    _log("done", t0)
    return metrics
