"""Food near a planner stop (project dataset only)."""
import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

from app.config import settings
from app.services.food_near import food_item, is_shop

LAT, LNG = 12.9045, 100.8650


def _doc(**kw):
    return {"_id": "p1", "name": "ร้านริมหาด", "types": ["restaurant"], "primary_type": "ร้านอาหาร",
            "rating": 4.5, "rating_count": 120, "province": "ชลบุรี", "lat": 12.9050, "lng": 100.8655, **kw}


def test_food_item_kind_and_distance():
    item = food_item(_doc(), LAT, LNG)
    assert item["kind"] == "restaurant" and 0 < item["distance_km"] < 0.2
    assert food_item(_doc(types=["coffee_shop"]), LAT, LNG)["kind"] == "cafe"
    assert food_item(_doc(types=[], primary_type="คาเฟ่"), LAT, LNG)["kind"] == "cafe"


def test_temples_and_markets_are_not_shops():
    assert is_shop(_doc())
    assert not is_shop(_doc(name="วัดหนองอ้อ"))
    assert not is_shop(_doc(primary_type="ตลาด"))
    assert not is_shop(_doc(name=""))


def _db_ok() -> bool:
    try:
        MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=1500).admin.command("ping")
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _db_ok(), reason="MongoDB required")
def test_food_near_api():
    from app.main import app
    from app.services.auth import require_user

    with TestClient(app) as c:
        assert c.get("/api/food/near", params={"lat": LAT, "lng": LNG}).status_code == 401
        app.dependency_overrides[require_user] = lambda: {"_id": "test"}
        try:
            r = c.get("/api/food/near", params={"lat": LAT, "lng": LNG, "radius_km": 10})
            assert r.status_code == 200
            items = r.json()["items"]
            assert all(i["distance_km"] <= 10 for i in items)
            assert [i["distance_km"] for i in items] == sorted(i["distance_km"] for i in items)
            assert not any(i["name"].startswith("วัด") for i in items)
            cafes = c.get("/api/food/near", params={"lat": LAT, "lng": LNG, "radius_km": 10, "kind": "cafe"}).json()["items"]
            assert all(i["kind"] == "cafe" for i in cafes)
            assert c.get("/api/food/near", params={"lat": 40, "lng": LNG}).status_code == 422  # outside Thailand
        finally:
            app.dependency_overrides.pop(require_user, None)
