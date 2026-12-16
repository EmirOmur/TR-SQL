"""Locate processed datasets and SQLite databases."""
from __future__ import annotations

from pathlib import Path

from trsql.utils.config import resolve_path
from trsql.utils.io import read_json, read_jsonl


def processed_path(cfg: dict, dataset: str) -> Path:
    return resolve_path(cfg["paths"]["processed_dir"]) / f"{dataset}.jsonl"


def load_dataset(cfg: dict, dataset: str) -> list[dict]:
    p = processed_path(cfg, dataset)
    if not p.exists():
        raise FileNotFoundError(f"{p} not found; run `python -m trsql prepare` first")
    return read_jsonl(p)


def db_dir(cfg: dict, dataset: str) -> Path:
    key = "spider_db_dir" if dataset.startswith("spider") else "native_db_dir"
    return resolve_path(cfg["paths"][key])


def db_path(cfg: dict, dataset: str, db_id: str) -> Path:
    return db_dir(cfg, dataset) / db_id / f"{db_id}.sqlite"


def load_manifest(cfg: dict) -> dict:
    p = resolve_path(cfg["paths"]["processed_dir"]) / "dataset_manifest.json"
    return read_json(p) if p.exists() else {}


def load_exclusions(cfg: dict, dataset: str) -> dict:
    """Versioned, human-created exclusion manifest: data/exclusions/<dataset>.json.

    Format: {"version": "...", "created": "...", "excluded": [{"id": ..., "reason": ..., "reviewer": ...}]}
    Missing file => no exclusions.
    """
    p = resolve_path(cfg["paths"]["exclusions_dir"]) / f"{dataset}.json"
    if not p.exists():
        return {"version": None, "excluded": []}
    return read_json(p)
