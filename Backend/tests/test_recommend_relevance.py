"""Ticking an interest must return only places of that kind, not just whatever is closest."""
import numpy as np
import pandas as pd
import scipy.sparse as sp

from ml.interests import interest_match
from ml.recommender import Recommender

NEAR_OTHER, NEAR_WEAK, FAR_SEA = "near_other", "near_weak", "far_sea"
DISTANCES = {NEAR_OTHER: 1.0, NEAR_WEAK: 1.0, FAR_SEA: 100.0}
NAMES = {NEAR_OTHER: "ตึกสูงกลางเมือง", NEAR_WEAK: "หาดเล็ก", FAR_SEA: "หาดใหญ่โต Beach"}


def _recommender():
    ids = [NEAR_OTHER, NEAR_WEAK, FAR_SEA]
    # feature f1 means "sea": cosine with the sea query is the second column.
    # NEAR_OTHER's reviews mention the sea, but it is not a sea place.
    X = sp.csr_matrix(np.array([[0.6, 0.8], [0.9, 0.436], [0.6, 0.8]], dtype=np.float32))

    class Vec:
        def get_feature_names_out(self):
            return np.array(["f0", "f1"])

        def transform(self, docs):  # typed text shares no terms with the profiles
            return sp.csr_matrix((len(docs), 2), dtype=np.float32)

    sea = sp.csr_matrix(np.array([[0.0, 1.0]], dtype=np.float32))
    model = {"vectorizer": Vec(), "matrix": X, "place_ids": ids, "interest_vectors": {"sea": sea}}
    sig = pd.DataFrame([
        {"place_id": p, "name": NAMES[p].replace("หาดใหญ่โต", "ชายหาดโต"), "province": "ชลบุรี", "province_en": "x", "primary_type": "t", "types": [],
         "rating": 4.5, "rating_count": 10, "is_accommodation": False, "quality_score": 0.5, "sentiment_score": 0.5,
         "popularity_score": 0.5, "sent_n": 0, "sent_pos_share": None, "best_aspect": None}
        for p in ids
    ])
    return Recommender(model, sig)


def _rank(rec, **kw):
    results, total = rec.rank(candidate_ids=list(DISTANCES), distances_km=DISTANCES, radius_km=150, **kw)
    return [r.place_id for r in results], total


def test_interest_drops_places_that_do_not_match():
    ids, total = _rank(_recommender(), interests=["sea"])
    assert NEAR_OTHER not in ids and total == 2


def test_strong_match_far_away_beats_weak_match_nearby():
    assert _rank(_recommender(), interests=["sea"])[0][0] == FAR_SEA


def test_nothing_asked_for_still_ranks_by_distance():
    ids, total = _rank(_recommender(), interests=[])
    assert total == 3 and ids[-1] == FAR_SEA


def test_personal_query_vector_is_not_filtered():
    rec = _recommender()
    _, total = _rank(rec, interests=[], query_vector=rec.interest_vecs["sea"])
    assert total == 3


def test_admin_rename_updates_the_interest_match():
    rec = _recommender()
    rec.update_signals(NEAR_OTHER, {"name": "ชายหาดใหม่"})
    assert NEAR_OTHER in _rank(rec, interests=["sea"])[0]


def _match(interest, name, province="ชลบุรี", ptype="สถานที่ท่องเที่ยว", types=()):
    return interest_match(interest, name, province, ptype, list(types))


def test_sea_needs_a_coast():
    assert _match("sea", "หาดบางแสน")
    assert _match("sea", "Koh Larn Nual Beach")
    assert not _match("sea", "ม่อนเกาะดอย", province="เชียงใหม่")  # inland
    assert not _match("sea", "Sky Beach Cafe", province="เชียงใหม่")


def test_names_that_only_look_like_a_match():
    assert not _match("sea", "ตลาดกิมหยง หาดใหญ่", province="สงขลา")   # a city
    assert not _match("sea", "ทะเลสาบโอโซน", province="กรุงเทพมหานคร")  # a lake
    assert not _match("sea", "วัดเกาะวังไทร")
    assert not _match("culture", "ป้ายยินดีต้อนรับสู่จังหวัดชัยนาท")  # จังหวัด contains วัด
    assert not _match("mountain", "ภูเก็ต เอทีวี ทัวร์", province="ภูเก็ต")
    assert not _match("mountain", "สวนแม่หม่อน")
    assert not _match("cafe", "ตึกคิงเพาเวอร์ มหานคร", province="กรุงเทพมหานคร")


def test_type_still_counts_without_a_telling_name():
    assert _match("culture", "พระบรมมหาราชวัง", ptype="ปราสาท", types=["historical_landmark"])
    assert _match("cafe", "บ้านสวนริมน้ำ", ptype="ร้านกาแฟ")


# ------------------------------------------------------------------ personal profiles
def test_history_is_split_by_taste():
    rec = _recommender()
    # NEAR_WEAK / FAR_SEA are sea places, NEAR_OTHER fits no interest
    groups = rec.history_groups({FAR_SEA: 3.0, NEAR_WEAK: 1.0, NEAR_OTHER: 2.0})
    assert [k for k, _ in groups] == ["sea", None]
    assert set(groups[0][1]) == {FAR_SEA, NEAR_WEAK}


def test_small_taste_rides_with_the_biggest_group():
    groups = _recommender().history_groups({FAR_SEA: 9.0, NEAR_OTHER: 1.0})
    assert len(groups) == 1 and set(groups[0][1]) == {FAR_SEA, NEAR_OTHER}


def test_dismissed_places_push_their_terms_down():
    rec = _recommender()
    liked = rec.profile_vector({NEAR_WEAK: 1.0}).toarray()[0]
    with_dislike = rec.profile_vector({NEAR_WEAK: 1.0, FAR_SEA: -2.0}).toarray()[0]
    assert with_dislike[1] < liked[1]  # the "sea" term (f1) weighs less after dismissing the strongest sea place
    assert rec.profile_vector({FAR_SEA: -2.0}) is None  # only dislikes: no profile, fall back to popular


def test_matching_ids_ignores_location():
    rec = _recommender()
    assert set(rec.matching_ids(["sea"], None)) == {NEAR_WEAK, FAR_SEA}
    assert rec.matching_ids([], None) is None


# ---- typing a place's name puts that place first
from ml.recommender import name_match_score, normalize_name  # noqa: E402


def test_name_match_score_prefers_the_place_itself():
    temple = normalize_name("วัดพระศรีรัตนศาสดาราม (วัดพระแก้ว)")
    shop = normalize_name("ร้านอาหารใกล้วัดพระแก้ว ท่าช้าง ฝั่งพระนคร")
    assert name_match_score(normalize_name("Wat Pho"), "wat pho") == 1.0
    assert name_match_score(temple, "วัดพระแก้ว") > name_match_score(shop, "วัดพระแก้ว") > 0.6
    assert name_match_score(normalize_name("วัดโพธิ์"), "วัดโพธิ์ กรุงเทพ") == 0.5  # query contains the name
    assert name_match_score(normalize_name("Bangkok Elephant Park"), "elephant bangkok") == 0.5
    assert name_match_score(normalize_name("หาดจอมเทียน"), "น้ำตก") == 0.0
    assert name_match_score(normalize_name("หาดจอมเทียน"), " ") == 0.0


def test_typed_name_ranks_first_even_against_better_content_matches():
    rec = _recommender()
    # NEAR_WEAK ("หาดเล็ก") is the weakest content match and gets no help from distance here
    ids, total = rec.rank(interests=["sea"], q="หาดเล็ก", candidate_ids=list(DISTANCES))
    assert ids_first(ids) == NEAR_WEAK


def test_typed_name_is_found_even_without_content_match():
    rec = _recommender()
    results, total = rec.rank(interests=[], q="ตึกสูงกลางเมือง", candidate_ids=list(DISTANCES))
    assert results and results[0].place_id == NEAR_OTHER and "ชื่อสถานที่ตรงกับ" in results[0].reasons[0]
    assert NEAR_OTHER in rec.matching_ids([], "ตึกสูงกลางเมือง")


def ids_first(results):
    return results[0].place_id


def test_short_generic_names_do_not_match_longer_queries():
    assert name_match_score(normalize_name("เกาะ"), "เกาะล้าน") == 0.0
    assert name_match_score(normalize_name("Bangkok"), "Bangkok Elephant Park") == 0.0


def test_name_plus_province_still_matches():
    assert name_match_score(normalize_name("ดอยสุเทพ"), "ดอยสุเทพ เชียงใหม่") == 0.5
