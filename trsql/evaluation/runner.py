"""Experiment runner: prompt -> inference -> extraction -> safe execution -> comparison -> persistence.

One *run* = (dataset, language, prompt configuration, model, generation config, evaluated id set).
Runs are stored under results/runs/<run_id>/ :
    run_meta.json      configuration snapshot, environment, timestamps, status, coverage
    predictions.jsonl  one line per attempt (append-only; the last attempt per question is authoritative)
    prompts.jsonl      exact prompt text, deduplicated by prompt hash
    metrics.json       computed by trsql.evaluation.metrics
Existing runs are never overwritten. A run with the same identity is resumed only with resume=True.
"""
from __future__ import annotations

import logging
import time
import traceback
from pathlib import Path

from trsql.database.comparator import compare_results, preview, requires_order
from trsql.database.executor import DATABASE_MISSING, MODEL_ERROR, SQL_EXTRACTION_ERROR, SUCCESS, SafeExecutor
from trsql.database.schema import extract_schema
from trsql.datasets.registry import db_path, load_dataset, load_exclusions, load_manifest
from trsql.evaluation.exact_match import native_structural_em, raw_string_match, spider_official_em
from trsql.evaluation.extract import extract_sql
from trsql.evaluation.gold_cache import GoldCache
from trsql.models.base import BaseModelAdapter, GenerationConfig, create_adapter
from trsql.prompting.builder import PromptBuilder
from trsql.prompting.few_shot import load_pool
from trsql.utils.config import load_model_config, resolve_path, stable_hash
from trsql.utils.io import append_jsonl, read_json, read_jsonl, write_json
from trsql.utils.repro import git_state, now_iso, system_info

log = logging.getLogger("trsql.runner")

INFRA_STATUSES = {MODEL_ERROR}


class RunExistsError(RuntimeError):
    pass


class BlockedError(RuntimeError):
    pass


def select_records(cfg: dict, dataset: str) -> list[dict]:
    records = load_dataset(cfg, dataset)
    exp = cfg["experiment"]
    ids = exp.get("ids")
    if exp.get("id_file"):
        data = read_json(resolve_path(exp["id_file"]))
        ids = data.get(dataset, data) if isinstance(data, dict) else data
    if ids:
        wanted = set(ids)
        records = [r for r in records if r["id"] in wanted]
        missing = wanted - {r["id"] for r in records}
        if missing:
            raise ValueError(f"ids not found in {dataset}: {sorted(missing)[:10]}")
    records = sorted(records, key=lambda r: r["id"])
    if exp.get("limit"):
        records = records[: int(exp["limit"])]
    return records


def run_identity(cfg: dict, dataset: str, language: str, model_cfg: dict, records: list[dict]) -> tuple[str, dict]:
    identity = {
        "dataset": dataset,
        "dataset_version": load_manifest(cfg).get("dataset_version"),
        "language": language,
        "prompt": cfg["prompt"],
        "generation": cfg["generation"],
        "evaluation": {k: cfg["evaluation"][k] for k in ("timeout_seconds", "max_result_rows", "float_digits",
                                                          "allow_column_permutation")},
        "model": {k: v for k, v in model_cfg.items() if k not in ("notes", "candidate_info")},
        "question_ids_hash": stable_hash(sorted(r["id"] for r in records)),
        "n_questions": len(records),
    }
    p = cfg["prompt"]
    method = p["method"] + (f"-k{p.get('few_shot_k')}" if p.get("few_shot_k") else "")
    rid = (f"{cfg['experiment']['name']}__{dataset}__{language}__{method}__{model_cfg['name']}__"
           f"{stable_hash(identity, 10)}")
    return rid, identity


class Runner:
    def __init__(self, cfg: dict, adapter: BaseModelAdapter | None = None, model_cfg: dict | None = None):
        self.cfg = cfg
        self.model_cfg = model_cfg or load_model_config(cfg["model"])
        self.adapter = adapter or create_adapter(self.model_cfg)
        ev = cfg["evaluation"]
        self.executor = SafeExecutor(timeout_s=ev["timeout_seconds"], max_rows=ev["max_result_rows"],
                                     isolation=ev.get("isolation", "inprocess"))
        self.results_dir = resolve_path(cfg["paths"]["results_dir"])
        self.gold_cache = GoldCache(self.results_dir / "cache" / "gold", self.executor,
                                    load_manifest(cfg).get("dataset_version"))
        self._loaded = False

    def _ensure_loaded(self):
        if not self._loaded:
            self.adapter.load()
            self._loaded = True

    def close(self):
        if self._loaded:
            self.adapter.unload()
            self._loaded = False
        self.executor.close()

    # ------------------------------------------------------------------
    def run(self, dataset: str, language: str, resume: bool = False, retry_infra: bool = False,
            progress: bool = True) -> Path:
        cfg = self.cfg
        records = select_records(cfg, dataset)
        if not records:
            raise ValueError("no records selected")
        if language not in cfg["datasets"][dataset]["languages"]:
            raise ValueError(f"{dataset} has no {language} questions")
        missing_dbs = sorted({r["db_id"] for r in records if not db_path(cfg, dataset, r["db_id"]).is_file()})
        if missing_dbs:
            raise BlockedError(f"BLOCKED: {dataset} databases not found: {missing_dbs} (expected "
                               f"{db_path(cfg, dataset, missing_dbs[0])}). No run was created.")
        run_id, identity = run_identity(cfg, dataset, language, self.model_cfg, records)
        run_dir = self.results_dir / "runs" / run_id
        pred_path = run_dir / "predictions.jsonl"
        done: dict[str, dict] = {}
        if run_dir.exists() and pred_path.exists():
            meta = read_json(run_dir / "run_meta.json")
            if meta.get("identity_hash") != stable_hash(identity):
                raise RunExistsError(f"{run_dir} exists with an incompatible configuration")
            if not resume:
                raise RunExistsError(f"{run_dir} already exists. Use --resume to continue it; "
                                     f"results are never overwritten.")
            for p in read_jsonl(pred_path):
                done[p["question_id"]] = p
        run_dir.mkdir(parents=True, exist_ok=True)
        meta = {
            "run_id": run_id, "experiment": cfg["experiment"]["name"], "dataset": dataset, "language": language,
            "prompt_method": cfg["prompt"]["method"], "few_shot_k": cfg["prompt"].get("few_shot_k") or 0,
            "model_name": self.model_cfg["name"], "is_control": self.adapter.is_control,
            "identity": identity, "identity_hash": stable_hash(identity),
            "config_snapshot": cfg, "expected_n": len(records),
            "exclusions": load_exclusions(cfg, dataset),
            "started": now_iso(), "finished": None, "status": "running",
            "environment": system_info(include_slow=not self.adapter.is_control),
            "code": git_state(), "resumed_from_n": len(done),
        }
        if (run_dir / "run_meta.json").exists():
            old = read_json(run_dir / "run_meta.json")
            meta["started"] = old.get("started", meta["started"])
            meta["history"] = old.get("history", []) + [{"resumed": now_iso(), "previous_status": old.get("status")}]
        write_json(run_dir / "run_meta.json", meta)

        todo = [r for r in records if r["id"] not in done
                or (retry_infra and done[r["id"]].get("prediction_status") in INFRA_STATUSES)]
        log.info("run %s: %d total, %d already done, %d to do", run_id, len(records), len(records) - len(todo),
                 len(todo))
        builder = self._builder(dataset)
        gen = GenerationConfig.from_dict(cfg["generation"])
        known_prompts = set()
        if (run_dir / "prompts.jsonl").exists():
            known_prompts = {p["prompt_hash"] for p in read_jsonl(run_dir / "prompts.jsonl")}
        status = "complete"
        try:
            if todo:
                self._ensure_loaded()
                meta["model"] = self.adapter.describe()
                write_json(run_dir / "run_meta.json", meta)
            bs = max(1, int(gen.batch_size))
            t0 = time.perf_counter()
            for i in range(0, len(todo), bs):
                chunk = todo[i:i + bs]
                preds = self._predict_chunk(chunk, dataset, language, builder, gen, run_id, known_prompts, run_dir,
                                            done)
                for p in preds:
                    append_jsonl(pred_path, p)
                    done[p["question_id"]] = p
                if progress:
                    n = min(i + bs, len(todo))
                    el = time.perf_counter() - t0
                    print(f"[{run_id[:60]}] {n}/{len(todo)}  elapsed {el:.0f}s  eta {el / n * (len(todo) - n):.0f}s",
                          flush=True)
        except KeyboardInterrupt:
            status = "incomplete"
            raise
        except Exception:
            status = "incomplete"
            meta["last_error"] = traceback.format_exc()[-2000:]
            raise
        finally:
            final = {qid: p for qid, p in done.items()}
            infra = sum(1 for p in final.values() if p.get("prediction_status") in INFRA_STATUSES)
            meta.update({"finished": now_iso(), "completed_n": len(final), "infra_failures": infra,
                         "status": status if len(final) == len(records) else "incomplete"})
            write_json(run_dir / "run_meta.json", meta)
            from trsql.evaluation.metrics import compute_run_metrics
            try:
                write_json(run_dir / "metrics.json", compute_run_metrics(run_dir, cfg))
            except Exception as e:  # noqa: BLE001
                log.warning("metrics failed: %s", e)
        return run_dir

    # ------------------------------------------------------------------
    def _builder(self, dataset: str) -> PromptBuilder:
        pool = None
        if int(self.cfg["prompt"].get("few_shot_k") or 0) > 0:
            pool = load_pool(self.cfg)
        return PromptBuilder(self.cfg["prompt"], lambda db_id: db_path(self.cfg, dataset, db_id), pool,
                             example_db_path_fn=lambda db_id: db_path(self.cfg, "spider_500", db_id))

    def _predict_chunk(self, chunk, dataset, language, builder, gen, run_id, known_prompts, run_dir, done):
        prompts, ready, out = [], [], []
        for r in chunk:
            dbp = db_path(self.cfg, dataset, r["db_id"])
            if not dbp.is_file():
                out.append(self._record(r, dataset, language, run_id, None, None, done,
                                        status=DATABASE_MISSING, error=f"database not found: {r['db_id']}"))
                continue
            prompt = builder.build(r, language)
            if prompt.hash not in known_prompts:
                append_jsonl(run_dir / "prompts.jsonl", {"prompt_hash": prompt.hash, "text": prompt.text})
                known_prompts.add(prompt.hash)
            prompts.append(prompt)
            ready.append(r)
        if ready:
            outputs = self._generate_with_retries([p.text for p in prompts], gen, ready)
            for r, p, o in zip(ready, prompts, outputs):
                out.append(self._record(r, dataset, language, run_id, p, o, done))
        return out

    def _generate_with_retries(self, texts, gen, records):
        outputs = self.adapter.generate_batch(texts, gen, records)
        retries = int(self.cfg["evaluation"].get("max_infra_retries", 2))
        for attempt in range(retries):
            bad = [i for i, o in enumerate(outputs) if not o.ok]
            if not bad:
                break
            time.sleep(2 ** attempt)
            for i in bad:  # infrastructure errors only; semantically wrong outputs are never retried
                outputs[i] = self.adapter.generate(texts[i], gen, records[i])
                outputs[i].meta["infra_retry"] = attempt + 1
        return outputs

    def _record(self, r, dataset, language, run_id, prompt, out, done, status=None, error=None) -> dict:
        ev = self.cfg["evaluation"]
        prev = done.get(r["id"])
        rec = {
            "prediction_id": f"{run_id}::{r['id']}::{(prev or {}).get('attempt', 0) + 1}",
            "experiment_id": run_id, "question_id": r["id"], "dataset": dataset, "db_id": r["db_id"],
            "language": language, "difficulty": r["difficulty"], "source_category": r.get("source_category"),
            "tags": r.get("tags", []),
            "model_id": self.model_cfg.get("model_id"), "model_name": self.model_cfg["name"],
            "model_revision": self.model_cfg.get("model_revision"), "backend": self.model_cfg.get("backend"),
            "quantization": self.model_cfg.get("quantization"), "is_control": self.adapter.is_control,
            "prompt_method": self.cfg["prompt"]["method"], "few_shot_k": self.cfg["prompt"].get("few_shot_k") or 0,
            "few_shot_ids": prompt.few_shot_ids if prompt else [], "prompt_hash": prompt.hash if prompt else None,
            "attempt": (prev or {}).get("attempt", 0) + 1, "timestamp": now_iso(),
            "raw_model_output": None, "predicted_sql": None, "extraction_status": None, "extraction_flags": [],
            "gold_sql": r["gold_sql"], "prediction_status": None, "execution_status": None,
            "execution_correct": False, "execution_correct_colperm": False, "comparison_reason": None,
            "order_sensitive": None, "gold_execution_status": None,
            "spider_official_em": None, "native_structural_em": None, "native_structural_em_novalue": None,
            "raw_string_match": False, "em_error": None,
            "inference_latency_ms": None, "sql_execution_latency_ms": None, "input_tokens": None,
            "output_tokens": None, "error_type": None, "error_message": None,
            "gold_result_preview": None, "predicted_result_preview": None, "model_meta": {},
        }
        if status == DATABASE_MISSING:
            rec.update({"prediction_status": DATABASE_MISSING, "execution_status": DATABASE_MISSING,
                        "execution_correct": None, "error_type": DATABASE_MISSING, "error_message": error})
            return rec
        rec.update({"raw_model_output": out.text, "inference_latency_ms": out.latency_ms,
                    "input_tokens": out.input_tokens, "output_tokens": out.output_tokens,
                    "model_meta": {k: v for k, v in out.meta.items() if k != "thinking"}})
        if out.meta.get("thinking"):
            rec["model_meta"]["thinking_chars"] = len(out.meta["thinking"])
        if not out.ok:
            rec.update({"prediction_status": MODEL_ERROR, "execution_status": MODEL_ERROR, "error_type": MODEL_ERROR,
                        "error_message": out.error_message})
            return rec
        ex = extract_sql(out.text)
        rec.update({"predicted_sql": ex.sql, "extraction_status": ex.status, "extraction_flags": ex.flags})
        dbp = db_path(self.cfg, dataset, r["db_id"])
        gold = self.gold_cache.get(dbp, r["gold_sql"])
        rec["gold_execution_status"] = gold.status
        rec["gold_result_preview"] = preview(gold.rows, gold.columns) if gold.ok else gold.error_message
        if ex.sql is None:
            rec.update({"prediction_status": "success", "execution_status": SQL_EXTRACTION_ERROR,
                        "error_type": SQL_EXTRACTION_ERROR, "error_message": ex.status})
        else:
            res = self.executor.execute(dbp, ex.sql)
            rec.update({"prediction_status": "success", "execution_status": res.status,
                        "sql_execution_latency_ms": res.execution_time_ms,
                        "error_type": res.error_type, "error_message": res.error_message,
                        "predicted_result_preview": preview(res.rows, res.columns) if res.ok else None})
            if res.ok and gold.ok:
                ordered = requires_order(r["gold_sql"])
                strict = compare_results(gold.rows, res.rows, ordered, ev["float_digits"], False,
                                         len(gold.columns), len(res.columns))
                perm = compare_results(gold.rows, res.rows, ordered, ev["float_digits"], True,
                                       len(gold.columns), len(res.columns))
                primary = perm if ev.get("allow_column_permutation") else strict
                rec.update({"execution_correct": primary.match, "execution_correct_colperm": perm.match,
                            "comparison_reason": primary.reason, "order_sensitive": ordered})
            elif not gold.ok:
                rec.update({"execution_correct": None, "comparison_reason": f"gold_failed:{gold.status}"})
        # exact match
        if ex.sql is not None and self.cfg["evaluation"].get("exact_match", True):
            rec["raw_string_match"] = raw_string_match(r["gold_sql"], ex.sql)
            try:
                schema = extract_schema(dbp, r["db_id"])
                if dataset.startswith("spider"):
                    em = spider_official_em(r["gold_sql"], ex.sql, schema, r["db_id"],
                                            str(resolve_path(self.cfg["paths"]["spider_tables"])))
                    rec.update({"spider_official_em": em["em"], "em_error": em["error"]})
                else:
                    em = native_structural_em(r["gold_sql"], ex.sql, schema)
                    rec.update({"native_structural_em": em["em"], "native_structural_em_novalue": em["em_novalue"],
                                "em_error": em["error"]})
            except Exception as e:  # noqa: BLE001
                rec["em_error"] = f"{type(e).__name__}: {e}"[:200]
        elif ex.sql is None:
            if dataset.startswith("spider"):
                rec["spider_official_em"] = False
            else:
                rec["native_structural_em"] = rec["native_structural_em_novalue"] = False
        return rec
