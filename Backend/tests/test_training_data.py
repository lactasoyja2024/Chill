"""Training from a prepared CSV with its own train / val / test split."""
import pandas as pd

from ml.sentiment import make_labels_3class, train_and_evaluate
from ml.text import tokenize
from ml.training_data import load_split_csv


def _csv(tmp_path):
    good = ["อาหารอร่อยมาก บริการดี", "วิวสวยมาก ประทับใจ", "สะอาด พนักงานน่ารัก"]
    bad = ["สกปรกมาก ไม่แนะนำ", "บริการแย่ รอนาน", "ห้องน้ำเหม็น แย่มาก"]
    mid = ["ก็โอเค ธรรมดา", "เฉยๆ ไม่มีอะไรพิเศษ", "พอใช้ได้"]
    rows = []
    for i in range(30):
        row = {"place_id": f"p{i}", "name": f"ที่ {i}"}
        for k, (texts, star) in enumerate([(good, 5), (bad, 1), (mid, 3)], 1):
            row[f"review_{k}"] = f"{texts[i % 3]} {i}"
            row[f"review_{k}_rating"] = star
            row[f"review_{k}_time"] = "2026-01-01"
            row[f"review_{k}_split"] = "train" if i < 20 else "val" if i < 25 else "test"
        for k in (4, 5):
            row[f"review_{k}"] = None
            row[f"review_{k}_rating"] = None
            row[f"review_{k}_time"] = None
            row[f"review_{k}_split"] = None
        rows.append(row)
    path = tmp_path / "places.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_wide_csv_becomes_one_row_per_review(tmp_path):
    df = load_split_csv(_csv(tmp_path))
    assert len(df) == 90 and set(df["split"]) == {"train", "val", "test"}
    assert df.groupby("split").size().to_dict() == {"train": 60, "val": 15, "test": 15}


def test_given_split_is_used_for_training_and_test(tmp_path):
    df = load_split_csv(_csv(tmp_path))
    df["tokens"] = df["clean"].map(lambda s: " ".join(tokenize(s)))
    _, m = train_and_evaluate(make_labels_3class(df))
    assert m["split"] == {"train": 60, "validation": 15, "test": 15}
    assert m["split_method"].startswith("given")
