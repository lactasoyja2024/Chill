"""Aspect lexicon for turning reviews into easy-to-read "key points".

An aspect is "mentioned" when a review contains one of its keywords (substring match works better
than tokens for Thai compounds such as ห้องน้ำ). A review often praises one thing and criticises
another ("วิวสวยมาก แต่ห้องน้ำไม่สะอาด"), so the review is first split into clauses at contrast words
and sentence breaks; each aspect then takes the sentiment of the clause(s) that mention it, not of
the whole review.
"""
from __future__ import annotations

import re

ASPECTS: dict[str, dict] = {
    "view": {"label": "วิว / ทิวทัศน์", "keywords": ["วิว", "ทิวทัศน์", "วิวสวย", "view", "scenery", "landscape"]},
    "atmosphere": {"label": "บรรยากาศ", "keywords": ["บรรยากาศ", "ร่มรื่น", "สงบ", "เงียบ", "atmosphere", "peaceful", "relax"]},
    "cleanliness": {"label": "ความสะอาด", "keywords": ["สะอาด", "สกปรก", "ขยะ", "clean", "dirty"]},
    "toilet": {"label": "ห้องน้ำ", "keywords": ["ห้องน้ำ", "ห้องสุขา", "toilet", "restroom", "bathroom"]},
    "parking": {"label": "ที่จอดรถ", "keywords": ["ที่จอดรถ", "จอดรถ", "parking"]},
    "access": {"label": "การเดินทาง", "keywords": ["การเดินทาง", "เดินทาง", "ทางเข้า", "ทางขึ้น", "ถนน", "หาง่าย", "หายาก", "access", "road"]},
    "price": {"label": "ราคา / ค่าเข้า", "keywords": ["ราคา", "ค่าเข้า", "ค่าบริการ", "แพง", "ราคาถูก", "ฟรี", "price", "expensive", "cheap", "ticket", "fee"]},
    "food": {"label": "อาหาร", "keywords": ["อาหาร", "อร่อย", "ร้านอาหาร", "กาแฟ", "food", "delicious", "restaurant"]},
    "service": {"label": "พนักงาน / บริการ", "keywords": ["พนักงาน", "เจ้าหน้าที่", "บริการ", "เจ้าของ", "staff", "service", "friendly"]},
    "crowd": {"label": "ความพลุกพล่าน", "keywords": ["คนเยอะ", "คนน้อย", "แออัด", "คิว", "crowded", "busy", "queue"]},
    "photo": {"label": "มุมถ่ายรูป", "keywords": ["ถ่ายรูป", "มุมถ่ายรูป", "photo", "instagram"]},
    "room": {"label": "ห้องพัก", "keywords": ["ห้องพัก", "เตียง", "ที่นอน", "room", "bed"]},
}


def detect_aspects(text: str | None) -> list[str]:
    if not text:
        return []
    t = text.lower()
    return [key for key, spec in ASPECTS.items() if any(k in t for k in spec["keywords"])]


# Where a review changes direction. "แต่" is excluded inside words that merely contain it:
# ตกแต่ง/แต่ง (decorate), แต่ละ (each), แต่ก่อน/แต่เดิม (formerly), แต่เช้า/แต่เนิ่นๆ (early).
_CONTRAST = re.compile(
    r"แต่ว่า|แต่(?!ง|ละ|ก่อน|เดิม|เช้า|เนิ่น)|ทว่า|อย่างไรก็ตาม|อย่างไรก็ดี"
    r"|\s+ส่วน(?=\s|[ก-๙])(?!ตัว|ลด|ผสม|ใหญ่|หนึ่ง|มาก|น้อย|สูง|กลาง|ประกอบ|บุคคล|รวม)"
    r"|\bbut\b|\bhowever\b|\balthough\b|\bthough\b"
)
_SENTENCE_BREAK = re.compile(r"[\n\r]+|[.!?](?:\s+|$)|\s{2,}")
# pieces that carry no opinion of their own join the clause before them
_FILLER = re.compile(r"^(?:ค่ะ|คะ|ครับ|คับ|จ้า|จ้ะ|นะ|นะคะ|นะครับ|ด้วย|เลย|มาก|ok|okay|\W+)$")
MIN_CLAUSE_CHARS = 2


def split_clauses(text: str | None) -> list[str]:
    """Split a review at sentence breaks and contrast words. The contrast word itself is dropped."""
    if not text:
        return []
    parts: list[str] = []
    for sentence in _SENTENCE_BREAK.split(text):
        parts.extend(_CONTRAST.split(sentence))
    out: list[str] = []
    for p in (p.strip(" ,;:-") for p in parts):
        if not p:
            continue
        if out and (len(p) < MIN_CLAUSE_CHARS or _FILLER.match(p.lower())):
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    return out


def aspect_clauses(text: str | None) -> tuple[list[str], dict[str, list[int]]]:
    """(clauses, {aspect: indexes of the clauses that mention it}) for the aspects found in the review."""
    clauses = split_clauses(text)
    where: dict[str, list[int]] = {}
    for i, clause in enumerate(clauses):
        for key in detect_aspects(clause):
            where.setdefault(key, []).append(i)
    return clauses, where
