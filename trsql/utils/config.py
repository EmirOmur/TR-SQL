"""Configuration loading, merging, CLI overrides and stable hashing."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

import yaml

from trsql import ROOT

DEFAULT_CONFIG = ROOT / "configs" / "default.yaml"


def load_yaml(path: Path | str) -> dict:
    path = resolve_path(path)
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config {path} must be a mapping")
    return data


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _parse_scalar(text: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError:
        return text


def apply_overrides(cfg: dict, overrides: Iterable[str] | None) -> dict:
    """Apply `a.b.c=value` overrides (value parsed as YAML scalar)."""
    cfg = copy.deepcopy(cfg)
    for item in overrides or []:
        if "=" not in item:
            raise ValueError(f"Override must look like key.path=value, got {item!r}")
        key, raw = item.split("=", 1)
        node = cfg
        parts = key.strip().split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
            if not isinstance(node, dict):
                raise ValueError(f"Cannot override {key}: {p} is not a mapping")
        node[parts[-1]] = _parse_scalar(raw)
    return cfg


def load_config(experiment: Path | str | None = None, overrides: Iterable[str] | None = None) -> dict:
    cfg = load_yaml(DEFAULT_CONFIG)
    if experiment:
        cfg = deep_merge(cfg, load_yaml(experiment))
    return apply_overrides(cfg, overrides)


def load_model_config(name_or_path: str) -> dict:
    p = Path(name_or_path)
    if p.suffix not in (".yaml", ".yml"):
        p = ROOT / "configs" / "models" / f"{name_or_path}.yaml"
    cfg = load_yaml(p)
    cfg.setdefault("name", p.stem)
    return cfg


def resolve_path(path: Path | str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else (ROOT / p)


def stable_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def stable_hash(obj: Any, length: int = 16) -> str:
    return hashlib.sha256(stable_json(obj).encode("utf-8")).hexdigest()[:length]


def file_sha256(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
