"""Gold SQL result cache keyed by (dataset version, db sha256, gold SQL, execution config)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from trsql.database.executor import ExecutionResult, SafeExecutor
from trsql.utils.config import file_sha256, stable_hash

_DB_HASH: dict[tuple, str] = {}


def db_sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    st = os.stat(path)
    key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    if key not in _DB_HASH:
        _DB_HASH[key] = file_sha256(path)
    return _DB_HASH[key]


class GoldCache:
    def __init__(self, cache_dir: Path, executor: SafeExecutor, dataset_version: str | None):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.executor = executor
        self.dataset_version = dataset_version
        self._mem: dict[str, ExecutionResult] = {}

    def key(self, db_path: Path, sql: str) -> str:
        return stable_hash({"dataset_version": self.dataset_version, "db_sha256": db_sha256(db_path),
                            "sql": sql, "exec": self.executor.config()}, 24)

    def get(self, db_path: Path, sql: str) -> ExecutionResult:
        k = self.key(db_path, sql)
        if k in self._mem:
            return self._mem[k]
        f = self.dir / f"{k}.json"
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8"))
            d["rows"] = [tuple(r) for r in d["rows"]]
            res = ExecutionResult(**d)
        else:
            res = self.executor.execute(db_path, sql)
            if res.status not in ("DATABASE_MISSING",):
                try:
                    f.write_text(json.dumps(res.to_dict(include_rows=True), ensure_ascii=False, default=_enc),
                                 encoding="utf-8")
                except (TypeError, ValueError):
                    pass  # unserializable values (e.g. blobs): keep in memory only
        self._mem[k] = res
        return res


def _enc(v):
    if isinstance(v, bytes):
        raise TypeError("bytes not cacheable")
    return str(v)
