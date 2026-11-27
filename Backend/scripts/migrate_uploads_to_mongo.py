"""Copy admin photos that were uploaded as files (Backend/uploads/places) into MongoDB.

Usage (from Backend/):
    python -m scripts.migrate_uploads_to_mongo            copy every photo that is still only on disk
    python -m scripts.migrate_uploads_to_mongo --delete   also delete each file once it is safely in MongoDB

Safe to run more than once: photos already in MongoDB are skipped. Until this runs, the API still serves
the old files from disk, so nothing breaks in between.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bson import Binary  # noqa: E402
from pymongo import MongoClient  # noqa: E402

from app.config import settings  # noqa: E402
from app.services.place_images import UPLOAD_DIR  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Move uploaded place photos from disk into MongoDB")
    ap.add_argument("--delete", action="store_true", help="delete the disk copy after it is stored")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to a code page without Thai

    db = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)[settings.mongodb_db]
    copied = skipped = missing = 0
    for img in db.place_images.find({}, {"file": 1, "place_id": 1}):
        name = img["file"]
        for suffix, variant in (("", "large"), ("_sm", "thumb")):
            filename = f"{name}{suffix}.jpg"
            path = UPLOAD_DIR / filename
            if db.place_image_files.count_documents({"_id": filename}, limit=1):
                skipped += 1
            elif not path.is_file():
                missing += 1
                print(f"ไม่พบไฟล์: {path}")
                continue
            else:
                data = path.read_bytes()
                db.place_image_files.insert_one({
                    "_id": filename, "image": name, "place_id": img["place_id"], "variant": variant,
                    "content_type": "image/jpeg", "size": len(data), "data": Binary(data),
                    "created_at": datetime.now(timezone.utc),
                })
                copied += 1
            if args.delete and path.is_file():
                path.unlink()
    db.place_image_files.create_index("image")
    db.place_image_files.create_index("place_id")
    print(f"คัดลอกเข้า MongoDB {copied} ไฟล์, มีอยู่แล้ว {skipped} ไฟล์, หาไม่พบ {missing} ไฟล์")


if __name__ == "__main__":
    main()
