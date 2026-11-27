"""Put the result of notebooks/train_models_colab.ipynb (colab_output.zip) where the web app's build expects it.

    wangchanberta_sentiment/        -> Backend/ml/artifacts/wangchanberta_sentiment/   (replaces the old model)
    sentiment_compare_proba.npz     -> data/   (WangchanBERTa scores of val + test, so the next step needs no BERT run)
    colab_results.json              -> Backend/ml/artifacts/colab_results.json        (all Colab scores, for slides)

Run from Backend/:  python -m scripts.install_colab_output path/to/colab_output.zip
Then:
    python -m scripts.export_sentiment_split --from-csv ../data/places_with_reviews_clean.csv
    python -m scripts.compare_sentiment_models      # re-tunes the TF-IDF + WangchanBERTa blend (minutes)
    python -m scripts.build_ml --train-csv ../data/places_with_reviews_clean.csv
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ARTIFACTS = BACKEND / "ml" / "artifacts"
DATA = BACKEND.parent / "data"
MODEL_DIRNAME = "wangchanberta_sentiment"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("zip", type=Path, help="colab_output.zip downloaded from the notebook")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with zipfile.ZipFile(args.zip) as z:
            z.extractall(tmp)
        model = tmp / MODEL_DIRNAME
        if not (model / "config.json").exists() or not (model / "chill_meta.json").exists():
            raise SystemExit(f"{args.zip} has no {MODEL_DIRNAME}/ with config.json and chill_meta.json")
        meta = json.loads((model / "chill_meta.json").read_text(encoding="utf-8"))
        if meta.get("smoke_test"):
            raise SystemExit("this zip is from a smoke test run (SMOKE in the notebook); train with the full data")
        dest = ARTIFACTS / MODEL_DIRNAME
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(model, dest)
        print(f"model -> {dest} (trained {meta.get('trained_at')} on {meta.get('device')}, "
              f"test F1 macro {meta['metrics']['test']['f1_macro']})")
        for name, target in (("sentiment_compare_proba.npz", DATA), ("colab_results.json", ARTIFACTS)):
            if (tmp / name).exists():
                shutil.copy2(tmp / name, target / name)
                print(f"{name} -> {target / name}")
    print("\nnext (from Backend/):\n"
          "  python -m scripts.export_sentiment_split --from-csv ../data/places_with_reviews_clean.csv\n"
          "  python -m scripts.compare_sentiment_models\n"
          "  python -m scripts.build_ml --train-csv ../data/places_with_reviews_clean.csv")


if __name__ == "__main__":
    main()
