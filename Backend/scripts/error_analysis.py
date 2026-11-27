"""Where does the review-sentiment model go wrong? Breaks the test-set errors down by pattern.

Usage (from Backend/):
    python -m scripts.error_analysis                         print the report, save ml/artifacts/error_analysis.json
    python -m scripts.error_analysis --threshold 0.4         analyse at another decision threshold

Read-only, like scripts/compare_models.py: same data, cleaning, labels and 70/10/20 split as the real model.
The model is the chosen C6 setup trained on the train split, so its test predictions are honest.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from pymongo import MongoClient  # noqa: E402
from sklearn.metrics import confusion_matrix  # noqa: E402

from app.config import settings  # noqa: E402
from ml.sentiment import SentimentModel, make_labels  # noqa: E402
from scripts.compare_models import load_reviews, split  # noqa: E402

CONTRAST = re.compile(r"แต่|แต่ว่า|ถึงแม้|ทั้งที่|\bbut\b|\bhowever\b|\balthough\b", re.I)
NEGATION = re.compile(r"ไม่|\bnot\b|n't|\bno\b", re.I)
THAI = re.compile(r"[฀-๿]")
SAMPLES = 12


def rate(mask: pd.Series, wrong: pd.Series) -> dict:
    n = int(mask.sum())
    return {"reviews": n, "errors": int((wrong & mask).sum()), "error_rate": round(float((wrong & mask).sum() / n), 4) if n else None}


def main() -> None:
    ap = argparse.ArgumentParser(description="Error analysis of the review-sentiment model")
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--out", type=Path, default=settings.ml_artifacts_dir / "error_analysis.json")
    args = ap.parse_args()
    t0 = time.time()

    db = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)[settings.mongodb_db]
    train, val, test = split(make_labels(load_reviews(db)))
    print(f"[{time.time() - t0:5.0f}s] data ready, training the C6 model on train only", flush=True)
    model = SentimentModel().fit(train["clean"], train["tokens"], train["y"].values)

    t = test.copy()
    t["p_pos"] = model.predict_proba(t["clean"], t["tokens"])
    t["pred"] = (t["p_pos"] >= args.threshold).astype(int)
    t["wrong"] = t["pred"] != t["y"]
    t["n_tokens"] = t["tokens"].str.split().str.len()
    fn = t[(t["y"] == 0) & (t["pred"] == 1)]  # really negative, model said positive (missed complaints)
    fp = t[(t["y"] == 1) & (t["pred"] == 0)]  # really positive, model said negative (false alarms)
    neg, pos = t["y"] == 0, t["y"] == 1

    length = pd.cut(t["n_tokens"], [-1, 5, 20, 10**6], labels=["สั้น (≤5 คำ)", "กลาง (6-20 คำ)", "ยาว (>20 คำ)"])
    thai_share = t["clean"].map(lambda s: len(THAI.findall(s)) / max(1, len(s.replace(" ", ""))))

    def by(mask_fn):
        return {"negative_reviews_missed": rate(neg & mask_fn, t["wrong"]), "positive_reviews_flagged": rate(pos & mask_fn, t["wrong"])}

    def examples(df, ascending):
        rows = df.sort_values("p_pos", ascending=ascending).head(SAMPLES)
        return [{"stars": int(r.rating_5), "p_positive": round(float(r.p_pos), 3), "text": r.text.strip().replace("\n", " ")[:160]} for r in rows.itertuples()]

    result = {
        "threshold": args.threshold,
        "test_reviews": len(t),
        "confusion_matrix": {"labels": ["negative", "positive"], "matrix": confusion_matrix(t["y"], t["pred"], labels=[0, 1]).tolist()},
        "missed_negative_by_stars": {str(s): rate(t["rating_5"] == s, t["wrong"]) for s in (1, 2)},
        "false_alarm_by_stars": {str(s): rate(t["rating_5"] == s, t["wrong"]) for s in (4, 5)},
        "by_length": {str(lab): by(length == lab) for lab in length.cat.categories},
        "with_contrast_word": by(t["text"].str.contains(CONTRAST)),
        "without_contrast_word": by(~t["text"].str.contains(CONTRAST)),
        "with_negation": by(t["clean"].str.contains(NEGATION)),
        "mostly_thai": by(thai_share >= 0.5),
        "mostly_english": by(thai_share < 0.5),
        "examples_missed_negative": examples(fn, ascending=False),   # most confident wrong first
        "examples_false_alarm": examples(fp, ascending=True),
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    m = result["confusion_matrix"]["matrix"]
    print(f"\nthreshold {args.threshold} | test {len(t):,} reviews")
    print(f"confusion matrix  จริงลบ: ทายลบ {m[0][0]}, ทายบวก {m[0][1]}  |  จริงบวก: ทายลบ {m[1][0]}, ทายบวก {m[1][1]}")
    print("\nรีวิวลบที่พลาด (ทายเป็นบวก) แยกตามดาว:", {k: v for k, v in result["missed_negative_by_stars"].items()})
    print("รีวิวบวกที่ทายผิดเป็นลบ แยกตามดาว:", {k: v for k, v in result["false_alarm_by_stars"].items()})
    for key in ("by_length",):
        for lab, v in result[key].items():
            print(f"{lab:<16} พลาดรีวิวลบ {v['negative_reviews_missed']}   ทายบวกเป็นลบ {v['positive_reviews_flagged']}")
    for key in ("with_contrast_word", "without_contrast_word", "with_negation", "mostly_thai", "mostly_english"):
        v = result[key]
        print(f"{key:<22} พลาดรีวิวลบ {v['negative_reviews_missed']}   ทายบวกเป็นลบ {v['positive_reviews_flagged']}")
    print("\n--- รีวิวลบที่โมเดลมั่นใจผิดว่าเป็นบวกมากที่สุด ---")
    for e in result["examples_missed_negative"]:
        print(f"{e['stars']}★ p={e['p_positive']}: {e['text']}")
    print("\n--- รีวิวบวกที่โมเดลมั่นใจผิดว่าเป็นลบมากที่สุด ---")
    for e in result["examples_false_alarm"]:
        print(f"{e['stars']}★ p={e['p_positive']}: {e['text']}")
    print(f"\nบันทึกผลที่: {args.out}")


if __name__ == "__main__":
    main()
