# เตรียมพรีเซนต์โปรเจกต์ Chill with Me (ตอบคำถามลงโค้ด)

เอกสารนี้ใช้เปิดคู่กับโค้ดตอนอาจารย์ถาม ทุกหัวข้อมีลิงก์ไปยังไฟล์และบรรทัดที่ต้องเปิดโชว์
ตัวเลขทั้งหมดมาจาก `Backend/ml/artifacts/metrics.json` ที่สร้างล่าสุด (เทรนด้วย `places_with_reviews_clean.csv`)

---

## 0. เช็กลิสต์ก่อนวันพรีเซนต์

**ทุกคนในกลุ่ม**
- [ ] อธิบาย flow ทั้งระบบได้ใน 1 นาที (ข้อ 1)
- [ ] ตอบได้ว่าตัวเลขแต่ละตัวในสไลด์มาจากไหน และเปิดไฟล์โชว์ได้
- [ ] อ่าน "คำถามที่น่าจะโดน" ของทุกหัวข้อ ไม่ใช่แค่ส่วนที่ตัวเองทำ (อาจารย์บอกว่าทุกคนคือ full stack)

**เครื่องที่ใช้พรีเซนต์ (เตรียมก่อน 1 วัน)**
- [ ] MongoDB รันอยู่ และมีข้อมูลแล้ว (เช็ก `http://localhost:8000/api/health`)
- [ ] เปิด backend: ในโฟลเดอร์ `Backend` รัน `.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000`
- [ ] เปิด frontend: ในโฟลเดอร์ `Frontend` รัน `npm run dev` แล้วเปิด `http://localhost:5173`
- [ ] เปิด `http://localhost:8000/docs` ไว้ 1 แท็บ (Swagger: โชว์ API ทุกเส้นและลองยิงได้สด)
- [ ] เปิดไฟล์ที่จะโดนถามบ่อยไว้ใน VS Code เป็นแท็บเรียงตามข้อ 2-6
- [ ] รันเทสต์ล่วงหน้าไว้ 1 รอบ แล้วเก็บผลไว้โชว์: `.venv\Scripts\python.exe -m pytest -q` (ล่าสุด **132 passed, 11 skipped**, ใช้เวลาราว 4.5 นาที อย่ารันสดตอนพรีเซนต์)
- [ ] **ห้ามรัน `build_ml` สดตอนพรีเซนต์** ใช้เวลา ~2.4 ชั่วโมงบน CPU ให้โชว์ log ที่ `data/build_ml_newdata_hybrid.log` แทน
- [ ] มีบัญชี admin สำหรับโชว์หน้าแดชบอร์ด (ล็อกอินไว้ก่อน)
- [ ] สำรองแผน: ถ้าเน็ตล่ม เว็บยังทำงานได้ (เส้นทางใช้ระยะประมาณแบบ mock อัตโนมัติ)

---

## 1. ภาพรวมระบบ (ต้องพูดได้ทุกคน)

```
CSV (Google Places + Reviews)
   │  scripts/import_csv.py        ทำความสะอาด + โหลดเข้า MongoDB
   ▼
MongoDB (places, reviews, hotels, users, trips ...)
   │  scripts/build_ml.py → ml/pipeline.py
   │     1) ทำความสะอาด + ตัดคำรีวิว
   │     2) เทรน/วัดผล sentiment (TF-IDF, WangchanBERTa, แบบผสม)
   │     3) ให้คะแนนรีวิวทุกอัน + แยกความรู้สึกรายหัวข้อ (aspect)
   │     4) สรุปคะแนนต่อสถานที่
   │     5) สร้างโมเดลแนะนำ (content-based TF-IDF)
   ▼
ml/artifacts/ (ไฟล์โมเดล + metrics.json) และ places.ml ใน MongoDB
   │
   ▼
FastAPI (Backend/app) ── โหลดโมเดลตอนเปิดเซิร์ฟเวอร์ (app/services/ml_service.py)
   │  REST API /api/...
   ▼
React + Vite + Tailwind (Frontend/src) ── หน้าแนะนำ, รายละเอียดสถานที่, วางแผนทริป, แดชบอร์ดแอดมิน
```

**ประโยคสรุป 1 นาที:**
"เราเอารีวิว Google ของสถานที่ท่องเที่ยวไทย มาทำความสะอาดและตัดคำภาษาไทย แล้วเทรนโมเดลจำแนกความรู้สึก 3 คลาส จากดาวที่ผู้รีวิวให้
โมเดลที่ใช้จริงคือ TF-IDF + Logistic Regression ผสมกับ WangchanBERTa ได้ F1 macro 0.617 บนชุดทดสอบที่แบ่งตามเวลา
จากนั้นเอาคะแนนความรู้สึกไปรวมกับคุณภาพ ความนิยม และความตรงกับความสนใจ เพื่อจัดอันดับสถานที่แนะนำ
หน้าเว็บทำด้วย React เรียก API จาก FastAPI และมีระบบวางแผนทริปที่จัดลำดับเส้นทางให้อัตโนมัติ"

**Stack:** Python 3 + FastAPI + PyMongo (async) / MongoDB / scikit-learn, PyThaiNLP, PyTorch + transformers / React 18 + Vite + Tailwind v4 + Zustand + Leaflet

---

## 2. การจัดการข้อมูล (Data)

### ข้อมูลที่ใช้
| ไฟล์ | ใช้ทำอะไร |
|---|---|
| `data/thailand_master_places.csv` | ข้อมูลสถานที่ (ชื่อ, ประเภท, จังหวัด, พิกัด, เรตติ้ง Google) → collection `places` |
| `data/thailand_master_reviews.csv` | รีวิว Google + Booking → collection `reviews` (รีวิวที่ให้คะแนนบนเว็บ) |
| `data/places_with_reviews_clean.csv` | รีวิวที่ทำความสะอาดแล้ว + **แบ่ง train/val/test ตามเวลา** → ใช้เทรนและวัดผลโมเดล |

### ขั้นตอนนำเข้า: [import_csv.py](../Backend/scripts/import_csv.py)
| ทำอะไร | โค้ด |
|---|---|
| เช็กว่าคอลัมน์ที่ต้องใช้มีครบ ไม่ครบให้ error ทันที | [import_csv.py:84](../Backend/scripts/import_csv.py:84) `check_columns` |
| แปลง NaN → null, ตัดช่องว่าง | [import_csv.py:65](../Backend/scripts/import_csv.py:65) `clean` |
| ทิ้งสถานที่ที่พิกัดอยู่นอกประเทศไทย (lat 5-21, lng 97-106) | [import_csv.py:104](../Backend/scripts/import_csv.py:104) `build_place_docs` |
| แยกประเภทที่พัก / ร้านอาหาร จาก category และ types | [import_csv.py:119](../Backend/scripts/import_csv.py:119) |
| ลบรีวิวซ้ำ (record_id ซ้ำ และเนื้อหาซ้ำ: สถานที่+ผู้เขียน+ข้อความ+ดาว) | [import_csv.py:173](../Backend/scripts/import_csv.py:173) `build_review_docs` |
| ผูกรีวิวกับสถานที่ด้วย place_id เฉพาะที่มีอยู่จริง | `linked = bool(pid and pid in place_ids)` ใน `build_review_docs` |
| สร้าง index (2dsphere สำหรับค้นหาตามระยะทาง ฯลฯ) | [import_csv.py:247](../Backend/scripts/import_csv.py:247) `create_indexes` |

### ทำความสะอาดข้อความ: [text.py](../Backend/ml/text.py)
- [text.py:16](../Backend/ml/text.py:16) `clean_text`: ตัวพิมพ์เล็ก, ลบ URL, ย่อตัวอักษรซ้ำ ("ดีมากกกกก" → "ดีมากก"), ลบ "ๆ", เก็บเฉพาะไทย/อังกฤษ/ตัวเลข
- [text.py:46](../Backend/ml/text.py:46) `tokenize`: ตัดคำด้วย PyThaiNLP `newmm` + พจนานุกรมเพิ่ม (เช่น "ที่จอดรถ", "ห้องน้ำ", "ทะเลหมอก") + ตัด stopword
- อ่านไฟล์เทรนแบบกว้าง (review_1..5) ให้เป็น 1 แถวต่อรีวิว: [training_data.py:22](../Backend/ml/training_data.py:22) `load_split_csv`

### ตัวเลขที่ต้องจำ
- รีวิวที่ติดป้ายได้ **60,036** รีวิว: บวก 52,810 (88%) / กลางๆ 3,808 / ลบ 3,418 → **ข้อมูลไม่สมดุลมาก**
- แบ่งตามเวลา: Train 43,765 (ก่อน เม.ย. 2026) / Validation 9,460 (เม.ย.-มิ.ย. 2026) / Test 6,811 (ตั้งแต่ ก.ค. 2026)
- สถานที่ 22,947 แห่ง, มีรีวิวข้อความ 15,233 แห่ง

### คำถามที่น่าจะโดน
- **ติดป้าย (label) ยังไง?** ใช้ดาวของผู้รีวิวเอง (weak supervision): ≤2 ลบ, 3 กลางๆ, ≥4 บวก → [sentiment.py:132](../Backend/ml/sentiment.py:132) `make_labels_3class`
- **ทำไมแบ่งตามเวลา ไม่สุ่ม?** ใช้จริงโมเดลต้องทายรีวิวที่เข้ามาใหม่ แบ่งตามเวลาจึงวัดผลได้ตรงกับการใช้งาน และกันข้อมูลรั่ว (รีวิวช่วงเดียวกันหลุดไปอยู่ทั้ง train และ test)
- **ทำไมไม่ใช้รีวิว Booking เทรน?** มีรีวิวลบแค่ ~91 รีวิว ทดลองแล้วโมเดลแย่ลง และเชื่อมกับสถานที่ Google ไม่ได้ (ไม่มี place_id/ชื่อ/พิกัด)
- **ข้อมูลไม่สมดุลแก้ยังไง?** `class_weight="balanced"` + ปรับน้ำหนักคลาสกลางๆ บน validation + วัดด้วย F1 macro แทน accuracy
- **ลบข้อมูลซ้ำยังไง?** ตอนนำเข้า (record_id, เนื้อหาซ้ำ) และตอนเทรน `drop_duplicates(place_id, clean)` → [pipeline.py:217](../Backend/ml/pipeline.py:217)

---

## 3. การเทรนโมเดล (Training)

สั่งรันทั้งหมด: `python -m scripts.build_ml --train-csv ../data/places_with_reviews_clean.csv` → [build_ml.py](../Backend/scripts/build_ml.py) เรียก [pipeline.py:198](../Backend/ml/pipeline.py:198) `run`

### 3.1 Baseline: สุ่มทายตามสัดส่วนคลาส
`DummyClassifier(strategy="stratified")` → [sentiment.py:194](../Backend/ml/sentiment.py:194) ได้ F1 macro 0.327 (เกณฑ์ขั้นต่ำที่โมเดลต้องชนะ)

### 3.2 TF-IDF + Logistic Regression: [sentiment.py](../Backend/ml/sentiment.py)
| ส่วน | รายละเอียด | โค้ด |
|---|---|---|
| Feature 1 | คำเดี่ยว (unigram) จาก PyThaiNLP, min_df=2 | [sentiment.py:47](../Backend/ml/sentiment.py:47) |
| Feature 2 | คำคู่ (bigram) เช่น "ไม่ สะอาด", min_df=3 | [sentiment.py:52](../Backend/ml/sentiment.py:52) |
| Feature 3 | ตัวอักษร 2-4 ตัว (char_wb) ทนต่อการตัดคำผิด/สะกดผิด | [sentiment.py:57](../Backend/ml/sentiment.py:57) |
| ตัวจำแนก | LogisticRegression C=4, class_weight=balanced | [sentiment.py:62](../Backend/ml/sentiment.py:62) |
| รวม feature | 266,536 features ต่อกันด้วย `sp.hstack` | [sentiment.py:68](../Backend/ml/sentiment.py:68) |
| เทรน + จูน + วัดผล | [sentiment.py:165](../Backend/ml/sentiment.py:165) `train_and_evaluate` |

**ลำดับใน `train_and_evaluate`:**
1. fit บน train
2. ลองน้ำหนักคลาสกลางๆ 0.5-2.5 บน **validation** เลือกตัวที่ F1 macro สูงสุด (ได้ 1.7) → [sentiment.py:185](../Backend/ml/sentiment.py:185)
3. วัดผลบน **test** ครั้งเดียว → [sentiment.py:190](../Backend/ml/sentiment.py:190)
4. เทรนใหม่บน train+val ด้วยค่าที่เลือกไว้ เพื่อใช้งานจริง → [sentiment.py:224](../Backend/ml/sentiment.py:224)

**น้ำหนักคลาสกลางๆ คืออะไร:** คูณความน่าจะเป็นของคลาสกลางๆ ก่อนเลือกคลาสที่สูงสุด → [sentiment.py:113](../Backend/ml/sentiment.py:113) `pick_labels`

### 3.3 WangchanBERTa: [train_wangchanberta.py](../Backend/scripts/train_wangchanberta.py)
- โมเดลตั้งต้น `airesearch/wangchanberta-base-att-spm-uncased` (RoBERTa ภาษาไทยของ VISTEC/AIResearch) → [bert_sentiment.py:21](../Backend/ml/bert_sentiment.py:21)
- fine-tune 3 คลาส, ตัดข้อความที่ 128 token, AdamW lr 3e-5, warmup 6%, gradient clipping 1.0
- ข้อมูลไม่สมดุล: ใช้ class weight แบบ balanced ใน loss → [train_wangchanberta.py:125](../Backend/scripts/train_wangchanberta.py:125)
- เลือก epoch ที่ดีที่สุดจาก validation เท่านั้น → [train_wangchanberta.py:170](../Backend/scripts/train_wangchanberta.py:170)
- จัด batch ตามความยาวข้อความให้เทรนบน CPU เร็วขึ้น → [train_wangchanberta.py:75](../Backend/scripts/train_wangchanberta.py:75)
- เทรนบน CPU 2 epoch, จำกัด 5,000 รีวิวต่อคลาสในชุด train (ราว 2.5 ชั่วโมง) ใช้ split เดียวกับ TF-IDF (`export_sentiment_split --from-csv`)

### 3.4 แบบผสม (Hybrid): [hybrid.py](../Backend/ml/hybrid.py)
- `p = 0.4 × p_TF-IDF + 0.6 × p_WangchanBERTa` → [hybrid.py:19](../Backend/ml/hybrid.py:19) `blend`
- สัดส่วน 0.6 และน้ำหนักคลาสกลางๆ จูนพร้อมกันบน **validation** (ถ้าเสมอกันเลือกน้ำหนัก BERT น้อยกว่า) → [hybrid.py:23](../Backend/ml/hybrid.py:23) `tune_blend`
- สคริปต์เปรียบเทียบ 3 โมเดลบน split เดียวกัน → [compare_sentiment_models.py:59](../Backend/scripts/compare_sentiment_models.py:59)

### 3.5 ระบบเลือกโมเดลอัตโนมัติ: [pipeline.py:84](../Backend/ml/pipeline.py:84) `choose_scorer`
1. WangchanBERTa เทรนด้วย split คนละชุด → ไม่ใช้ (กันโมเดลเคยเห็นข้อมูล test)
2. มีไฟล์แบบผสมที่ตรงกับโมเดลปัจจุบัน และชนะ TF-IDF → ใช้แบบผสม ← **ตอนนี้ใช้อันนี้**
3. WangchanBERTa เดี่ยวชนะ TF-IDF → ใช้ WangchanBERTa
4. ไม่เข้าเงื่อนไขไหนเลย → TF-IDF (เทรนทุกครั้ง เป็นทั้ง baseline และ fallback)

### 3.6 ความรู้สึกรายหัวข้อ (Aspect): [aspects.py](../Backend/ml/aspects.py)
- 12 หัวข้อ (วิว, บรรยากาศ, ความสะอาด, ห้องน้ำ, ที่จอดรถ, ราคา ฯลฯ) ด้วยคำสำคัญ → [aspects.py:13](../Backend/ml/aspects.py:13)
- แยกประโยคที่คำว่า "แต่", "ทว่า", "but" (ยกเว้น "ตกแต่ง", "แต่ละ") → [aspects.py:49](../Backend/ml/aspects.py:49) `split_clauses`
- ตัวอย่าง "วิวสวยมาก แต่ห้องน้ำสกปรก" → วิว = บวก, ห้องน้ำ = ลบ → [pipeline.py:156](../Backend/ml/pipeline.py:156) `clause_aspect_labels`
- ผลล่าสุด: แยกประโยค 22,032 รีวิว, ป้ายรายหัวข้อต่างจากป้ายทั้งรีวิว 8,707 ครั้ง

### คำถามที่น่าจะโดน
- **ทำไมใช้ Logistic Regression ไม่ใช้ SVM/Naive Bayes?** ได้ความน่าจะเป็นออกมาตรงๆ (ใช้ผสมกับ BERT และคำนวณคะแนน 0-1 ได้), เร็ว, อธิบายได้ว่าคำไหนส่งผล (`top_terms`)
- **ทำไมต้องมี char n-gram?** ภาษาไทยตัดคำผิดบ่อยและมีคำสะกดเล่น char n-gram ช่วยจับส่วนของคำได้แม้ตัดคำผิด
- **WangchanBERTa ต่างจาก TF-IDF ยังไง?** TF-IDF นับคำ ไม่รู้ลำดับ, BERT อ่านทั้งประโยครู้บริบท เช่น "ไม่ค่อยดี" จับคลาสกลางๆ ได้ดีกว่า (F1 กลางๆ 0.209 vs 0.178)
- **ทำไม BERT เดี่ยวๆ ไม่ชนะ?** เทรนบน CPU ได้แค่ 2 epoch และใช้ข้อมูลแค่ 5,000 รีวิวต่อคลาส ส่วน TF-IDF ใช้ train ทั้งหมด 43,765
- **ใช้ test ไปจูนอะไรไหม?** ไม่ ทุกค่า (น้ำหนักคลาสกลางๆ, สัดส่วนผสม, epoch) จูนบน validation หมด
- **เทรนบน Colab ยังไง?** เปิด [train_models_colab.ipynb](../notebooks/train_models_colab.ipynb) บน Colab (T4 GPU) แล้ว Run all อัปโหลดแค่ `places_with_reviews_clean.csv` โค้ดทั้งหมดอยู่ในโน้ตบุ๊ก (หรือคัดลอกทีละเซลล์จาก [train_models_colab.py](../notebooks/train_models_colab.py))
  - โน้ตบุ๊กเทรนครบทุกขั้น: Baseline → TF-IDF → WangchanBERTa (ใช้ train ทั้งหมด 3 epoch) → Hybrid → เปรียบเทียบผล → Error analysis
  - เอาผลกลับมาใช้กับเว็บด้วย `python -m scripts.install_colab_output colab_output.zip` แล้วทำตามขั้นที่สคริปต์บอก

---

## 4. การวัดผล (Evaluation)

### ตัวชี้วัดและเหตุผล
- **F1 macro (หลัก):** เฉลี่ย F1 ทุกคลาสเท่ากัน ถ้าใช้ accuracy โมเดลทายว่า "บวก" ทุกรีวิวก็ได้ ~92% แล้ว
- F1 แยกคลาส, Accuracy, F1 บวก vs ลบอย่างเดียว (ตัด 3 ดาว เทียบกับงานแบบ 2 คลาส), Confusion matrix
- โค้ดคำนวณ: [sentiment.py:139](../Backend/ml/sentiment.py:139) `_scores`, [sentiment.py:157](../Backend/ml/sentiment.py:157) `_polarity_scores`
- ผลเก็บใน [metrics.json](../Backend/ml/artifacts/metrics.json) และใน MongoDB collection `ml_runs` ทุกครั้งที่ build

### ผลบนชุด Test (6,811 รีวิว)
| โมเดล | F1 macro | Accuracy | F1 บวก | F1 กลางๆ | F1 ลบ | บวก vs ลบ |
|---|---|---|---|---|---|---|
| Baseline (สุ่ม) | 0.327 | | | | | |
| TF-IDF + LR | 0.580 | 0.885 | 0.945 | 0.178 | 0.619 | 0.841 |
| WangchanBERTa | 0.573 | 0.847 | 0.921 | 0.209 | 0.588 | 0.776 |
| **Hybrid (ใช้จริง)** | **0.617** | **0.895** | **0.950** | **0.229** | **0.673** | **0.862** |

แยกตามความยาวรีวิว (สั้น/กลาง/ยาว): TF-IDF 0.487/0.571/0.629, BERT 0.421/0.582/0.635, Hybrid 0.550/0.602/0.651

### Error analysis: Confusion matrix ของ Hybrid
|  | ทายว่า ลบ | ทายว่า กลางๆ | ทายว่า บวก |
|---|---|---|---|
| จริง ลบ (314) | **240** | 47 | 27 |
| จริง กลางๆ (248) | 62 | **88** | 98 |
| จริง บวก (6,249) | 97 | 387 | **5,765** |

- **กลางๆ ยากที่สุด** (ถูก 35%): รีวิว 3 ดาวมีทั้งชมและติด และตัวอย่างน้อย
- รีวิว 4-5 ดาว 387 รีวิวถูกทายว่ากลางๆ: มีคำติปน เช่น "สวยแต่คนเยอะ"
- ป้ายมาจากดาว ซึ่งไม่ตรงกับข้อความเสมอ (ให้ 5 ดาวแต่เขียนบ่น)
- คำที่โมเดลใช้ตัดสิน (ดู `indicative_terms` ใน metrics.json): ฝั่งบวก "ไม่ แพง", "สวย มาก", "ไม่ ผิดหวัง"; ฝั่งลบ "แย่มาก", "ไม่ สะอาด", "ไม่ แนะนำ"
  - ฝั่งลบมีคำแปลกอย่าง "สวย ตอนเย็น", "ดี เยี่ยม" ด้วย เป็นตัวอย่างที่ดีว่าโมเดลจำ pattern ผิดจากข้อมูลน้อย (เอาไปพูดเป็นข้อจำกัดได้)
- สคริปต์ error analysis เพิ่มเติม: [error_analysis.py](../Backend/scripts/error_analysis.py)

### คำถามที่น่าจะโดน
- **ทำไมคะแนนชุดใหม่ (0.617) ต่ำกว่าชุดเก่าที่สุ่มแบ่ง (0.629)?** เทียบกันตรงๆ ไม่ได้ ชุดทดสอบคนละชุด ชุดใหม่เป็นรีวิวในอนาคตและมีรีวิวกลางๆ แค่ 248 รีวิว
- **Accuracy 0.895 ดีแล้วไม่ใช่เหรอ?** ข้อมูลเป็นบวก 92% ทายบวกหมดก็ได้ 0.92 จึงต้องดู F1 macro
- **ทดสอบโค้ดยังไง?** pytest 132 เทสต์ ครอบคลุม API, sentiment, aspect, การเลือกโมเดล, การแนะนำ → [Backend/tests](../Backend/tests)

---

## 5. ระบบแนะนำสถานที่ (Recommender)

### สร้างโมเดล (ตอน build): [recommender.py](../Backend/ml/recommender.py)
- โปรไฟล์สถานที่ = ชื่อ ×2 + ประเภท ×3 + ประเภท Google (ภาษาไทย) ×2 + คำจากรีวิวล่าสุด 40 รีวิว → [recommender.py:81](../Backend/ml/recommender.py:81)
- TF-IDF ของโปรไฟล์ (22,947 สถานที่ × 24,110 คำ) → [recommender.py:97](../Backend/ml/recommender.py:97)

### คะแนนต่อสถานที่ (ตอน build): [pipeline.py](../Backend/ml/pipeline.py)
- ความรู้สึก 0-1 ต่อรีวิว = P(บวก) + 0.5 × P(กลางๆ) → [sentiment.py:117](../Backend/ml/sentiment.py:117) `positivity`
- คะแนนความรู้สึกของสถานที่ แบบ Bayesian smoothing (สถานที่ที่มีรีวิวน้อยถูกดึงเข้าหาค่าเฉลี่ย, m=5) → [pipeline.py:278](../Backend/ml/pipeline.py:278)
- คุณภาพจากเรตติ้ง Google แบบ Bayesian (m=20) → [pipeline.py:339](../Backend/ml/pipeline.py:339)
- ความนิยม = log(จำนวนรีวิว) สเกล 0-1

### จัดอันดับ (ตอนผู้ใช้ค้นหา): [recommender.py:232](../Backend/ml/recommender.py:232) `rank`
```
คะแนน = 0.35 ความตรงกับที่ค้นหา (cosine) + 0.10 ประเภทตรงความสนใจ
      + 0.20 คุณภาพ + 0.20 ความรู้สึกจากรีวิว + 0.15 ความนิยม
โหมดตามตำแหน่ง: ผสมระยะทาง exp(-d / (รัศมี/2)) อีก 15-35%
ชื่อสถานที่ตรงกับคำค้น: +1.0 ให้ขึ้นอันดับแรกเสมอ
```
- น้ำหนัก: [recommender.py:37](../Backend/ml/recommender.py:37)
- จับคู่ชื่อ: [recommender.py:53](../Backend/ml/recommender.py:53) `name_match_score`
- กระจายประเภทไม่ให้ซ้ำกันทั้งหน้า (หัก 0.03 ต่อประเภทซ้ำ): [recommender.py:351](../Backend/ml/recommender.py:351) `_diversify`
- เหตุผลที่แนะนำ (แสดงบนการ์ด): [recommender.py:457](../Backend/ml/recommender.py:457) `_reasons`
- แนะนำส่วนตัวจากประวัติการกด/บันทึก: [recommender.py:386](../Backend/ml/recommender.py:386) `profile_vector`

### คำถามที่น่าจะโดน
- **เป็น content-based หรือ collaborative?** content-based เพราะไม่มีข้อมูลผู้ใช้จำนวนมากพอ (cold start)
- **น้ำหนัก 0.35/0.20/... มาจากไหน?** ตั้งเองตามความสำคัญ ไม่ได้เรียนจากข้อมูล เพราะยังไม่มี label ว่าผู้ใช้ชอบอะไร (ตอบตรงๆ ว่าเป็นข้อจำกัด)
- **วัดผลระบบแนะนำยังไง?** ผู้ใช้จริงยังน้อย จึงจำลองผู้ใช้ที่รู้ความชอบ แล้ววัด precision@k และ coverage เทียบ 3 วิธี (popular / single / grouped) → [eval_personal.py](../Backend/scripts/eval_personal.py)
- **Bayesian smoothing คืออะไร?** สถานที่ 5 ดาวจาก 2 รีวิวไม่ควรชนะสถานที่ 4.7 ดาวจาก 3,000 รีวิว จึงเติม "รีวิวสมมติ" ที่เป็นค่าเฉลี่ยเข้าไป m รีวิว

---

## 6. การทำเว็บ (Full stack)

### Backend: FastAPI ([Backend/app](../Backend/app))
| เรื่อง | โค้ด |
|---|---|
| จุดเริ่มต้น, เชื่อม MongoDB, โหลดโมเดลตอนเปิดเซิร์ฟเวอร์ | [main.py:26](../Backend/app/main.py:26) `lifespan` |
| โหลดโมเดลแนะนำ + คะแนนสถานที่เข้าหน่วยความจำ | [ml_service.py:34](../Backend/app/services/ml_service.py:34) |
| API แนะนำ `GET /api/recommend` (ใช้ `$geoNear` ของ MongoDB หาสถานที่ในรัศมี) | [recommend.py:18](../Backend/app/routers/recommend.py:18) |
| รายละเอียดสถานที่ / รีวิว / สถานที่คล้ายกัน | [places.py:56](../Backend/app/routers/places.py:56), [places.py:127](../Backend/app/routers/places.py:127), [places.py:143](../Backend/app/routers/places.py:143) |
| สมัคร/ล็อกอินด้วยเบอร์โทร + OTP, รหัสผ่าน PBKDF2-SHA256, session เก็บเป็น hash | [auth.py](../Backend/app/services/auth.py) (`hash_password` บรรทัด 79, `create_session` บรรทัด 115) |
| คำนวณตารางเวลาทริป | [planner.py:38](../Backend/app/services/planner.py:38) `compute_schedule` |
| จัดลำดับเส้นทางให้สั้นที่สุด (nearest neighbour + local search แบบ TSP) | [route_optimizer.py:21](../Backend/app/services/route_optimizer.py:21) |
| ระยะทาง/เวลาเดินทาง (OpenRouteService / Google / OSRM, ไม่มีเน็ตใช้ระยะประมาณ) + cache | [routing.py](../Backend/app/services/routing.py) |
| แดชบอร์ดแอดมิน (สถิติ, insight) | [admin.py:72](../Backend/app/routers/admin.py:72), [admin.py:254](../Backend/app/routers/admin.py:254) |
| อัปโหลดรูปสถานที่ (เก็บใน MongoDB) | [admin_images.py](../Backend/app/routers/admin_images.py) |

### Frontend: React ([Frontend/src](../Frontend/src))
| เรื่อง | โค้ด |
|---|---|
| เส้นทางหน้าเว็บทั้งหมด (หน้าไหนต้องล็อกอิน/ต้องเป็นแอดมิน) | [App.jsx:60](../Frontend/src/App.jsx:60) |
| เรียก API ทุกเส้น (แนบ token ใน header) | [api.js](../Frontend/src/lib/api.js) |
| หน้าแนะนำ/ค้นหา | [Recommend.jsx](../Frontend/src/pages/Recommend.jsx) |
| หน้ารายละเอียดสถานที่ (ความรู้สึกรายหัวข้อ, รีวิวเด่น) | [PlaceDetail.jsx](../Frontend/src/pages/PlaceDetail.jsx) |
| วางแผนทริปแบบลากวาง (dnd-kit) | [Planner.jsx](../Frontend/src/pages/Planner.jsx), [src/planner](../Frontend/src/planner) |
| แผนที่ (Leaflet) | [MapView.jsx](../Frontend/src/components/MapView.jsx) |
| state ล็อกอิน/ทริป (Zustand) | [authStore.js](../Frontend/src/store/authStore.js), [tripStore.js](../Frontend/src/store/tripStore.js) |
| แดชบอร์ดแอดมิน + กราฟขยาย | [AdminDashboard.jsx](../Frontend/src/pages/admin/AdminDashboard.jsx), [ChartZoom.jsx](../Frontend/src/pages/admin/ChartZoom.jsx) |

### คำถามที่น่าจะโดน
- **ทำไม MongoDB ไม่ใช่ SQL?** ข้อมูลสถานที่มีฟิลด์ไม่เท่ากัน (types เป็น list, ml เป็น object ซ้อน) และมี geo query (`2dsphere`, `$geoNear`) ในตัว
- **โมเดลโหลดตอนไหน?** ครั้งเดียวตอนเปิดเซิร์ฟเวอร์ (`lifespan`) เก็บไว้ในหน่วยความจำ ทุก request ไม่ต้องโหลดใหม่ จึงตอบเร็ว เวลาเทรนใหม่ต้องรีสตาร์ท backend
- **ตอนผู้ใช้ค้นหา โมเดล sentiment รันไหม?** ไม่ คะแนนความรู้สึกคำนวณล่วงหน้าตอน build เก็บใน `places.ml` ตอนค้นหาแค่คูณเวกเตอร์ TF-IDF กับน้ำหนัก
- **ความปลอดภัย?** รหัสผ่านเก็บเป็น PBKDF2 + salt, OTP และ session token เก็บเป็น hash, หน้าแอดมินเช็กสิทธิ์ทั้งฝั่งเว็บ (`RequireAdmin`) และฝั่ง API (`require_admin`)

---

## 7. ลำดับเดโมที่แนะนำ (5-7 นาที)

1. หน้าแรก → ค้นหา "ทะเล" + เลือกจังหวัด: ชี้ "เหตุผลที่แนะนำ" บนการ์ด
2. พิมพ์ชื่อสถานที่ตรงๆ (เช่น "ดอยสุเทพ"): ขึ้นอันดับแรก
3. เปิดหน้าสถานที่: คะแนนความรู้สึก, หัวข้อเด่น/ข้อควรระวัง, รีวิวเด่นบวก/ลบ
4. โหมดตามตำแหน่ง: แนะนำในรัศมี
5. วางแผนทริป: ลากสถานที่ลงวัน → กดจัดเส้นทางอัตโนมัติ
6. แดชบอร์ดแอดมิน: กดกราฟให้ขยาย
7. สลับมาโชว์โค้ด: `metrics.json` → `choose_scorer` → `rank`

**ถ้าเดโมพัง:** โชว์ Swagger `http://localhost:8000/docs` ยิง `/api/recommend?interests=sea` สด หรือเปิด log ใน `data/`

---

## 8. ข้อจำกัดและงานต่อ (เตรียมตอบ "ถ้ามีเวลาจะทำอะไรต่อ")
- ป้ายจากดาวไม่ตรงกับข้อความเสมอ → ติดป้ายด้วยคนบางส่วน
- คลาสกลางๆ น้อยและยาก → เก็บรีวิว 3 ดาวเพิ่ม / data augmentation
- WangchanBERTa เทรนบน CPU แค่ 2 epoch, 5,000 รีวิวต่อคลาส → เทรนเต็มบน GPU
- น้ำหนักของระบบแนะนำตั้งเอง → เก็บการคลิกของผู้ใช้แล้วเรียนน้ำหนัก (learning to rank)
- ข้อมูล Booking เชื่อมกับสถานที่ Google ไม่ได้ → ใช้เป็นข้อมูลภาพรวมแยก
