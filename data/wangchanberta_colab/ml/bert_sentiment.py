"""WangchanBERTa review sentiment (3 classes: negative / neutral / positive).

The model is fine-tuned by scripts/train_wangchanberta.py (locally or on Google Colab with a GPU) on the
exact train / validation / test split of the TF-IDF model, and saved to ml/artifacts/wangchanberta_sentiment/.
scripts/build_ml then uses it to score every review when that folder exists; otherwise the TF-IDF model
does the job as before. The web API never loads this model: scores are computed once and stored in MongoDB.

torch / transformers / sentencepiece are optional dependencies (requirements-bert.txt), imported only here.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .sentiment import CLASSES, pick_labels

BASE_MODEL = "airesearch/wangchanberta-base-att-spm-uncased"
MODEL_DIRNAME = "wangchanberta_sentiment"
META_FILE = "chill_meta.json"
PREPROCESS_VERSION = "v1"
DEFAULT_MAX_LENGTH = 128

_SPACES = re.compile(r"\s+")


def preprocess(text: str | None) -> str:
    """Input for WangchanBERTa, after ml.text.clean_text: lower case, single spaces written as <_>
    (the space token WangchanBERTa was pre-trained with). Training and scoring both go through here."""
    t = _SPACES.sub(" ", (text or "").lower()).strip()
    return t.replace(" ", "<_>")


def dependencies_installed() -> bool:
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError:
        return False
    return True


def model_dir(artifacts_dir: Path) -> Path:
    return Path(artifacts_dir) / MODEL_DIRNAME


def is_available(artifacts_dir: Path) -> bool:
    """A fine-tuned model is on disk and the libraries to run it are installed."""
    d = model_dir(artifacts_dir)
    return (d / "config.json").exists() and (d / META_FILE).exists() and dependencies_installed()


def pick_device(requested: str = "auto") -> str:
    import torch

    if requested != "auto":
        return requested
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


@dataclass
class BertSentiment:
    """Same interface the pipeline uses for the TF-IDF model: proba() -> (n, 3), labels_from(proba)."""

    path: Path
    neutral_weight: float = 1.0
    max_length: int = DEFAULT_MAX_LENGTH
    meta: dict = field(default_factory=dict)
    device: str = "cpu"
    _tok: object = None
    _model: object = None
    _order: list[int] = field(default_factory=list)  # model output column -> CLASSES index

    @classmethod
    def load(cls, path: Path, device: str = "auto") -> "BertSentiment":
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        path = Path(path)
        meta = json.loads((path / META_FILE).read_text(encoding="utf-8"))
        if meta.get("preprocess") != PREPROCESS_VERSION:
            raise ValueError(f"{path} was trained with preprocessing {meta.get('preprocess')!r}, expected {PREPROCESS_VERSION!r}")
        dev = pick_device(device)
        tok = AutoTokenizer.from_pretrained(path)
        model = AutoModelForSequenceClassification.from_pretrained(path).to(dev).eval()
        id2label = {int(k): v for k, v in model.config.id2label.items()}
        order = [CLASSES.index(id2label[i]) for i in range(len(id2label))]
        return cls(path=path, neutral_weight=float(meta.get("neutral_weight", 1.0)),
                   max_length=int(meta.get("max_length", DEFAULT_MAX_LENGTH)), meta=meta, device=dev,
                   _tok=tok, _model=model, _order=order)

    def proba(self, cleaned, tokens=None, batch_size: int = 64) -> np.ndarray:
        """Class probabilities in CLASSES order. `tokens` is ignored (kept for the TF-IDF interface)."""
        import torch

        texts = [preprocess(t) for t in cleaned]
        out = np.zeros((len(texts), len(CLASSES)), dtype=np.float32)
        # sort by length so each batch pads to a similar size (much faster on CPU)
        order = np.argsort([len(t) for t in texts])
        with torch.inference_mode():
            for start in range(0, len(texts), batch_size):
                idx = order[start:start + batch_size]
                enc = self._tok([texts[i] for i in idx], truncation=True, max_length=self.max_length,
                                padding=True, return_tensors="pt").to(self.device)
                p = torch.softmax(self._model(**enc).logits.float(), dim=-1).cpu().numpy()
                out[idx[:, None], np.array(self._order)[None, :]] = p
        return out

    def predict_proba(self, cleaned, tokens=None) -> np.ndarray:
        return self.proba(cleaned, tokens)[:, CLASSES.index("positive")]

    def labels_from(self, proba: np.ndarray) -> np.ndarray:
        return pick_labels(proba, self.neutral_weight)

    @property
    def description(self) -> str:
        return f"WangchanBERTa ({BASE_MODEL}) fine-tuned for 3-class review sentiment"
