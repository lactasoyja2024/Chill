# Chill with Me: โค้ดเทรนโมเดลสำหรับ Google Colab
# วิธีใช้: เปิด Colab > Runtime > Change runtime type > T4 GPU
# แล้วคัดลอกแต่ละบล็อกที่ขึ้นต้นด้วย "# %%" ไปวางทีละเซลล์ รันจากบนลงล่าง
# (หรืออัปโหลด notebooks/train_models_colab.ipynb ซึ่งมีโค้ดชุดเดียวกัน)

# # Chill with Me: เทรนโมเดลวิเคราะห์ความรู้สึกจากรีวิว (Google Colab)
#
# โค้ดทั้งหมดอยู่ในโน้ตบุ๊กนี้ ไม่ต้องใช้ไฟล์โค้ดอื่น ใช้แค่ไฟล์ข้อมูล `places_with_reviews_clean.csv`
#
# | ขั้น | ทำอะไร |
# |---|---|
# | 1-2 | เตรียมเครื่อง, อัปโหลดข้อมูล, ตั้งค่า |
# | 3 | ทำความสะอาดข้อความ + ตัดคำภาษาไทย |
# | 4 | โหลดข้อมูล, ติดป้าย, แบ่ง train / validation / test ตามเวลา |
# | 5 | ตัวชี้วัด + Baseline (สุ่มทาย) |
# | 6 | TF-IDF + Logistic Regression |
# | 7 | Fine-tune WangchanBERTa (GPU) |
# | 8 | Hybrid: ผสมความน่าจะเป็นของ 2 โมเดล |
# | 9 | เปรียบเทียบผล + Error analysis |
# | 10 | ความรู้สึกรายหัวข้อ (aspect) |
# | 11 | บันทึกโมเดล + ดาวน์โหลด |
#
# **กติกาการวัดผล:** ทุกค่าที่ต้องเลือก (น้ำหนักคลาสกลางๆ, epoch, สัดส่วนผสม) เลือกจากชุด **validation** เท่านั้น
# ชุด **test** ใช้วัดผลครั้งสุดท้ายครั้งเดียว
#
# **ก่อนเริ่ม:** Runtime → Change runtime type → **T4 GPU** แล้ว Runtime → Run all

# ## 1) เตรียมเครื่อง: เช็ก GPU และติดตั้งไลบรารี

# %% เซลล์ที่ 1
!nvidia-smi -L || echo "ไม่พบ GPU: Runtime > Change runtime type > T4 GPU"
!pip install -q pythainlp==5.4.0 sentencepiece

# ## 2) อัปโหลดข้อมูล + ตั้งค่า
# รันเซลล์นี้แล้วเลือกไฟล์ `places_with_reviews_clean.csv` (ราว 56 MB)

# %% เซลล์ที่ 2
import os, re, sys, json, math, time, zipfile
from pathlib import Path

CSV = Path("places_with_reviews_clean.csv")
if not CSV.exists():
    from google.colab import files
    uploaded = files.upload()                  # เลือก places_with_reviews_clean.csv
    CSV = Path(next(iter(uploaded)))
print("ไฟล์ข้อมูล:", CSV, f"({CSV.stat().st_size / 1e6:.1f} MB)")

# ---- ตั้งค่าการเทรน
EPOCHS = 3                 # จำนวนรอบเทรน WangchanBERTa
MAX_TRAIN_PER_CLASS = None # None = ใช้ train ทั้งหมด (GPU), ถ้าไม่มี GPU ใส่ 5000
BATCH_SIZE = 32
LR = 3e-5
MAX_LENGTH = 128           # ความยาวสูงสุด (token) ที่ WangchanBERTa อ่าน
RANDOM_STATE = 42
SMOKE = int(os.environ.get("CHILL_SMOKE", "0"))   # ทดสอบโค้ดเร็วๆ: จำนวนรีวิวต่อคลาสต่อชุด (0 = ข้อมูลจริง)
if SMOKE:
    EPOCHS, BATCH_SIZE = 1, 16
OUT = Path("colab_output")
OUT.mkdir(exist_ok=True)

# ## 3) ทำความสะอาดข้อความ + ตัดคำภาษาไทย
#
# `clean_text`
# - ตัวพิมพ์เล็ก, ลบ URL
# - ย่อตัวอักษรที่พิมพ์ซ้ำ ("มากกกกก" → "มากก")
# - ลบ "ๆ", เก็บเฉพาะไทย / อังกฤษ / ตัวเลข
#
# `tokenize`
# - ตัดคำด้วย PyThaiNLP (newmm) + พจนานุกรมเพิ่มเติมเรื่องท่องเที่ยว เช่น "ที่จอดรถ", "ห้องน้ำ", "ทะเลหมอก"
# - ตัดคำที่ไม่มีความหมาย (stopword) และตัวเลข

# %% เซลล์ที่ 3
from pythainlp.corpus import thai_words
from pythainlp.tokenize import word_tokenize
from pythainlp.util import dict_trie

_URL = re.compile(r"https?://\S+|www\.\S+")
_REPEAT = re.compile(r"(.)\1{2,}")            # "ดีมากกกกก" -> "ดีมากก"
_NON_TEXT = re.compile(r"[^฀-๿a-z0-9\s]")     # เก็บไทย อังกฤษ ตัวเลข
_WS = re.compile(r"\s+")

def clean_text(text):
    if not isinstance(text, str) or not text:
        return ""
    t = text.lower()
    t = _URL.sub(" ", t)
    t = _REPEAT.sub(r"\1\1", t)
    t = t.replace("ๆ", " ")
    t = _NON_TEXT.sub(" ", t)
    return _WS.sub(" ", t).strip()

# คำเพิ่มเติม: คำท่องเที่ยว + คำสำคัญของหมวดความสนใจบนเว็บ
EXTRA_WORDS = {
    "ที่จอดรถ", "ห้องน้ำ", "ทะเลหมอก", "จุดชมวิว", "ค่าเข้า", "คนเยอะ", "คาเฟ่", "ร้านกาแฟ", "น้ำตก", "ชายหาด",
    "ดำน้ำ", "ถ่ายรูป", "มุมถ่ายรูป", "ไหว้พระ", "โบราณสถาน", "เจ้าหน้าที่",
    "กางเต็นท์", "กาแฟ", "ขนม", "ขึ้นเขา", "ครอบครัว", "คลื่น", "ชาไทย", "ชุมชน", "ดอกไม้", "ดอย", "ต้นไม้",
    "ถ้ำ", "ทราย", "ทะเล", "ทุ่ง", "ท่าเรือ", "ธรรมชาติ", "นก", "นั่งชิล", "น้ำทะเล", "บึง", "ประวัติศาสตร์",
    "ปะการัง", "ป่า", "ผา", "พระ", "พระอาทิตย์ตก", "พิพิธภัณฑ์", "ฟาร์ม", "ภูเขา", "ยอดดอย", "ยอดเขา",
    "ริมทะเล", "ร่มรื่น", "ลำธาร", "วัฒนธรรม", "วัด", "ศาลเจ้า", "ศิลปะ", "สดชื่น", "สถาปัตยกรรม", "สวนน้ำ",
    "สวนสนุก", "สวนสัตว์", "หน้าผา", "หมอก", "หาด", "อากาศเย็น", "อุทยาน", "อ่าว", "เกาะ", "เครื่องดื่ม",
    "เครื่องเล่น", "เค้ก", "เจดีย์", "เดินป่า", "เด็ก", "เบเกอรี่", "แม่น้ำ", "โบสถ์", "ให้อาหารสัตว์",
}
TRIE = dict_trie(set(thai_words()) | EXTRA_WORDS)
STOPWORDS = {
    "ที่", "และ", "ก็", "มี", "เป็น", "ได้", "ไป", "มา", "ของ", "ให้", "แต่", "จะ", "กับ", "ใน", "นี้", "ว่า",
    "the", "a", "an", "and", "is", "it", "of", "to", "in", "for", "on", "was", "with", "are", "this",
}

def tokenize(text):
    """ข้อความที่ clean แล้ว -> list ของคำ"""
    if not text:
        return []
    toks = word_tokenize(text, custom_dict=TRIE, engine="newmm", keep_whitespace=False)
    return [w for w in (t.strip() for t in toks) if w and w not in STOPWORDS and not w.isdigit()]

example = "วิวสวยมากกกกก!!! แต่ห้องน้ำไม่ค่อยสะอาดเลยๆ https://example.com"
print("ต้นฉบับ :", example)
print("clean   :", clean_text(example))
print("tokens  :", tokenize(clean_text(example)))

# ## 4) โหลดข้อมูล ติดป้าย และแบ่งชุดข้อมูล
#
# - ไฟล์มี 1 แถวต่อสถานที่ และรีวิวสูงสุด 5 รีวิว (`review_1` ... `review_5`) พร้อมดาว เวลา และชุดข้อมูล (`review_k_split`)
# - แปลงเป็น 1 แถวต่อรีวิว, ทำความสะอาด, ลบรีวิวซ้ำในสถานที่เดียวกัน
# - ติดป้ายจากดาวที่ผู้รีวิวให้เอง: **≤2 ดาว = ลบ (0), 3 ดาว = กลางๆ (1), ≥4 ดาว = บวก (2)**
# - แบ่งตามเวลา: train ก่อน เม.ย. 2026, validation เม.ย.-มิ.ย. 2026, test ตั้งแต่ ก.ค. 2026
#   - เทรนจากรีวิวในอดีต แล้วทดสอบกับรีวิวที่เข้ามาทีหลัง ตรงกับการใช้งานจริง

# %% เซลล์ที่ 4
import numpy as np
import pandas as pd
try:
    display
except NameError:
    display = print

CLASSES = ["negative", "neutral", "positive"]
SPLIT_NAMES = {"train": "train", "val": "val", "valid": "val", "validation": "val", "test": "test"}

def load_reviews(path):
    """ไฟล์ 1 แถวต่อสถานที่ -> 1 แถวต่อรีวิว: place_id, text, rating_5, split, review_time, clean"""
    wide = pd.read_csv(path, low_memory=False)
    parts = []
    for k in range(1, 6):
        if f"review_{k}" not in wide.columns:
            continue
        part = wide[["place_id", f"review_{k}", f"review_{k}_rating", f"review_{k}_split"]].copy()
        part.columns = ["place_id", "text", "rating_5", "split"]
        part["review_time"] = wide.get(f"review_{k}_time")
        parts.append(part)
    df = pd.concat(parts, ignore_index=True)
    df = df[df["text"].notna() & df["rating_5"].notna()].copy()
    df["split"] = df["split"].astype(str).str.strip().str.lower().map(SPLIT_NAMES)
    df["clean"] = df["text"].astype(str).map(clean_text)
    df = df[df["clean"].str.len() >= 2].drop_duplicates(subset=["place_id", "clean"])   # ลบรีวิวซ้ำ
    return df.reset_index(drop=True)

raw = pd.read_csv(CSV, low_memory=False)
print(f"สถานที่ {len(raw):,} แห่ง, {raw.shape[1]} คอลัมน์")

data = load_reviews(CSV)
data["y"] = np.select([data["rating_5"] <= 2, data["rating_5"] >= 4], [0, 2], default=1)   # ติดป้ายจากดาว
data["row"] = np.arange(len(data))      # ลำดับเดิม ใช้ตอนส่งผลกลับไปที่เว็บ
if SMOKE:
    data = data.groupby(["split", "y"]).head(SMOKE).reset_index(drop=True)
print(f"รีวิวที่ติดป้ายได้ {len(data):,} รีวิว")

table = (data.groupby(["split", "y"]).size().unstack(fill_value=0)
         .rename(columns=dict(enumerate(CLASSES))).reindex(["train", "val", "test"]))
table["total"] = table.sum(axis=1)
display(table)
times = pd.to_datetime(data["review_time"], errors="coerce", utc=True)
display(times.groupby(data["split"]).agg(["min", "max"]).reindex(["train", "val", "test"]))

import matplotlib.pyplot as plt
share = table[CLASSES].div(table["total"], axis=0)
ax = share.plot(kind="bar", stacked=True, figsize=(6, 3.5), color=["#d9534f", "#f0ad4e", "#5cb85c"])
ax.set_title("Class share per split (imbalanced: mostly positive)")
ax.set_xlabel(""); plt.xticks(rotation=0); plt.tight_layout(); plt.show()

# %% เซลล์ที่ 5
t0 = time.time()
data["tokens"] = data["clean"].map(lambda s: " ".join(tokenize(s)))
print(f"ตัดคำ {len(data):,} รีวิว ใช้เวลา {time.time() - t0:.0f} วินาที")

train, val, test = (data[data["split"] == s].reset_index(drop=True) for s in ("train", "val", "test"))
y_train, y_val, y_test = (d["y"].to_numpy() for d in (train, val, test))
print(f"train {len(train):,} | validation {len(val):,} | test {len(test):,}")

# ## 5) ตัวชี้วัด และ Baseline
#
# - **F1 macro** (ตัวชี้วัดหลัก): เฉลี่ย F1 ของ 3 คลาสเท่าๆ กัน
#   - ข้อมูลเป็นบวกเกือบ 90% ถ้าดู accuracy อย่างเดียว ทายว่าบวกทุกรีวิวก็ได้คะแนนสูงแล้ว
# - ดูประกอบ: F1 แยกคลาส, Accuracy, F1 บวก vs ลบอย่างเดียว (ตัด 3 ดาวออก), Confusion matrix
# - **น้ำหนักคลาสกลางๆ:** คูณความน่าจะเป็นของคลาสกลางๆ ก่อนเลือกคลาสที่สูงสุด
#   - ลองค่า 0.5-2.5 เลือกค่าที่ดีที่สุดบน validation
# - **คะแนนความรู้สึก 0-1** ที่เว็บใช้จัดอันดับ = P(บวก) + 0.5 × P(กลางๆ)
# - **Baseline:** สุ่มทายตามสัดส่วนคลาสของชุด train โมเดลต้องชนะค่านี้

# %% เซลล์ที่ 6
from sklearn.dummy import DummyClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score

NEUTRAL_WEIGHTS = np.round(np.arange(0.5, 2.51, 0.1), 2)

def pick_labels(proba, neutral_weight):
    return np.argmax(proba * np.array([1.0, neutral_weight, 1.0]), axis=1)

def positivity(proba):
    return proba[:, 2] + 0.5 * proba[:, 1]

def scores(y_true, y_pred):
    pos = max(int(np.max(y_true)), int(np.max(y_pred)), 1)
    one = lambda fn, label: round(float(fn(y_true, y_pred, labels=[label], average="macro", zero_division=0)), 4)
    out = {"f1_macro": round(float(f1_score(y_true, y_pred, average="macro")), 4),
           "f1_positive": one(f1_score, pos), "f1_negative": one(f1_score, 0),
           "precision_negative": one(precision_score, 0), "recall_negative": one(recall_score, 0),
           "accuracy": round(float(accuracy_score(y_true, y_pred)), 4)}
    if pos == 2:
        out["f1_neutral"] = one(f1_score, 1)
        out["recall_neutral"] = one(recall_score, 1)
    return out

def polarity_scores(y_true, proba):
    """เทียบกับงานแบบ 2 คลาส: ตัด 3 ดาวออก ทายว่าบวกถ้าคะแนน >= 0.5"""
    keep = y_true != 1
    return scores((y_true[keep] == 2).astype(int), (positivity(proba[keep]) >= 0.5).astype(int))

def tune_neutral_weight(y, p):
    """(F1 macro บน validation, น้ำหนักคลาสกลางๆ ที่ดีที่สุด)"""
    return max((f1_score(y, pick_labels(p, w), average="macro"), float(w)) for w in NEUTRAL_WEIGHTS)

results, test_proba = {}, {}

def report(name, p_test, neutral_weight, extra=None):
    pred = pick_labels(p_test, neutral_weight)
    results[name] = {"neutral_weight": neutral_weight, "test": scores(y_test, pred),
                     "test_polarity_only": polarity_scores(y_test, p_test),
                     "confusion_matrix_test": confusion_matrix(y_test, pred, labels=[0, 1, 2]).tolist(), **(extra or {})}
    test_proba[name] = p_test
    t = results[name]["test"]
    print(f"{name}: F1 macro {t['f1_macro']} | accuracy {t['accuracy']} | F1 บวก {t['f1_positive']} "
          f"กลางๆ {t['f1_neutral']} ลบ {t['f1_negative']} | บวก vs ลบ {results[name]['test_polarity_only']['f1_macro']}")
    return pred

baseline = DummyClassifier(strategy="stratified", random_state=RANDOM_STATE).fit(np.zeros((len(y_train), 1)), y_train)
results["baseline"] = {"test": scores(y_test, baseline.predict(np.zeros((len(y_test), 1))))}
print("baseline (สุ่มทาย): F1 macro", results["baseline"]["test"]["f1_macro"])

# ## 6) TF-IDF + Logistic Regression
#
# Feature 3 ชุดต่อกัน:
# 1. คำเดี่ยว (unigram) จากการตัดคำ
# 2. คำคู่ (bigram) เช่น "ไม่ สะอาด" จับคำปฏิเสธได้
# 3. ตัวอักษรต่อเนื่อง 2-4 ตัว (char n-gram) ทนต่อการตัดคำผิดและการสะกดผิด
#
# ตัวจำแนก: `LogisticRegression(C=4, class_weight="balanced")`
# - `balanced` ให้น้ำหนักคลาสที่มีตัวอย่างน้อย (ลบ, กลางๆ) มากขึ้น

# %% เซลล์ที่ 7
import scipy.sparse as sp
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

def split_tokens(s):
    return s.split()

class TfidfSentiment:
    def __init__(self):
        self.word_vec = TfidfVectorizer(analyzer=split_tokens, min_df=2, sublinear_tf=True)
        self.word_bigram_vec = TfidfVectorizer(tokenizer=split_tokens, token_pattern=None, lowercase=False,
                                               ngram_range=(2, 2), min_df=3, sublinear_tf=True)
        self.char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=3, sublinear_tf=True,
                                        max_features=300_000)
        self.clf = LogisticRegression(max_iter=3000, class_weight="balanced", C=4.0)

    def features(self, cleaned, tokens, fit=False):
        vecs = [(self.word_vec, tokens), (self.word_bigram_vec, tokens), (self.char_vec, cleaned)]
        parts = [v.fit_transform(x) if fit else v.transform(x) for v, x in vecs]
        return sp.hstack(parts).tocsr()

    def fit(self, cleaned, tokens, y):
        self.clf.fit(self.features(cleaned, tokens, fit=True), y)
        return self

    def proba(self, cleaned, tokens):
        """ความน่าจะเป็น 3 คลาส: [ลบ, กลางๆ, บวก]"""
        return self.clf.predict_proba(self.features(cleaned, tokens))

    def top_terms(self, k=15):
        """คำที่ชี้ว่าบวก / ลบมากที่สุด (สัมประสิทธิ์ของคลาสบวก - คลาสลบ)"""
        n = len(self.word_vec.vocabulary_) + len(self.word_bigram_vec.vocabulary_)
        coefs = (self.clf.coef_[-1] - self.clf.coef_[0])[:n]
        names = np.concatenate([self.word_vec.get_feature_names_out(), self.word_bigram_vec.get_feature_names_out()])
        order = np.argsort(coefs)
        return {"positive": [str(names[i]) for i in order[::-1][:k]], "negative": [str(names[i]) for i in order[:k]]}

t0 = time.time()
tfidf = TfidfSentiment().fit(train["clean"], train["tokens"], y_train)     # เทรนบน train เท่านั้น
n_features = sum(len(v.vocabulary_) for v in (tfidf.word_vec, tfidf.word_bigram_vec, tfidf.char_vec))
print(f"เทรนเสร็จใน {time.time() - t0:.0f} วินาที, จำนวน feature {n_features:,}")

p_val_tfidf = tfidf.proba(val["clean"], val["tokens"])
p_test_tfidf = tfidf.proba(test["clean"], test["tokens"])
val_f1, nw_tfidf = tune_neutral_weight(y_val, p_val_tfidf)
print(f"validation F1 macro {val_f1:.4f}, น้ำหนักคลาสกลางๆ {nw_tfidf}")
_ = report("tfidf", p_test_tfidf, nw_tfidf, {"validation_f1_macro": round(val_f1, 4), "feature_count": n_features})

terms = tfidf.top_terms(15)
display(pd.DataFrame({"คำที่ชี้ว่าบวก": terms["positive"], "คำที่ชี้ว่าลบ": terms["negative"]}))

# ## 7) Fine-tune WangchanBERTa
#
# - โมเดลตั้งต้น `airesearch/wangchanberta-base-att-spm-uncased`
#   - RoBERTa ที่ฝึกด้วยข้อความภาษาไทย อ่านทั้งประโยค เข้าใจบริบทและลำดับคำ
# - เพิ่มหัวจำแนก 3 คลาส แล้วเทรนต่อด้วยรีวิวของเรา
# - Loss: CrossEntropy ถ่วงน้ำหนักคลาสแบบ balanced (แบบเดียวกับ TF-IDF)
# - ตัวปรับค่า: AdamW lr 3e-5, warmup 6%, gradient clipping 1.0, mixed precision (fp16) บน GPU
# - จัด batch ให้รีวิวความยาวใกล้กันอยู่ด้วยกัน ลดการเติม padding จึงเทรนเร็วขึ้น
# - ทุก epoch วัดบน validation แล้วเก็บ epoch ที่ดีที่สุด

# %% เซลล์ที่ 8
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

BASE_MODEL = "airesearch/wangchanberta-base-att-spm-uncased"

def preprocess(text):
    """input ของ WangchanBERTa: ช่องว่างเขียนเป็น <_> ตามที่โมเดลถูกฝึกมา"""
    return re.sub(r"\s+", " ", (text or "").lower()).strip().replace(" ", "<_>")

torch.manual_seed(RANDOM_STATE)
device = "cuda" if torch.cuda.is_available() else "cpu"
bert_train = train
if MAX_TRAIN_PER_CLASS:
    bert_train = (train.sample(frac=1.0, random_state=RANDOM_STATE)
                  .groupby("y").head(MAX_TRAIN_PER_CLASS).reset_index(drop=True))
texts = {"train": [preprocess(t) for t in bert_train["clean"]],
         "val": [preprocess(t) for t in val["clean"]],
         "test": [preprocess(t) for t in test["clean"]]}
ys = {"train": bert_train["y"].to_numpy(), "val": y_val, "test": y_test}
print(f"device = {device}, train {len(ys['train']):,} รีวิว (ลบ/กลางๆ/บวก = {np.bincount(ys['train'], minlength=3)})")
print("ตัวอย่าง input:", texts["train"][0][:80])

tok = AutoTokenizer.from_pretrained(BASE_MODEL)
bert = AutoModelForSequenceClassification.from_pretrained(
    BASE_MODEL, num_labels=3, id2label=dict(enumerate(CLASSES)), label2id={c: i for i, c in enumerate(CLASSES)},
).to(device)

def length_grouped_batches(lengths, bs, rng):
    """สุ่มลำดับ แล้วเรียงตามความยาวทีละก้อน (50 batch) ตัดเป็น batch แล้วสุ่มลำดับ batch อีกครั้ง"""
    perm = rng.permutation(len(lengths))
    batches = []
    for start in range(0, len(perm), bs * 50):
        chunk = perm[start:start + bs * 50]
        chunk = chunk[np.argsort(lengths[chunk], kind="stable")]
        batches.extend(chunk[i:i + bs] for i in range(0, len(chunk), bs))
    rng.shuffle(batches)
    return batches

def predict_proba(model, texts_, batch_size=128):
    order = np.argsort([len(t) for t in texts_])
    out = np.zeros((len(texts_), 3), dtype=np.float32)
    model.eval()
    with torch.inference_mode():
        for start in range(0, len(texts_), batch_size):
            idx = order[start:start + batch_size]
            enc = tok([texts_[i] for i in idx], truncation=True, max_length=MAX_LENGTH, padding=True,
                      return_tensors="pt").to(device)
            out[idx] = torch.softmax(model(**enc).logits.float(), dim=-1).cpu().numpy()
    return out

# %% เซลล์ที่ 9
counts = np.bincount(ys["train"], minlength=3)
class_weights = torch.tensor(len(ys["train"]) / (3 * np.maximum(counts, 1)), dtype=torch.float, device=device)
loss_fn = torch.nn.CrossEntropyLoss(weight=class_weights)
print("class weights (ลบ, กลางๆ, บวก):", class_weights.cpu().numpy().round(2))

steps_per_epoch = math.ceil(len(ys["train"]) / BATCH_SIZE)
opt = torch.optim.AdamW(bert.parameters(), lr=LR, weight_decay=0.01)
sched = get_linear_schedule_with_warmup(opt, int(0.06 * steps_per_epoch * EPOCHS), steps_per_epoch * EPOCHS)
use_amp = device == "cuda"
scaler = torch.amp.GradScaler("cuda") if use_amp else None
rng = np.random.default_rng(RANDOM_STATE)
model_dir = OUT / "wangchanberta_sentiment"
lengths = np.array([len(t) for t in texts["train"]])

history, best = [], {"f1": -1.0}
t0 = time.time()
for epoch in range(1, EPOCHS + 1):
    bert.train()
    running = 0.0
    for step, idx in enumerate(length_grouped_batches(lengths, BATCH_SIZE, rng), 1):
        enc = tok([texts["train"][i] for i in idx], truncation=True, max_length=MAX_LENGTH,
                  padding=True, return_tensors="pt").to(device)
        labels = torch.tensor(ys["train"][idx], device=device)
        opt.zero_grad(set_to_none=True)
        with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=use_amp):
            loss = loss_fn(bert(**enc).logits.float(), labels)
        if scaler:
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(bert.parameters(), 1.0)
            scaler.step(opt)
            scaler.update()
        else:
            loss.backward()
            torch.nn.utils.clip_grad_norm_(bert.parameters(), 1.0)
            opt.step()
        sched.step()
        running += loss.item()
        if step % 200 == 0 or step == steps_per_epoch:
            print(f"epoch {epoch} step {step}/{steps_per_epoch} loss {running / step:.4f} ({time.time() - t0:.0f}s)")

    p_val = predict_proba(bert, texts["val"])
    val_f1, val_w = tune_neutral_weight(ys["val"], p_val)
    history.append({"epoch": epoch, "train_loss": round(running / step, 4), "val_f1_macro": round(val_f1, 4),
                    "neutral_weight": val_w})
    print(f"==> epoch {epoch}: train loss {running / step:.4f}, validation F1 macro {val_f1:.4f} (น้ำหนักกลางๆ {val_w})")
    if val_f1 > best["f1"]:                       # เก็บ epoch ที่ดีที่สุดบน validation
        best = {"f1": val_f1, "w": val_w, "epoch": epoch}
        bert.save_pretrained(model_dir)
        tok.save_pretrained(model_dir)
train_seconds = round(time.time() - t0)
print(f"\nเลือก epoch {best['epoch']} (validation F1 macro {best['f1']:.4f}), เทรน {train_seconds / 60:.1f} นาที")

# %% เซลล์ที่ 10
hist = pd.DataFrame(history)
fig, ax = plt.subplots(1, 2, figsize=(9, 3))
ax[0].plot(hist["epoch"], hist["train_loss"], marker="o"); ax[0].set_title("train loss"); ax[0].set_xlabel("epoch")
ax[1].plot(hist["epoch"], hist["val_f1_macro"], marker="o", color="green"); ax[1].set_title("validation F1 macro")
ax[1].set_xlabel("epoch"); plt.tight_layout(); plt.show()

bert = AutoModelForSequenceClassification.from_pretrained(model_dir).to(device)   # โหลด epoch ที่ดีที่สุด
p_val_bert = predict_proba(bert, texts["val"])
p_test_bert = predict_proba(bert, texts["test"])
_ = report("wangchanberta", p_test_bert, best["w"],
           {"validation_f1_macro": round(best["f1"], 4), "best_epoch": best["epoch"], "history": history})

# ## 8) Hybrid: ผสม TF-IDF กับ WangchanBERTa
#
# `p = (1 - w) × p_TF-IDF + w × p_WangchanBERTa`
#
# - ลอง w = 0.0, 0.1, ..., 1.0 คู่กับน้ำหนักคลาสกลางๆ ทุกค่า เลือกคู่ที่ F1 macro บน **validation** สูงสุด
# - ถ้าเสมอกัน เลือก w ที่น้อยกว่า: ใช้ WangchanBERTa เท่าที่ช่วยจริงเท่านั้น
# - แนวคิด: TF-IDF มั่นใจสูงกับรีวิวบวกที่ชัดเจน, WangchanBERTa จับรีวิวลบและกลางๆ ที่ต้องอ่านบริบทได้ดีกว่า

# %% เซลล์ที่ 11
BERT_WEIGHTS = np.round(np.arange(0.0, 1.0001, 0.1), 2)

def blend(p_tfidf, p_bert, w):
    return (1.0 - w) * p_tfidf + w * p_bert

def tune_blend(y, p_tfidf, p_bert):
    best_ = max((f1_score(y, pick_labels(blend(p_tfidf, p_bert, w), nw), average="macro"), -float(w), float(nw))
                for w in BERT_WEIGHTS for nw in NEUTRAL_WEIGHTS)
    return -best_[1], best_[2]

w_bert, nw_hybrid = tune_blend(y_val, p_val_tfidf, p_val_bert)
print(f"สัดส่วนที่เลือก: TF-IDF {1 - w_bert:.0%} + WangchanBERTa {w_bert:.0%}, น้ำหนักคลาสกลางๆ {nw_hybrid}")
hybrid_pred = report("hybrid", blend(p_test_tfidf, p_test_bert, w_bert), nw_hybrid, {"bert_weight": w_bert})

# ## 9) เปรียบเทียบผล (ชุด test) และ Error analysis

# %% เซลล์ที่ 12
LENGTHS = [(0, 40, "short <40"), (40, 150, "medium 40-149"), (150, 10**9, "long 150+")]
test_len = test["clean"].str.len().to_numpy()
rows = []
for name in ["baseline", "tfidf", "wangchanberta", "hybrid"]:
    r = results[name]; t = r["test"]
    row = {"model": name, "F1 macro": t["f1_macro"], "accuracy": t["accuracy"], "F1 positive": t["f1_positive"],
           "F1 neutral": t["f1_neutral"], "F1 negative": t["f1_negative"],
           "pos vs neg F1": r.get("test_polarity_only", {}).get("f1_macro")}
    if name in test_proba:
        pred = pick_labels(test_proba[name], r["neutral_weight"])
        by_len = {}
        for lo, hi, label in LENGTHS:
            m = (test_len >= lo) & (test_len < hi)
            by_len[label] = round(float(f1_score(y_test[m], pred[m], average="macro")), 4) if m.any() else None
        r["by_length_f1_macro"] = by_len
        row.update(by_len)
    rows.append(row)
comparison = pd.DataFrame(rows).set_index("model")
display(comparison)

comparison["F1 macro"].plot(kind="barh", figsize=(6, 2.8), color=["#aaa", "#5b8def", "#f0ad4e", "#2e7d32"])
plt.title("Test F1 macro"); plt.xlim(0, 1); plt.tight_layout(); plt.show()

# %% เซลล์ที่ 13
fig, axes = plt.subplots(1, 3, figsize=(13, 3.8))
for ax, name in zip(axes, ["tfidf", "wangchanberta", "hybrid"]):
    cm = np.array(results[name]["confusion_matrix_test"])
    ax.imshow(cm / cm.sum(axis=1, keepdims=True), cmap="Greens", vmin=0, vmax=1)
    for i in range(3):
        for j in range(3):
            ax.text(j, i, f"{cm[i, j]:,}\n{cm[i, j] / cm[i].sum():.0%}", ha="center", va="center", fontsize=9)
    ax.set_xticks(range(3), CLASSES); ax.set_yticks(range(3), CLASSES)
    ax.set_xlabel("predicted"); ax.set_ylabel("true"); ax.set_title(name)
plt.tight_layout(); plt.show()

# %% เซลล์ที่ 14
# ตัวอย่างรีวิวที่ Hybrid ทายผิด: ใช้อธิบายสาเหตุใน Error analysis
def show_errors(true, pred, n=5):
    m = (y_test == true) & (hybrid_pred == pred)
    print(f"\nจริง {CLASSES[true]} -> ทายว่า {CLASSES[pred]}: {m.sum():,} รีวิว")
    for _, r in test[m].head(n).iterrows():
        print(f"  [{int(r['rating_5'])} ดาว] {str(r['text'])[:150]}")

show_errors(1, 2)   # 3 ดาว ทายว่าบวก
show_errors(2, 1)   # 4-5 ดาว ทายว่ากลางๆ
show_errors(0, 2)   # 1-2 ดาว ทายว่าบวก
show_errors(2, 0)   # 4-5 ดาว ทายว่าลบ

# ## 10) ความรู้สึกรายหัวข้อ (aspect)
#
# รีวิวเดียวมักชมเรื่องหนึ่งแต่ติอีกเรื่อง เช่น "วิวสวย แต่ห้องน้ำสกปรก"
# 1. แยกประโยคที่คำเชื่อมขัดแย้ง ("แต่", "ทว่า", "but" แต่ไม่แยกที่ "ตกแต่ง", "แต่ละ") และที่จบประโยค
# 2. หาหัวข้อด้วยคำสำคัญ (วิว, ห้องน้ำ, ที่จอดรถ, ราคา ...)
# 3. แต่ละหัวข้อใช้ความรู้สึกของประโยคที่พูดถึงหัวข้อนั้น ไม่ใช่ของทั้งรีวิว

# %% เซลล์ที่ 15
ASPECTS = {
    "view": ["วิว", "ทิวทัศน์", "view", "scenery"], "atmosphere": ["บรรยากาศ", "ร่มรื่น", "สงบ", "เงียบ", "atmosphere"],
    "cleanliness": ["สะอาด", "สกปรก", "ขยะ", "clean", "dirty"], "toilet": ["ห้องน้ำ", "ห้องสุขา", "toilet"],
    "parking": ["ที่จอดรถ", "จอดรถ", "parking"], "access": ["การเดินทาง", "เดินทาง", "ทางเข้า", "ถนน", "หาง่าย", "หายาก"],
    "price": ["ราคา", "ค่าเข้า", "ค่าบริการ", "แพง", "ราคาถูก", "ฟรี", "price"],
    "food": ["อาหาร", "อร่อย", "ร้านอาหาร", "กาแฟ", "food"], "service": ["พนักงาน", "เจ้าหน้าที่", "บริการ", "staff"],
    "crowd": ["คนเยอะ", "คนน้อย", "แออัด", "คิว", "crowded"], "photo": ["ถ่ายรูป", "มุมถ่ายรูป", "photo"],
    "room": ["ห้องพัก", "เตียง", "ที่นอน", "room"],
}
CONTRAST = re.compile(
    r"แต่ว่า|แต่(?!ง|ละ|ก่อน|เดิม|เช้า|เนิ่น)|ทว่า|อย่างไรก็ตาม|อย่างไรก็ดี"
    r"|\s+ส่วน(?=\s|[ก-๙])(?!ตัว|ลด|ผสม|ใหญ่|หนึ่ง|มาก|น้อย|สูง|กลาง|ประกอบ|บุคคล|รวม)"
    r"|\bbut\b|\bhowever\b|\balthough\b|\bthough\b")
SENTENCE_BREAK = re.compile(r"[\n\r]+|[.!?](?:\s+|$)|\s{2,}")
FILLER = re.compile(r"^(?:ค่ะ|คะ|ครับ|คับ|จ้า|จ้ะ|นะ|นะคะ|นะครับ|ด้วย|เลย|มาก|ok|okay|\W+)$")

def split_clauses(text):
    parts = [p for s in SENTENCE_BREAK.split(text) for p in CONTRAST.split(s)]
    out = []
    for p in (p.strip(" ,;:-") for p in parts):
        if not p:
            continue
        if out and (len(p) < 2 or FILLER.match(p.lower())):
            out[-1] = f"{out[-1]} {p}"          # คำลงท้ายไม่มีความหมายในตัว รวมกับประโยคก่อนหน้า
        else:
            out.append(p)
    return out

def hybrid_proba(cleaned):
    s = pd.Series(cleaned)
    p_t = tfidf.proba(s, s.map(lambda x: " ".join(tokenize(x))))
    p_b = predict_proba(bert, [preprocess(x) for x in cleaned])
    return blend(p_t, p_b, w_bert)

for review in ["วิวสวยมาก บรรยากาศดี แต่ห้องน้ำสกปรกและที่จอดรถน้อย",
               "อาหารอร่อย ราคาไม่แพง พนักงานบริการดี"]:
    clauses = split_clauses(review)
    labels = pick_labels(hybrid_proba([clean_text(c) for c in clauses]), nw_hybrid)
    print(review)
    for i, clause in enumerate(clauses):
        found = [k for k, words in ASPECTS.items() if any(w in clause.lower() for w in words)]
        print(f"  ประโยค: {clause} -> {CLASSES[int(labels[i])]} | หัวข้อ: {', '.join(found) or '-'}")

# ## 11) บันทึกโมเดลและดาวน์โหลด
#
# ได้ไฟล์ `colab_output.zip` ประกอบด้วย
# - `wangchanberta_sentiment/`: โมเดล WangchanBERTa ที่เทรนแล้ว + `chill_meta.json` (ค่าที่เลือกและผลวัด)
# - `sentiment_compare_proba.npz`: ความน่าจะเป็นของ WangchanBERTa บนชุด validation + test
#   - บนเครื่องเราไม่ต้องรัน BERT ซ้ำตอนจูนสัดส่วนผสม
# - `colab_results.json`: ผลทุกโมเดล ใช้ทำสไลด์
#
# ไฟล์ใหญ่ราว 400 MB ถ้าดาวน์โหลดช้าหรือค้าง ให้คัดลอกเข้า Google Drive แทน:
# ```python
# from google.colab import drive; drive.mount("/content/drive")
# import shutil; shutil.copy("colab_output.zip", "/content/drive/MyDrive/")
# ```

# %% เซลล์ที่ 16
from datetime import datetime, timezone
trained_at = datetime.now(timezone.utc).isoformat()
counts_all = {c: int((data["y"] == i).sum()) for i, c in enumerate(CLASSES)}
bert_metrics = {
    "model": f"WangchanBERTa ({BASE_MODEL}) fine-tuned on Colab, 3 classes, class-weighted, best of {EPOCHS} epochs",
    "labeling": "Google reviews: rating>=4 positive, rating==3 neutral, rating<=2 negative",
    "classes": CLASSES, "n_labelled": int(len(data)), "class_counts": counts_all,
    "split": {"train": int(len(ys["train"])), "validation": int(len(y_val)), "test": int(len(y_test))},
    "neutral_weight": best["w"], "best_epoch": best["epoch"], "validation_f1_macro": round(best["f1"], 4),
    "test": results["wangchanberta"]["test"],
    "test_neutral_weight_1": scores(y_test, pick_labels(p_test_bert, 1.0)),
    "test_polarity_only": results["wangchanberta"]["test_polarity_only"],
    "confusion_matrix_test": {"labels": CLASSES, "matrix": results["wangchanberta"]["confusion_matrix_test"]},
}
meta = {"base_model": BASE_MODEL, "classes": CLASSES, "neutral_weight": best["w"], "max_length": MAX_LENGTH,
        "preprocess": "v1", "device": device, "epochs": EPOCHS, "lr": LR, "batch_size": BATCH_SIZE,
        "max_train_per_class": MAX_TRAIN_PER_CLASS, "smoke_test": bool(SMOKE), "trained_at": trained_at,
        "train_seconds": train_seconds, "trained_on": "google colab", "metrics": bert_metrics}
(model_dir / "chill_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

# ผล WangchanBERTa บน val + test เรียงตามลำดับเดียวกับ data/sentiment_split.csv บนเครื่อง
if not SMOKE:
    p_all = np.zeros((len(data), 3), dtype=np.float32)
    p_all[val["row"].to_numpy()] = p_val_bert
    p_all[test["row"].to_numpy()] = p_test_bert
    keep = data["split"].isin(["val", "test"]).to_numpy()
    np.savez(OUT / "sentiment_compare_proba.npz", bert=p_all[keep], trained_at=np.array(trained_at))

summary = {"trained_at": trained_at, "device": device, "split_counts": table.to_dict(orient="index"),
           "hybrid": {"bert_weight": w_bert, "neutral_weight": nw_hybrid},
           "indicative_terms": terms, "models": results}
(OUT / "colab_results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

archive = Path("colab_output.zip")
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
    for f in OUT.rglob("*"):
        if f.is_file():
            z.write(f, f.relative_to(OUT))
print(f"{archive} {archive.stat().st_size / 1e6:.0f} MB")
try:
    from google.colab import files
    files.download(str(archive))
except ImportError:
    pass

# ## 12) เอาโมเดลกลับไปใช้กับเว็บ (ทำบนเครื่องตัวเอง ในโฟลเดอร์ `Backend`)
#
# ```
# python -m scripts.install_colab_output path\to\colab_output.zip
# python -m scripts.export_sentiment_split --from-csv ../data/places_with_reviews_clean.csv
# python -m scripts.compare_sentiment_models
# python -m scripts.build_ml --train-csv ../data/places_with_reviews_clean.csv
# ```
# 1. วางโมเดลไว้ที่ `ml/artifacts/wangchanberta_sentiment/`
# 2. สร้างไฟล์แบ่งชุดข้อมูลให้ตรงกับ Colab
# 3. จูนสัดส่วนผสมกับ TF-IDF บนเครื่อง (ใช้ผล BERT จาก Colab จึงเร็ว)
# 4. ให้คะแนนรีวิวทุกอันและสร้างข้อมูลสำหรับเว็บ แล้วรีสตาร์ท backend
