"""Clause-level aspect sentiment and the WangchanBERTa / TF-IDF scorer choice. No database, no torch needed."""
import numpy as np
import pytest

from ml import bert_sentiment, pipeline
from ml.aspects import aspect_clauses, split_clauses
from ml.sentiment import CLASSES, pick_labels


@pytest.mark.parametrize("text, clauses", [
    ("โรงแรมนี้วิวสวยมาก แต่ห้องน้ำไม่สะอาด", ["โรงแรมนี้วิวสวยมาก", "ห้องน้ำไม่สะอาด"]),
    ("อาหารอร่อย ส่วนพนักงานบริการช้า", ["อาหารอร่อย", "พนักงานบริการช้า"]),
    ("บรรยากาศดี แต่ว่าที่จอดรถน้อย ครับ", ["บรรยากาศดี", "ที่จอดรถน้อย ครับ"]),
    ("Great view but the room was dirty. Staff ok", ["Great view", "the room was dirty", "Staff ok"]),
    ("ดีค่ะ แต่ แพง", ["ดีค่ะ", "แพง"]),
    ("วิวสวย  ค่ะ", ["วิวสวย ค่ะ"]),  # a polite particle is not a clause of its own
    # "แต่" inside words is not a contrast
    ("ตกแต่งสวย แต่ละห้องกว้าง", ["ตกแต่งสวย แต่ละห้องกว้าง"]),
    ("แต่ก่อนคนน้อย", ["แต่ก่อนคนน้อย"]),
    ("ส่วนตัวชอบมาก", ["ส่วนตัวชอบมาก"]),
    ("", []),
])
def test_split_clauses(text, clauses):
    assert split_clauses(text) == clauses


def test_aspects_point_at_their_own_clause():
    clauses, where = aspect_clauses("โรงแรมนี้วิวสวยมาก แต่ห้องน้ำไม่สะอาด")
    assert where == {"view": [0], "cleanliness": [1], "toilet": [1]}


def _keyword_scorer():
    """Fake model: 'สวย'/'อร่อย' -> positive, 'ไม่สะอาด'/'สกปรก'/'ช้า' -> negative, anything else neutral."""
    calls = []

    def proba(texts):
        calls.append(list(texts))
        rows = []
        for t in texts:
            if "ไม่สะอาด" in t or "สกปรก" in t or "ช้า" in t:
                rows.append([0.9, 0.05, 0.05])
            elif "สวย" in t or "อร่อย" in t:
                rows.append([0.05, 0.05, 0.9])
            else:
                rows.append([0.1, 0.8, 0.1])
        return np.array(rows)

    return pipeline.Scorer("fake", proba, lambda p: pick_labels(p, 1.0)), calls


def test_mixed_review_gives_each_aspect_its_own_label():
    scorer, calls = _keyword_scorer()
    texts = ["โรงแรมนี้วิวสวยมาก แต่ห้องน้ำไม่สะอาด", "วิวสวยมาก", "ไม่มีหัวข้อที่รู้จัก"]
    labels, stats = pipeline.clause_aspect_labels(texts, ["neutral", "positive", "positive"], scorer)
    assert labels[0] == {"view": "positive", "cleanliness": "negative", "toilet": "negative"}
    assert labels[1] == {"view": "positive"}  # one clause: keeps the review label, no extra scoring
    assert labels[2] == {}
    assert len(calls) == 1 and len(calls[0]) == 2  # only the two clauses of the mixed review were scored
    assert stats["reviews_split_into_clauses"] == 1
    assert stats["aspect_labels_differing_from_review"] == 3


class _FakeTfidf:
    neutral_weight = 1.0

    def proba(self, clean, tokens):
        return np.tile([0.2, 0.3, 0.5], (len(clean), 1))

    def labels_from(self, proba):
        return pick_labels(proba, 1.0)


TFIDF_METRICS = {"model": "tfidf", "test": {"f1_macro": 0.59}, "split": {"train": 7, "validation": 1, "test": 2},
                 "baseline_stratified_random_test": {"f1_macro": 0.34}}


def test_tfidf_is_used_when_no_wangchanberta_model(tmp_path):
    scorer, m = pipeline.choose_scorer("auto", tmp_path, _FakeTfidf(), TFIDF_METRICS, lambda _: None)
    assert scorer.name.startswith("tfidf") and m["active_model"] == "tfidf"
    with pytest.raises(RuntimeError, match="no fine-tuned model"):
        pipeline.choose_scorer("wangchanberta", tmp_path, _FakeTfidf(), TFIDF_METRICS, lambda _: None)


class _FakeBert:
    device = "cpu"

    def __init__(self, smoke=False, split=None):
        self.meta = {"smoke_test": smoke, "base_model": bert_sentiment.BASE_MODEL,
                     "metrics": {"model": "WangchanBERTa", "test": {"f1_macro": 0.7}, "split": split or TFIDF_METRICS["split"],
                                 "neutral_weight": 1.2}}

    def proba(self, texts):
        return np.tile([0.1, 0.1, 0.8], (len(texts), 1))

    def labels_from(self, proba):
        return pick_labels(proba, 1.2)


def test_wangchanberta_is_used_when_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(bert_sentiment, "is_available", lambda _: True)
    monkeypatch.setattr(bert_sentiment.BertSentiment, "load", classmethod(lambda cls, p, device="auto": _FakeBert()))
    logs = []
    scorer, m = pipeline.choose_scorer("auto", tmp_path, _FakeTfidf(), TFIDF_METRICS, logs.append)
    assert scorer.name.startswith("wangchanberta") and m["active_model"] == "wangchanberta"
    assert m["test"]["f1_macro"] == 0.7 and m["tfidf_baseline"]["test"]["f1_macro"] == 0.59
    assert m["same_split_as_tfidf"] is True and m["baseline_stratified_random_test"]["f1_macro"] == 0.34
    assert CLASSES[int(scorer.labels_from(scorer.proba(["x"]))[0])] == "positive"
    # forcing TF-IDF still works with a model installed
    assert pipeline.choose_scorer("tfidf", tmp_path, _FakeTfidf(), TFIDF_METRICS, logs.append)[1]["active_model"] == "tfidf"


def test_smoke_test_model_is_not_used_automatically(tmp_path, monkeypatch):
    monkeypatch.setattr(bert_sentiment, "is_available", lambda _: True)
    monkeypatch.setattr(bert_sentiment.BertSentiment, "load", classmethod(lambda cls, p, device="auto": _FakeBert(smoke=True)))
    assert pipeline.choose_scorer("auto", tmp_path, _FakeTfidf(), TFIDF_METRICS, lambda _: None)[1]["active_model"] == "tfidf"
    assert pipeline.choose_scorer("wangchanberta", tmp_path, _FakeTfidf(), TFIDF_METRICS, lambda _: None)[1]["active_model"] == "wangchanberta"


def test_weaker_wangchanberta_is_not_used_automatically(tmp_path, monkeypatch):
    weak = _FakeBert()
    weak.meta["metrics"]["test"]["f1_macro"] = 0.586  # below TF-IDF's 0.59
    monkeypatch.setattr(bert_sentiment, "is_available", lambda _: True)
    monkeypatch.setattr(bert_sentiment.BertSentiment, "load", classmethod(lambda cls, p, device="auto": weak))
    logs = []
    scorer, m = pipeline.choose_scorer("auto", tmp_path, _FakeTfidf(), TFIDF_METRICS, logs.append)
    assert scorer.name.startswith("tfidf") and m["active_model"] == "tfidf"
    assert m["wangchanberta_not_used"]["test_f1_macro"] == 0.586 and any("does not beat" in s for s in logs)
    # forcing it still works
    assert pipeline.choose_scorer("wangchanberta", tmp_path, _FakeTfidf(), TFIDF_METRICS, logs.append)[1]["active_model"] == "wangchanberta"


def _write_hybrid(tmp_path, bert, **over):
    import json
    from ml.hybrid import HYBRID_FILE
    cfg = {"bert_weight": 0.4, "neutral_weight": 1.1, "tfidf_test_f1_macro": 0.59, "use": True,
           "bert_trained_at": bert.meta.get("trained_at"), "blend_test": {"f1_macro": 0.61},
           "blend_test_polarity_only": {"f1_macro": 0.84}, **over}
    (tmp_path / HYBRID_FILE).write_text(json.dumps(cfg), encoding="utf-8")


def test_hybrid_is_used_when_the_blend_beats_tfidf(tmp_path, monkeypatch):
    weak = _FakeBert()
    weak.meta["metrics"]["test"]["f1_macro"] = 0.586  # alone it is weaker than TF-IDF...
    monkeypatch.setattr(bert_sentiment, "is_available", lambda _: True)
    monkeypatch.setattr(bert_sentiment.BertSentiment, "load", classmethod(lambda cls, p, device="auto": weak))
    _write_hybrid(tmp_path, weak)
    scorer, m = pipeline.choose_scorer("auto", tmp_path, _FakeTfidf(), TFIDF_METRICS, lambda _: None)
    assert m["active_model"] == "hybrid" and m["test"]["f1_macro"] == 0.61 and m["bert_weight"] == 0.4
    # ...but blended: 0.6 * TF-IDF [0.2, 0.3, 0.5] + 0.4 * BERT [0.1, 0.1, 0.8]
    np.testing.assert_allclose(scorer.proba(["x"]), [[0.16, 0.22, 0.62]])
    assert m["tfidf_baseline"]["test"]["f1_macro"] == 0.59


@pytest.mark.parametrize("over", [{"use": False}, {"bert_weight": 0.0}, {"bert_trained_at": "older model"},
                                  {"tfidf_test_f1_macro": 0.5}])
def test_hybrid_is_skipped_when_it_does_not_help_or_is_stale(tmp_path, monkeypatch, over):
    weak = _FakeBert()
    weak.meta["metrics"]["test"]["f1_macro"] = 0.586
    monkeypatch.setattr(bert_sentiment, "is_available", lambda _: True)
    monkeypatch.setattr(bert_sentiment.BertSentiment, "load", classmethod(lambda cls, p, device="auto": weak))
    _write_hybrid(tmp_path, weak, **over)
    assert pipeline.choose_scorer("auto", tmp_path, _FakeTfidf(), TFIDF_METRICS, lambda _: None)[1]["active_model"] == "tfidf"


def test_tune_blend_prefers_tfidf_on_ties():
    from ml.hybrid import tune_blend
    y = np.array([0, 1, 2, 2])
    p = np.eye(3)[y] * 0.9 + 0.03
    assert tune_blend(y, p, p)[0] == 0.0  # BERT adds nothing -> weight 0


def test_capped_training_set_is_still_the_same_split(tmp_path, monkeypatch):
    monkeypatch.setattr(bert_sentiment, "is_available", lambda _: True)
    monkeypatch.setattr(bert_sentiment.BertSentiment, "load",
                        classmethod(lambda cls, p, device="auto": _FakeBert(split={"train": 3, "validation": 1, "test": 2})))
    assert pipeline.choose_scorer("auto", tmp_path, _FakeTfidf(), TFIDF_METRICS, lambda _: None)[1]["same_split_as_tfidf"] is True


def test_split_mismatch_is_flagged(tmp_path, monkeypatch):
    monkeypatch.setattr(bert_sentiment, "is_available", lambda _: True)
    monkeypatch.setattr(bert_sentiment.BertSentiment, "load",
                        classmethod(lambda cls, p, device="auto": _FakeBert(split={"train": 5, "validation": 1, "test": 1})))
    logs = []
    m = pipeline.choose_scorer("auto", tmp_path, _FakeTfidf(), TFIDF_METRICS, logs.append)[1]
    assert any("different data split" in s for s in logs)
    # auto mode does not use a model that may have seen TF-IDF's test reviews; forcing it still works
    assert m["active_model"] == "tfidf" and m["wangchanberta_not_used"]["same_split_as_tfidf"] is False
    forced = pipeline.choose_scorer("wangchanberta", tmp_path, _FakeTfidf(), TFIDF_METRICS, logs.append)[1]
    assert forced["active_model"] == "wangchanberta" and forced["same_split_as_tfidf"] is False


def test_preprocess_matches_wangchanberta_space_token():
    assert bert_sentiment.preprocess("  วิว สวย   มาก ") == "วิว<_>สวย<_>มาก"
    assert bert_sentiment.preprocess(None) == ""
