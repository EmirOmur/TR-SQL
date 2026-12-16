"""Deterministic pilot selection: 30 Spider ids (same ids in EN and TR) + 20 native ids."""
from __future__ import annotations

import hashlib
from collections import defaultdict

from trsql.datasets.registry import load_dataset
from trsql.utils.config import resolve_path
from trsql.utils.io import write_json
from trsql.utils.repro import now_iso


def _key(seed: int, rid: str) -> str:
    return hashlib.sha256(f"{seed}:{rid}".encode()).hexdigest()


def stratified_pick(records: list[dict], n: int, strata_key, seed: int) -> list[str]:
    """Round-robin over strata (sorted), within a stratum prefer unseen db_ids, order by seeded hash."""
    groups = defaultdict(list)
    for r in records:
        groups[strata_key(r)].append(r)
    for g in groups.values():
        g.sort(key=lambda r: _key(seed, r["id"]))
    picked, used_db = [], set()
    keys = sorted(groups)
    while len(picked) < n and any(groups.values()):
        for k in keys:
            if len(picked) >= n or not groups[k]:
                continue
            g = groups[k]
            idx = next((i for i, r in enumerate(g) if r["db_id"] not in used_db), 0)
            r = g.pop(idx)
            picked.append(r["id"])
            used_db.add(r["db_id"])
            if len(used_db) >= len({x["db_id"] for x in records}):
                used_db.clear()
    return sorted(picked)


def make_pilot_manifest(cfg: dict, n_spider: int = 30, n_native: int = 20, seed: int = 42) -> dict:
    spider = load_dataset(cfg, "spider_500")
    native = load_dataset(cfg, "native_200")
    manifest = {
        "created": now_iso(), "seed": seed,
        "policy": "Spider: round-robin over official difficulty, preferring unseen databases; "
                  "Native: round-robin over category A-E, preferring unseen databases. "
                  "Infrastructure validation only; do not tune prompts on pilot results.",
        "spider_500": stratified_pick(spider, n_spider, lambda r: r["difficulty"], seed),
        "native_200": stratified_pick(native, n_native, lambda r: r["source_category"], seed),
    }
    write_json(resolve_path(cfg["paths"]["processed_dir"]) / "pilot_manifest.json", manifest)
    return manifest
