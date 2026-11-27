"""Fine-tune WangchanBERTa for 3-class review sentiment (negative / neutral / positive).

Uses the exact train / validation / test split of the TF-IDF model (exported by
scripts/export_sentiment_split.py), so the scores are directly comparable. The neutral weight is tuned on
validation and every reported score comes from the untouched test split, as in ml/sentiment.py.

Where to run it
  - Google Colab with a GPU (recommended, ~20-40 minutes): see notebooks/wangchanberta_sentiment.ipynb
  - This computer: works on CPU too but takes hours; --max-train-per-class makes it shorter.

Usage (from Backend/, or from the unzipped Colab bundle):
    python -m scripts.export_sentiment_split                 # writes data/sentiment_split.csv
    python -m scripts.train_wangchanberta --csv ../data/sentiment_split.csv
    python -m scripts.train_wangchanberta --csv ... --limit 40 --epochs 1   # quick smoke test

Output: ml/artifacts/wangchanberta_sentiment/ (model, tokenizer, chill_meta.json with the test scores).
Copy that folder into Backend/ml/artifacts/ and run `python -m scripts.build_ml`: it then scores the reviews
with WangchanBERTa instead of TF-IDF. Needs requirements-bert.txt (torch, transformers, sentencepiece).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import confusion_matrix, f1_score  # noqa: E402

from ml.bert_sentiment import (  # noqa: E402
    BASE_MODEL, DEFAULT_MAX_LENGTH, META_FILE, MODEL_DIRNAME, PREPROCESS_VERSION, pick_device, preprocess,
)
from ml.sentiment import CLASSES, NEUTRAL_WEIGHTS, RANDOM_STATE, _polarity_scores, _scores, pick_labels  # noqa: E402

DEFAULT_OUT = Path(__file__).resolve().parent.parent / "ml" / "artifacts" / MODEL_DIRNAME


def load_split(csv: Path, limit: int | None, max_train_per_class: int | None) -> dict[str, pd.DataFrame]:
    df = pd.read_csv(csv)
    missing = {"split", "text", "label"} - set(df.columns)
    if missing:
        raise SystemExit(f"{csv} is missing columns {missing}; re-run scripts/export_sentiment_split.py")
    if sorted(df["label"].unique()) != [0, 1, 2]:
        raise SystemExit(f"{csv} has labels {sorted(df['label'].unique())}; expected 0/1/2 (3 classes). Re-export it.")
    df["text"] = df["text"].fillna("").astype(str)
    parts = {s: df[df["split"] == s].reset_index(drop=True) for s in ("train", "val", "test")}
    if limit:  # smoke test: a few rows of each class per split
        parts = {s: d.groupby("label").head(limit).reset_index(drop=True) for s, d in parts.items()}
    if max_train_per_class:  # shorter training on CPU: cap the big classes (validation / test stay complete)
        shuffled = parts["train"].sample(frac=1.0, random_state=RANDOM_STATE)
        parts["train"] = shuffled.groupby("label").head(max_train_per_class).reset_index(drop=True)
    return parts


def predict_proba(model, tok, texts: list[str], device: str, max_length: int, batch_size: int) -> np.ndarray:
    import torch

    order = np.argsort([len(t) for t in texts])
    out = np.zeros((len(texts), len(CLASSES)), dtype=np.float32)
    model.eval()
    with torch.inference_mode():
        for start in range(0, len(texts), batch_size):
            idx = order[start:start + batch_size]
            enc = tok([texts[i] for i in idx], truncation=True, max_length=max_length, padding=True,
                      return_tensors="pt").to(device)
            out[idx] = torch.softmax(model(**enc).logits.float(), dim=-1).cpu().numpy()
    return out


def length_grouped_batches(lengths: np.ndarray, bs: int, rng: np.random.Generator) -> list[np.ndarray]:
    """Shuffled batches of similar-length reviews: much less padding, so much faster (most reviews are short).
    Shuffle, sort within chunks of 50 batches by length, cut into batches, shuffle the batch order."""
    perm = rng.permutation(len(lengths))
    batches = []
    for start in range(0, len(perm), bs * 50):
        chunk = perm[start:start + bs * 50]
        chunk = chunk[np.argsort(lengths[chunk], kind="stable")]
        batches.extend(chunk[i:i + bs] for i in range(0, len(chunk), bs))
    rng.shuffle(batches)
    return batches


def tune_neutral_weight(y: np.ndarray, proba: np.ndarray) -> tuple[float, float]:
    best_f1, best_w = max((f1_score(y, pick_labels(proba, w), average="macro"), float(w)) for w in NEUTRAL_WEIGHTS)
    return float(best_f1), best_w


def main() -> None:
    ap = argparse.ArgumentParser(description="Fine-tune WangchanBERTa for review sentiment")
    ap.add_argument("--csv", type=Path, required=True, help="data/sentiment_split.csv from scripts.export_sentiment_split")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--batch-size", type=int, default=None, help="default 32 on GPU, 16 on CPU")
    ap.add_argument("--max-length", type=int, default=DEFAULT_MAX_LENGTH)
    ap.add_argument("--max-train-per-class", type=int, default=None, help="cap training rows per class (faster on CPU)")
    ap.add_argument("--limit", type=int, default=None, help="smoke test: N rows per class per split")
    ap.add_argument("--device", default="auto", help="auto | cuda | cpu | mps")
    args = ap.parse_args()

    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

    torch.manual_seed(RANDOM_STATE)
    device = pick_device(args.device)
    bs = args.batch_size or (32 if device == "cuda" else 16)
    parts = load_split(args.csv, args.limit, args.max_train_per_class)
    texts = {s: [preprocess(t) for t in d["text"]] for s, d in parts.items()}
    ys = {s: d["label"].to_numpy() for s, d in parts.items()}
    print(f"device={device}  batch={bs}  " + "  ".join(f"{s}={len(v)}" for s, v in ys.items()), flush=True)
    if device == "cpu" and not args.limit:
        print("Note: training on CPU is slow (hours). A Colab GPU takes ~20-40 minutes.", flush=True)

    tok = AutoTokenizer.from_pretrained(BASE_MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(
        BASE_MODEL, num_labels=len(CLASSES),
        id2label=dict(enumerate(CLASSES)), label2id={c: i for i, c in enumerate(CLASSES)},
    ).to(device)

    # class weights = sklearn "balanced", like class_weight="balanced" in the TF-IDF model
    counts = np.bincount(ys["train"], minlength=len(CLASSES))
    weights = torch.tensor(len(ys["train"]) / (len(CLASSES) * np.maximum(counts, 1)), dtype=torch.float, device=device)
    loss_fn = torch.nn.CrossEntropyLoss(weight=weights)

    steps_per_epoch = math.ceil(len(ys["train"]) / bs)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    sched = get_linear_schedule_with_warmup(opt, int(0.06 * steps_per_epoch * args.epochs), steps_per_epoch * args.epochs)
    use_amp = device == "cuda"
    scaler = torch.amp.GradScaler("cuda") if use_amp else None
    rng = np.random.default_rng(RANDOM_STATE)

    args.out.mkdir(parents=True, exist_ok=True)
    train_lengths = np.array([len(t) for t in texts["train"]])
    best = {"f1": -1.0}
    t0 = time.time()
    for epoch in range(1, args.epochs + 1):
        model.train()
        running = 0.0
        for step, idx in enumerate(length_grouped_batches(train_lengths, bs, rng), 1):
            enc = tok([texts["train"][i] for i in idx], truncation=True, max_length=args.max_length,
                      padding=True, return_tensors="pt").to(device)
            labels = torch.tensor(ys["train"][idx], device=device)
            opt.zero_grad(set_to_none=True)
            with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=use_amp):
                loss = loss_fn(model(**enc).logits.float(), labels)
            if scaler:
                scaler.scale(loss).backward()
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(opt)
                scaler.update()
            else:
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
            sched.step()
            running += loss.item()
            if step % 50 == 0 or step == steps_per_epoch:
                print(f"epoch {epoch} step {step}/{steps_per_epoch} loss {running / step:.4f} "
                      f"({time.time() - t0:.0f}s)", flush=True)

        val_p = predict_proba(model, tok, texts["val"], device, args.max_length, bs * 2)
        val_f1, val_w = tune_neutral_weight(ys["val"], val_p)
        print(f"epoch {epoch}: validation F1 macro {val_f1:.4f} (neutral weight {val_w})", flush=True)
        if val_f1 > best["f1"]:  # keep the best epoch, chosen on validation only
            best = {"f1": val_f1, "w": val_w, "epoch": epoch}
            model.save_pretrained(args.out)
            tok.save_pretrained(args.out)

    model = AutoModelForSequenceClassification.from_pretrained(args.out).to(device)
    test_p = predict_proba(model, tok, texts["test"], device, args.max_length, bs * 2)
    test_pred = pick_labels(test_p, best["w"])
    counts_all = {c: int(sum((ys[s] == i).sum() for s in ys)) for i, c in enumerate(CLASSES)}
    metrics = {
        "model": f"WangchanBERTa ({BASE_MODEL}) fine-tuned, 3 classes, class-weighted, best of {args.epochs} epochs",
        "labeling": "Google reviews: rating>=4 positive, rating==3 neutral, rating<=2 negative",
        "classes": CLASSES,
        "n_labelled": int(sum(len(v) for v in ys.values())),
        "class_counts": counts_all,
        "split": {"train": len(ys["train"]), "validation": len(ys["val"]), "test": len(ys["test"])},
        "neutral_weight": best["w"],
        "best_epoch": best["epoch"],
        "validation_f1_macro": round(best["f1"], 4),
        "test": _scores(ys["test"], test_pred),
        "test_neutral_weight_1": _scores(ys["test"], pick_labels(test_p, 1.0)),
        "test_polarity_only": _polarity_scores(ys["test"], test_p),
        "confusion_matrix_test": {"labels": CLASSES, "matrix": confusion_matrix(ys["test"], test_pred, labels=[0, 1, 2]).tolist()},
    }
    meta = {
        "base_model": BASE_MODEL, "classes": CLASSES, "neutral_weight": best["w"], "max_length": args.max_length,
        "preprocess": PREPROCESS_VERSION, "device": device, "epochs": args.epochs, "lr": args.lr, "batch_size": bs,
        "max_train_per_class": args.max_train_per_class, "smoke_test": bool(args.limit),
        "trained_at": datetime.now(timezone.utc).isoformat(), "train_seconds": round(time.time() - t0),
        "metrics": metrics,
    }
    (args.out / META_FILE).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"test": metrics["test"], "test_polarity_only": metrics["test_polarity_only"],
                      "confusion": metrics["confusion_matrix_test"]["matrix"]}, ensure_ascii=False, indent=1))
    print(f"saved to {args.out}")


if __name__ == "__main__":
    main()
