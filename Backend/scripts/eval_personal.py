"""Offline evaluation of the personal ("for you") recommendations. Read-only: writes nothing.

There are too few real users to measure on real behaviour yet, so this simulates users whose history
is a known mix of tastes, then checks what each profile method recommends:

  precision@k   share of the top k that fits one of the user's tastes
  coverage      share of users for whom every one of their tastes appears in the top k

Methods compared:
  popular       ignore history, most popular / best rated (what a brand-new user gets)
  single        one averaged profile of the whole history (the previous behaviour)
  grouped       one profile per taste, interleaved by weight (current behaviour)

Run from Backend/:  python -m scripts.eval_personal [--users 200] [--k 10]
"""
from __future__ import annotations

import argparse
import asyncio
import random
import sys

import numpy as np
from pymongo import AsyncMongoClient

from app.config import settings
from app.routers.activity import _for_you
from app.services.ml_service import ml_service
from ml.interests import INTERESTS

TASTE_MIXES = [("sea",), ("mountain",), ("culture",), ("sea", "cafe"), ("culture", "nature"), ("mountain", "cafe"),
               ("sea", "culture"), ("family", "nature")]


def _pool(rec, key):
    """Popular places of one taste, so simulated users click on places people actually visit."""
    idx = np.flatnonzero(rec.interest_masks[key] & rec.sig["present"].values & ~rec.sig["is_accommodation"].values)
    pop = np.nan_to_num(rec.sig["popularity_score"].values[idx].astype(float))
    return [rec.place_ids[i] for i in idx[np.argsort(-pop)][:300]]


def _fits(rec, pid, tastes):
    i = rec.index[pid]
    return [t for t in tastes if rec.interest_masks[t][i]]


async def evaluate(n_users: int, k: int, seed: int) -> dict:
    rec = ml_service.recommender
    rng = random.Random(seed)
    pools = {key: _pool(rec, key) for key in INTERESTS}
    scores = {m: {"precision": [], "coverage": []} for m in ("popular", "single", "grouped")}
    by_mix = {}
    for u in range(n_users):
        tastes = TASTE_MIXES[u % len(TASTE_MIXES)]
        # 8-12 clicks, split between the tastes (uneven on purpose: real people are not 50/50)
        n = rng.randint(8, 12)
        shares = [0.65, 0.35] if len(tastes) == 2 else [1.0]
        weights = {}
        for t, sh in zip(tastes, shares):
            for pid in rng.sample(pools[t], max(1, round(n * sh))):
                weights[pid] = rng.choice([1.0, 1.0, 3.0])  # views, sometimes a trip add
        seen = set(weights)

        popular, _ = rec.rank(interests=[], exclude_ids=seen, limit=k)
        single, _ = rec.rank(interests=[], query_vector=rec.profile_vector(weights), exclude_ids=seen, limit=k)
        grouped = [r for r, _ in await _for_you(rec, rec.history_groups(weights), weights, [], seen, k)]

        for name, res in (("popular", popular), ("single", single), ("grouped", grouped)):
            ids = [r.place_id for r in res][:k]
            hits = [_fits(rec, p, tastes) for p in ids]
            prec = sum(bool(h) for h in hits) / k
            cov = float(all(any(t in h for h in hits) for t in tastes))
            scores[name]["precision"].append(prec)
            scores[name]["coverage"].append(cov)
            by_mix.setdefault((tastes, name), []).append((prec, cov))

    summary = {m: {"precision@k": round(float(np.mean(v["precision"])), 3), "coverage": round(float(np.mean(v["coverage"])), 3)}
               for m, v in scores.items()}
    mixes = {"+".join(t): {m: {"precision@k": round(float(np.mean([p for p, _ in by_mix[(t, m)]])), 3),
                               "coverage": round(float(np.mean([c for _, c in by_mix[(t, m)]])), 3)}
                           for m in scores}
             for t in TASTE_MIXES}
    return {"users": n_users, "k": k, "overall": summary, "by_taste_mix": mixes}


async def _run(args) -> dict:
    client = AsyncMongoClient(settings.mongodb_uri)
    try:
        await ml_service.load(client[settings.mongodb_db])
        if not ml_service.ready:
            sys.exit(f"ML not ready: {ml_service.error}")
        return await evaluate(args.users, args.k, args.seed)
    finally:
        await client.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=200)
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    res = asyncio.run(_run(args))

    print(f"Simulated users: {res['users']}   k = {res['k']}\n")
    print(f"{'method':<10}{'precision@k':>14}{'coverage':>12}")
    for m, v in res["overall"].items():
        print(f"{m:<10}{v['precision@k']:>14.3f}{v['coverage']:>12.3f}")
    print("\nBy taste mix (precision@k / coverage):")
    for mix, ms in res["by_taste_mix"].items():
        row = "   ".join(f"{m} {v['precision@k']:.2f}/{v['coverage']:.2f}" for m, v in ms.items())
        print(f"  {mix:<16}{row}")


if __name__ == "__main__":
    main()
