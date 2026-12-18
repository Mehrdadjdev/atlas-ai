import json

from evaluation.benchmark import ROOT
from evaluation.track import aggregate


def test_tracking_excludes_content_and_keeps_configuration():
    path = ROOT / "frontend/public/evaluation/answers-v6-extended.json"
    report = json.loads(path.read_bytes())
    params, metrics = aggregate(report)
    assert metrics["pass_rate"] == report["summary"]["passed"] / 24
    assert params["planner_num_predict"] == 1536
    assert params["answer_num_predict"] == 768
    assert params["dataset_sha256"] == report["dataset_sha256"]
    report["cases"] = [{"question": "private"}]
    report["summary"]["sample_text"] = "private"
    assert aggregate(report) == (params, metrics)
