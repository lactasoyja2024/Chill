from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from ..db import get_db
from ..services.auth import require_user
from ..services.food_near import food_near as find_food

# Used by the trip planner, which is for logged-in users only.
router = APIRouter(prefix="/api/food", tags=["food"], dependencies=[Depends(require_user)])


@router.get("/near")
async def food_near(
    lat: float = Query(ge=5, le=21),
    lng: float = Query(ge=97, le=106),
    radius_km: float = Query(2, ge=0.3, le=10),
    kind: Literal["all", "restaurant", "cafe"] = "all",
    limit: int = Query(30, ge=1, le=60),
):
    items = await find_food(get_db(), lat, lng, int(radius_km * 1000), kind, limit)
    return {
        "items": items,
        "note": "ร้านจากชุดข้อมูลของโปรเจค ซึ่งเน้นสถานที่ท่องเที่ยว จึงมีร้านอาหารไม่มาก · ระยะเป็นระยะเส้นตรง",
    }
