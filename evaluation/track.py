# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["mlflow-skinny==3.18.2", "sqlalchemy>=2,<3", "alembic>=1,<2"]
# ///
"""Import aggregate workflow benchmark results into a local SQLite MLflow store."""

import argparse
import json
import os
import re
from hashlib import sha256
from pathlib import Path

METRICS = (
    "questions",
    "passed",
    "correct_routes",
    "recall_at_k",
    "reciprocal_rank_at_k",
    "citation_precision",
    "citation_recall",
    "abstention_accuracy",
    "faithfulness",
    "median_latency_ms",
)


def aggregate(report):
    params = {
        "dataset_version": report["dataset_version"],
        "dataset_sha256": report["dataset_sha256"],
        "variant": report["variant"],
        "model": report["ollama"]["model"],
        "model_digest": report["ollama"]["digest"],
        "evidence": report["ollama"].get("evidence", "quotes"),
        "answer_prompt": report["ollama"]["system_prompt_sha256"],
        "planner_prompt": report["planner_prompt_sha256"],
        "embedding_revision": report["embedding_model"]["revision"],
        "reranker_revision": report["reranker_model"]["revision"],
        "passage_limit": report["answer_passage_limit"],
    }
    for prefix, settings in [
        ("planner", report["planner_options"]),
        ("answer", report["ollama"]["generation_options"]),
    ]:
        for name in ("seed", "temperature", "num_ctx", "num_predict"):
            params[f"{prefix}_{name}"] = settings[name]
    summary = report["summary"]
    metrics = {name: summary[name] for name in METRICS if summary.get(name) is not None}
    metrics["pass_rate"] = summary["passed"] / summary["questions"]
    return params, metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--store", type=Path, default=Path(".atlas/tracking"))
    args = parser.parse_args()
    os.environ["MLFLOW_ENABLE_TELEMETRY"] = "false"
    os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
    from mlflow import MlflowClient

    root = args.store.resolve()
    root.mkdir(exist_ok=True, parents=True)
    client = MlflowClient(tracking_uri=f"sqlite:///{root / 'mlflow.db'}")
    experiment = client.get_experiment_by_name("atlas-workflow")
    eid = (
        experiment.experiment_id
        if experiment
        else client.create_experiment(
            "atlas-workflow", artifact_location=(root / "artifacts").as_uri()
        )
    )
    for path in args.reports:
        if not re.fullmatch(
            r"answers-v\d+-([a-z0-9]+-)?(masked|typed|ranked|extended)\.json",
            path.name,
        ):
            parser.error("Provide saved workflow reports only.")
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        params, metrics = aggregate(json.loads(data))
        existing = client.search_runs(
            [eid],
            filter_string=f"tags.report_hash = '{digest}' AND attributes.status = 'FINISHED'",
        )
        if existing:
            print("Already tracked", path.name)
            continue
        run = client.create_run(eid, run_name=path.stem, tags={"report_hash": digest})
        rid = run.info.run_id
        try:
            for key, value in params.items():
                client.log_param(rid, key, value)
            for key, value in metrics.items():
                client.log_metric(rid, key, value)
            saved = client.get_run(rid).data.metrics
            if saved != metrics:
                raise RuntimeError("Stored metrics differ from report")
        except Exception:
            client.set_terminated(rid, status="FAILED")
            raise
        client.set_terminated(rid)
        print(path.name, rid, metrics["pass_rate"])


if __name__ == "__main__":
    main()
