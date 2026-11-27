"""Behaviour tracking + personal ("Netflix-style") recommendations. Logged-in users only.

Events (collection `place_events`): {user_id, place_id, action: view|trip_add, ts}
  - view      : user opened a place's detail page            weight 1
  - trip_add  : user added the place to a trip                weight 3
  - dismiss   : user pressed "ไม่สนใจ" on a recommendation     weight -2 (never shown again, pushes similar places down)
Weights decay with age (half-life 14 days). Events auto-expire after 180 days (TTL index).

GET /api/recommend/personal builds:
  - recent      : places the user viewed most recently
  - because     : "เพราะคุณดู X" rows = places most similar to the user's latest viewed places
  - for_you     : ranking with user-profile vectors (history + declared interests), unseen places only.
                  History is split by interest (beach / cafe / ...) and each part gets its own slots, so a user
                  with two tastes is not served one blurred average of them.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from ..db import get_db
from ..errors import APIError
from ..serializers import CARD_PROJECTION, place_card
from ..services.auth import require_user
from ..services.ml_service import ml_service
from ml.interests import INTERESTS

router = APIRouter(prefix="/api", tags=["activity"])

ACTION_WEIGHT = {"view": 1.0, "trip_add": 3.0, "dismiss": -2.0}
HALF_LIFE_DAYS = 14
HISTORY_LIMIT = 300
EVENT_TTL_DAYS = 180


async def ensure_indexes(db) -> None:
    await db.place_events.create_index([("user_id", 1), ("ts", -1)])
    await db.place_events.create_index("ts", expireAfterSeconds=EVENT_TTL_DAYS * 24 * 3600)


class ActivityIn(BaseModel):
    place_id: str = Field(min_length=1, max_length=128)
    action: Literal["view", "trip_add", "dismiss"] = "view"


@router.post("/activity", status_code=204)
async def log_activity(body: ActivityIn, user: dict = Depends(require_user)):
    db = get_db()
    if not await db.places.find_one({"_id": body.place_id, "hidden": {"$ne": True}}, {"_id": 1}):
        raise APIError(404, "not_found", "ไม่พบสถานที่นี้")
    now = datetime.now(timezone.utc)
    if body.action == "dismiss":  # once is enough: pressing it again must not keep pushing the weight down
        await db.place_events.update_one(
            {"user_id": user["_id"], "place_id": body.place_id, "action": "dismiss"},
            {"$set": {"ts": now}},
            upsert=True,
        )
        return Response(status_code=204)
    # collapse repeated views of the same place within 30 minutes (page refreshes) - single atomic upsert
    if body.action == "view":
        await db.place_events.update_one(
            {"user_id": user["_id"], "place_id": body.place_id, "action": "view",
             "ts": {"$gte": now - timedelta(minutes=30)}},
            {"$set": {"ts": now}},
            upsert=True,
        )
        return Response(status_code=204)
    await db.place_events.insert_one({"user_id": user["_id"], "place_id": body.place_id, "action": body.action, "ts": now})
    return Response(status_code=204)


@router.get("/activity/summary")
async def activity_summary(user: dict = Depends(require_user)):
    db = get_db()
    return {
        "events": await db.place_events.count_documents({"user_id": user["_id"]}),
        "places": len(await db.place_events.distinct("place_id", {"user_id": user["_id"]})),
        "retention_days": EVENT_TTL_DAYS,
    }


@router.delete("/activity", status_code=204)
async def clear_activity(user: dict = Depends(require_user)):
    await get_db().place_events.delete_many({"user_id": user["_id"]})
    return Response(status_code=204)


async def _history(user_id) -> tuple[list[str], dict[str, float], set[str]]:
    """Returns (recently viewed place ids, newest first, without dismissed ones), decayed weights per place
    (dismissed places end up negative), all seen ids."""
    now = datetime.now(timezone.utc)
    events = await get_db().place_events.find({"user_id": user_id}).sort("ts", -1).limit(HISTORY_LIMIT).to_list(None)
    recent: list[str] = []
    weights: dict[str, float] = {}
    dismissed: set[str] = set()
    for e in events:
        ts = e["ts"] if e["ts"].tzinfo else e["ts"].replace(tzinfo=timezone.utc)
        age_days = max(0.0, (now - ts).total_seconds() / 86400)
        w = ACTION_WEIGHT.get(e["action"], 1.0) * math.pow(0.5, age_days / HALF_LIFE_DAYS)
        weights[e["place_id"]] = weights.get(e["place_id"], 0.0) + w
        if e["action"] == "dismiss":
            dismissed.add(e["place_id"])
        elif e["place_id"] not in recent:
            recent.append(e["place_id"])
    return [p for p in recent if p not in dismissed], weights, set(weights)


async def _cards(ids: list[str]) -> dict[str, dict]:
    return {d["_id"]: place_card(d) async for d in get_db().places.find({"_id": {"$in": ids}, "hidden": {"$ne": True}}, CARD_PROJECTION)}


async def _for_you(rec, groups, weights, interests, seen, limit):
    """Rank once per taste group and interleave them, each getting slots in proportion to its weight
    (at least one). Returns [(Scored, group key)]."""
    negatives = {p: w for p, w in weights.items() if w < 0}
    if not groups:  # declared interests only
        qv = rec.profile_vector(negatives, interests)
        results, _ = rec.rank(interests=interests, query_vector=qv, exclude_ids=seen, limit=limit)
        return [(r, None) for r in results]
    total = sum(sum(g.values()) for _, g in groups)
    quotas = [max(1, round(limit * sum(g.values()) / total)) for _, g in groups]
    lists = []
    for (key, g), quota in zip(groups, quotas):
        qv = rec.profile_vector({**g, **negatives}, interests)
        results, _ = rec.rank(interests=[], query_vector=qv, exclude_ids=seen, limit=limit)
        lists.append([(r, key) for r in results][: max(quota, limit)])
    out, used, pos = [], set(), [0] * len(lists)
    taken = [0] * len(lists)
    # round-robin while each group is under its quota, then fill from whatever is left
    for phase in ("quota", "fill"):
        progress = True
        while len(out) < limit and progress:
            progress = False
            for j, lst in enumerate(lists):
                if phase == "quota" and taken[j] >= quotas[j]:
                    continue
                while pos[j] < len(lst) and lst[pos[j]][0].place_id in used:
                    pos[j] += 1
                if pos[j] < len(lst) and len(out) < limit:
                    out.append(lst[pos[j]])
                    used.add(lst[pos[j]][0].place_id)
                    pos[j] += 1
                    taken[j] += 1
                    progress = True
    return out


@router.get("/recommend/personal")
async def personal(
    limit: int = Query(12, ge=1, le=30),
    because_rows: int = Query(2, ge=0, le=4),
    user: dict = Depends(require_user),
):
    if not ml_service.ready:
        raise APIError(503, "ml_not_ready", ml_service.error or "ML ยังไม่พร้อม")
    rec = ml_service.recommender
    recent, weights, seen = await _history(user["_id"])
    interests = user.get("interests", [])

    # ---- for you: one profile per taste in the history (70%) + declared interests (30%); never re-recommend seen places
    groups = rec.history_groups(weights)
    for_you, basis = [], "popular"
    if groups or interests:
        basis = "history+interests" if groups and interests else ("history" if groups else "interests")
        picked = await _for_you(rec, groups, weights, interests, seen, limit)
        seed_pool = recent[:20]
        cards = await _cards([r.place_id for r, _ in picked] + seed_pool)
        for r, group in picked:
            if r.place_id not in cards:
                continue
            reasons = list(r.reasons)
            if seed_pool:
                sid, sim = rec.nearest_seed(r.place_id, seed_pool)
                if sid and sim > 0.15 and sid in cards:
                    reasons.insert(0, f"คล้ายกับ “{cards[sid]['name']}” ที่คุณเคยดู")
            if group and len(groups) > 1:
                reasons.insert(0, f"จากที่คุณชอบแนว{INTERESTS[group]['label']}")
            for_you.append({**cards[r.place_id], "score": r.score, "reasons": reasons, "taste": group})
    else:  # brand-new user with no interests and no (positive) history
        results, _ = rec.rank(interests=[], exclude_ids=seen, limit=limit)
        cards = await _cards([r.place_id for r in results])
        for_you = [{**cards[r.place_id], "score": r.score, "reasons": r.reasons} for r in results if r.place_id in cards]

    # ---- because you viewed X (latest distinct seeds that have similar places)
    because = []
    for seed in recent[: because_rows * 2]:
        if len(because) >= because_rows:
            break
        sims = rec.similar(seed, limit=8, exclude_ids=seen)
        if len(sims) < 3:
            continue
        cards = await _cards([seed] + [pid for pid, _ in sims])
        if seed not in cards:
            continue
        because.append({
            "seed": cards[seed],
            "items": [{**cards[pid], "similarity": s} for pid, s in sims if pid in cards],
        })

    recent_cards = await _cards(recent[:12])
    return {
        "basis": basis,
        "history_places": len(seen),
        "recent": [recent_cards[p] for p in recent[:12] if p in recent_cards],
        "because": because,
        "for_you": for_you,
        "explain": "แนะนำจากสถานที่ที่คุณเคยเปิดดูและเพิ่มลงทริป (เพิ่มลงทริปมีน้ำหนักมากกว่า, รายการเก่ามีน้ำหนักลดลง) "
                   "ร่วมกับความสนใจในบัญชี โดยใช้โมเดล Content-Based (TF-IDF) และไม่แนะนำที่ที่ดูไปแล้วซ้ำ",
    }
