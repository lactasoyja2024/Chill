"""Restaurants and cafés near a point, for the trip planner. Project dataset only.

The dataset is about attractions, so it has few food places (a few hundred nationwide): many stops will
have nothing nearby, and the planner says so instead of filling the list from another source.
"""
from __future__ import annotations

from .routing import haversine_m

FOOD_TYPES = ["restaurant", "cafe", "coffee_shop", "bakery", "food", "meal_takeaway"]
FOOD_PRIMARY_TYPES = ["ร้านอาหาร", "ร้านกาแฟ", "คาเฟ่", "ร้านเบเกอรี่", "ร้านอาหารไทย", "ร้านขนม"]
CAFE_TYPES = {"cafe", "coffee_shop", "bakery"}
CAFE_PRIMARY = {"ร้านกาแฟ", "คาเฟ่", "ร้านเบเกอรี่", "ร้านขนม"}
# a few temples / markets carry a "food" type because stalls sell food there; they are not where you eat
NOT_A_SHOP = {"วัด", "สถานที่ประกอบพิธีกรรมทางศาสนา", "ตลาด", "พิพิธภัณฑ์", "อุทยาน", "อุทยานแห่งชาติ"}


def food_item(doc: dict, lat: float, lng: float) -> dict:
    types = set(doc.get("types") or [])
    cafe = bool(types & CAFE_TYPES) or doc.get("primary_type") in CAFE_PRIMARY
    return {
        "place_id": doc["_id"],
        "name": doc.get("name"),
        "kind": "cafe" if cafe else "restaurant",
        "primary_type": doc.get("primary_type"),
        "rating": doc.get("rating"),
        "rating_count": doc.get("rating_count"),
        "province": doc.get("province"),
        "lat": doc["lat"],
        "lng": doc["lng"],
        "distance_km": round(haversine_m((lat, lng), (doc["lat"], doc["lng"])) / 1000, 2),
    }


def is_shop(doc: dict) -> bool:
    name = doc.get("name") or ""
    return bool(name) and doc.get("lat") is not None and doc.get("primary_type") not in NOT_A_SHOP and not name.startswith("วัด")


async def food_near(db, lat: float, lng: float, radius_m: int, kind: str = "all", limit: int = 30) -> list[dict]:
    """Food places from the dataset within radius_m, nearest first."""
    rows = await (await db.places.aggregate([
        {"$geoNear": {"near": {"type": "Point", "coordinates": [lng, lat]}, "distanceField": "d",
                      "maxDistance": radius_m, "spherical": True,
                      "query": {"hidden": {"$ne": True}, "is_accommodation": {"$ne": True},
                                "$or": [{"is_food": True}, {"types": {"$in": FOOD_TYPES}},
                                        {"primary_type": {"$in": FOOD_PRIMARY_TYPES}}]}}},
        {"$limit": 200},
        {"$project": {"name": 1, "types": 1, "primary_type": 1, "rating": 1, "rating_count": 1, "province": 1, "lat": 1, "lng": 1}},
    ])).to_list(None)
    items = [food_item(r, lat, lng) for r in rows if is_shop(r)]
    if kind != "all":
        items = [i for i in items if i["kind"] == kind]
    return items[:limit]
