"""Unified command line: python -m trsql <command> [options]."""
from __future__ import annotations

import argparse
import json
import logging
import sys

from trsql.utils.config import apply_overrides, load_config, load_model_config, resolve_path


def _cfg(args) -> dict:
    cfg = load_config(getattr(args, "config", None), getattr(args, "set", None))
    for attr, key in [("dataset", "experiment.dataset"), ("prompt", "prompt.method"), ("model", "model"),
                      ("k", "prompt.few_shot_k"), ("limit", "experiment.limit"), ("name", "experiment.name"),
                      ("id_file", "experiment.id_file"), ("schema_format", "prompt.schema_format")]:
        v = getattr(args, attr, None)
        if v is not None:
            cfg = apply_overrides(cfg, [f"{key}={v}"])
    if getattr(args, "language", None):
        cfg["experiment"]["languages"] = [args.language]
    if getattr(args, "ids", None):
        cfg["experiment"]["ids"] = [x.strip() for x in args.ids.split(",") if x.strip()]
    if cfg["prompt"]["method"] == "few_shot" and not cfg["prompt"].get("few_shot_k"):
        cfg["prompt"]["few_shot_k"] = 3
    return cfg


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def cmd_system_info(args):
    from trsql.utils.io import write_json
    from trsql.utils.repro import system_info
    info = system_info()
    write_json(resolve_path("reports/system_info.json"), info)
    _print(info)


def cmd_prepare(args):
    from trsql.datasets.converter import prepare
    cfg = _cfg(args)
    r = prepare(cfg)
    m = r["manifest"]
    _print({"dataset_version": m["dataset_version"],
            "counts": {k: v["n_questions"] for k, v in m["datasets"].items()},
            "issue_counts": {k: r["audit"][k]["issue_counts"] for k in ("spider_500", "native_200")},
            "outputs": ["data/processed/spider_500.jsonl", "data/processed/native_200.jsonl",
                        "data/processed/dataset_manifest.json", "reports/dataset_audit.md"]})


def cmd_validate(args):
    from trsql.datasets.validator import validate
    cfg = _cfg(args)
    ds = ["spider_500", "native_200"] if args.dataset in (None, "all") else [args.dataset]
    out = validate(cfg, ds)
    _print({"summary": out["summary"], "unavailable_databases": [d for d in out["databases"] if not d["readable"]]})


def cmd_build_fewshot(args):
    from trsql.prompting.few_shot import audit_pool, build_pool, save_pool
    from trsql.utils.io import read_json, read_jsonl
    cfg = _cfg(args)
    recs = read_jsonl(resolve_path("data/processed/spider_500.jsonl")) + \
        read_jsonl(resolve_path("data/processed/native_200.jsonl"))
    tr_path = resolve_path("data/few_shot/translations_tr.json")
    trans = {k: v for k, v in read_json(tr_path).items() if not k.startswith("_")} if tr_path.exists() else {}
    pool = build_pool(cfg, recs, seed=args.seed, existing_translations=trans)
    problems = audit_pool(pool, recs)
    if problems:
        raise SystemExit("few-shot leakage problems: " + "; ".join(problems))
    p = save_pool(cfg, pool)
    _print({"pool": str(p), "ids": [x["id"] for x in pool], "leakage_problems": problems,
            "translation_status": {x["id"]: x["translation_status"] for x in pool}})


def cmd_pilot_select(args):
    from trsql.evaluation.pilot import make_pilot_manifest
    _print(make_pilot_manifest(_cfg(args), args.n_spider, args.n_native, args.seed))


def _run_all(cfg, args, methods=None, models=None):
    from trsql.evaluation.runner import Runner
    all_ds = getattr(args, "all_datasets", False) or cfg["experiment"]["dataset"] == "all"
    datasets = ["spider_500", "native_200"] if all_ds else [cfg["experiment"]["dataset"]]
    out = []
    for model in models or [cfg["model"]]:
        mcfg = load_model_config(model)
        runner = Runner(cfg, model_cfg=mcfg)
        try:
            for method in methods or [cfg["prompt"]["method"]]:
                runner.cfg = apply_overrides(cfg, [f"prompt.method={method}", f"model={model}"])
                for ds in datasets:
                    available = cfg["datasets"][ds]["languages"]
                    requested = cfg["experiment"].get("languages") or available
                    langs = [lg for lg in requested if lg in available]
                    if not langs:
                        logging.warning("%s has none of the requested languages %s; skipped", ds, requested)
                    for lang in langs:
                        try:
                            d = runner.run(ds, lang, resume=args.resume, retry_infra=args.retry_infra)
                        except Exception as e:  # noqa: BLE001
                            logging.error("run failed (%s/%s/%s/%s): %s", model, method, ds, lang, e)
                            out.append({"model": model, "method": method, "dataset": ds, "language": lang,
                                        "error": f"{type(e).__name__}: {e}"})
                            if args.fail_fast:
                                raise
                            continue
                        from trsql.utils.io import read_json
                        m = read_json(d / "metrics.json")
                        out.append({"run": d.name, "complete": m["complete"], "coverage": m["coverage"],
                                    "ex": m["overall"]["ex"], "valid_sql": m["overall"]["valid_sql_rate"],
                                    "status_counts": m["overall"]["execution_status_counts"], "warning": m["warning"]})
        finally:
            runner.close()
    _print(out)
    return out


def _exit_code(out) -> int:
    """Non-zero if any run raised (e.g. model server unreachable), so queues/scripts do not treat it as done."""
    return 1 if any("error" in o for o in out) else 0


def cmd_evaluate(args):
    cfg = _cfg(args)
    return _exit_code(_run_all(cfg, args))


def cmd_ablation(args):
    cfg = _cfg(args)
    ab = cfg.get("ablation", {})
    methods = ab.get("methods", ["zero_shot", "collation_aware", "schema_normalized", "combined"])
    models = [args.model] if args.model else ab.get("models", [cfg["model"]])
    return _exit_code(_run_all(cfg, args, methods=methods, models=models))


def cmd_sample_errors(args):
    from trsql.analysis.annotation import write_annotation_files
    _print(write_annotation_files(_cfg(args), args.size, args.seed, args.include_controls))


def cmd_agreement(args):
    from pathlib import Path

    from trsql.analysis.annotation import agreement
    res = agreement(Path(args.annotator_1), Path(args.annotator_2), resolve_path("reports"))
    _print(res)


def cmd_analyze(args):
    from trsql.analysis.report import build_report
    a = build_report(_cfg(args))
    _print({"n_runs": a["n_runs"], "n_real_runs": a["n_real_runs"], "figures": a.get("figures"),
            "outputs": ["reports/analysis.json", "reports/results_summary.md"]})


def cmd_report(args):
    cmd_analyze(args)


def cmd_semantics(args):
    from trsql.analysis.semantics import write_report
    d = write_report(resolve_path("reports/turkish_sql_semantics.md"))
    _print({"sqlite_version": d["sqlite_version"], "output": "reports/turkish_sql_semantics.md"})


def cmd_audit(args):
    """Automatic component inventory (the narrative audit lives in reports/repository_audit.md)."""
    from trsql.utils.repro import system_info
    checks = {
        "spider_dev": resolve_path("data/spider/dev.json").exists(),
        "spider_tables": resolve_path("data/spider/tables.json").exists(),
        "spider_train": resolve_path("data/spider/train_spider.json").exists(),
        "spider_databases": len(list(resolve_path("data/spider/database").glob("*/*.sqlite"))),
        "spider_test_suite_databases": resolve_path("data/spider/test_suite_database").exists(),
        "native_databases": sorted(p.parent.name for p in resolve_path("databases/native").glob("*/*.sqlite")),
        "processed_datasets": sorted(p.name for p in resolve_path("data/processed").glob("*.jsonl")),
        "few_shot_pool": resolve_path("data/few_shot/spider_train_fewshot.jsonl").exists(),
        "runs": len(list(resolve_path("results/runs").glob("*"))) if resolve_path("results/runs").exists() else 0,
    }
    _print({"checks": checks, "system": system_info()})


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m trsql", description="TR-SQL Turkish Text-to-SQL benchmark pipeline")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp, exp=True):
        sp.add_argument("--config", help="experiment YAML (merged over configs/default.yaml)")
        sp.add_argument("--set", action="append", help="override, e.g. --set prompt.schema_format=compact")
        if exp:
            sp.add_argument("--dataset", choices=["spider_500", "native_200", "all"])
            sp.add_argument("--language", choices=["en", "tr"])
            sp.add_argument("--prompt", choices=["zero_shot", "few_shot", "collation_aware", "schema_normalized",
                                                 "combined"])
            sp.add_argument("--k", type=int, help="few-shot examples (1, 3, 5)")
            sp.add_argument("--model", help="configs/models/<name>.yaml")
            sp.add_argument("--limit", type=int)
            sp.add_argument("--ids", help="comma-separated question ids")
            sp.add_argument("--id-file", dest="id_file")
            sp.add_argument("--name", help="experiment name")
            sp.add_argument("--resume", action="store_true", help="continue an existing run with identical config")
            sp.add_argument("--retry-infra", action="store_true", help="re-run predictions that failed with MODEL_ERROR")
            sp.add_argument("--fail-fast", action="store_true")
            sp.add_argument("--all-datasets", action="store_true")

    sp = sub.add_parser("system-info"); sp.set_defaults(func=cmd_system_info)
    sp = sub.add_parser("audit"); sp.set_defaults(func=cmd_audit)
    sp = sub.add_parser("prepare"); common(sp, False); sp.set_defaults(func=cmd_prepare)
    sp = sub.add_parser("validate"); common(sp, False)
    sp.add_argument("--dataset", default="all", choices=["spider_500", "native_200", "all"])
    sp.set_defaults(func=cmd_validate)
    sp = sub.add_parser("build-fewshot"); common(sp, False); sp.add_argument("--seed", type=int, default=42)
    sp.set_defaults(func=cmd_build_fewshot)
    sp = sub.add_parser("pilot-select"); common(sp, False)
    sp.add_argument("--n-spider", type=int, default=30); sp.add_argument("--n-native", type=int, default=20)
    sp.add_argument("--seed", type=int, default=42); sp.set_defaults(func=cmd_pilot_select)
    sp = sub.add_parser("evaluate"); common(sp); sp.set_defaults(func=cmd_evaluate)
    sp = sub.add_parser("ablation"); common(sp); sp.set_defaults(func=cmd_ablation)
    sp = sub.add_parser("sample-errors"); common(sp, False)
    sp.add_argument("--size", type=int, default=250); sp.add_argument("--seed", type=int, default=42)
    sp.add_argument("--include-controls", action="store_true", help="(testing only) include oracle/negative runs")
    sp.set_defaults(func=cmd_sample_errors)
    sp = sub.add_parser("agreement")
    sp.add_argument("--annotator-1", required=True); sp.add_argument("--annotator-2", required=True)
    sp.set_defaults(func=cmd_agreement)
    sp = sub.add_parser("analyze"); common(sp, False); sp.set_defaults(func=cmd_analyze)
    sp = sub.add_parser("report"); common(sp, False); sp.set_defaults(func=cmd_report)
    sp = sub.add_parser("semantics"); sp.set_defaults(func=cmd_semantics)
    return p


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    rc = args.func(args)
    return rc if isinstance(rc, int) else 0
