"""Tests for the offline parts of the classifier evaluation harness."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from emailtriage.classifier import CATEGORIES, Classification
from evaluation import run_eval


def test_dataset_is_well_formed_and_balanced():
    rows = run_eval.load_dataset(run_eval.DEFAULT_DATASET)
    assert len(rows) >= 50
    assert len({r["id"] for r in rows}) == len(rows)
    counts = Counter(r["label"] for r in rows)
    assert set(counts) == set(CATEGORIES)
    assert min(counts.values()) >= 10


def test_dataset_uses_only_reserved_example_domains():
    for row in run_eval.load_dataset(run_eval.DEFAULT_DATASET):
        domain = row["from"].rsplit("@", 1)[1].rstrip(">")
        assert domain.endswith(".example"), row["id"]


def test_load_dataset_rejects_unknown_label(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({"id": "x", "from": "a", "subject": "s", "body": "b", "label": "SPAM"}))
    with pytest.raises(ValueError, match="unknown label"):
        run_eval.load_dataset(bad)


def test_perfect_predictions():
    y = ["ACTION", "FYI", "NOISE", "NOISE"]
    s = run_eval.summarize(y, y)
    assert s["accuracy"] == 1.0
    assert s["macro_f1"] == 1.0
    assert all(m["precision"] == m["recall"] == 1.0 for m in s["per_class"].values())


def test_precision_recall_hand_computed():
    y_true = ["ACTION", "ACTION", "FYI", "FYI", "NOISE", "NOISE"]
    y_pred = ["ACTION", "FYI", "ACTION", "ACTION", "NOISE", "NOISE"]
    s = run_eval.summarize(y_true, y_pred)
    action = s["per_class"]["ACTION"]
    assert action["precision"] == pytest.approx(1 / 3)  # 1 TP, 2 FP
    assert action["recall"] == pytest.approx(1 / 2)  # 1 TP, 1 FN
    assert s["per_class"]["FYI"]["recall"] == 0.0
    assert s["per_class"]["FYI"]["f1"] == 0.0  # no division by zero
    assert s["confusion"]["FYI"]["ACTION"] == 2
    assert s["accuracy"] == pytest.approx(3 / 6)


def test_class_never_predicted_has_zero_precision_not_error():
    s = run_eval.summarize(["ACTION", "FYI"], ["ACTION", "ACTION"])
    assert s["per_class"]["NOISE"]["precision"] == 0.0


def test_baseline_cli_runs_offline_and_writes_json(tmp_path, capsys):
    out = tmp_path / "res.json"
    assert run_eval.main(["--backend", "baseline", "--json", str(out)]) == 0
    assert "keyword-baseline" in capsys.readouterr().out
    data = json.loads(out.read_text())
    assert data["n"] >= 50 and "per_class" in data


def test_ollama_backend_uses_production_classifier_and_tracks_fallbacks(monkeypatch, tmp_path):
    calls = []

    def fake_classify(email, config):
        calls.append((email.subject, config.model))
        if len(calls) == 1:
            return Classification("NOISE", "[não classificado] x")
        return Classification("ACTION", "ok")

    monkeypatch.setattr(run_eval, "classify", fake_classify)
    ds = tmp_path / "d.jsonl"
    ds.write_text(
        "\n".join(
            json.dumps({"id": f"e{i}", "from": "a@b.example", "subject": f"s{i}", "body": "b", "label": "ACTION"})
            for i in range(2)
        )
    )
    out = tmp_path / "o.json"
    run_eval.main(["--backend", "ollama", "--model", "m", "--dataset", str(ds), "--json", str(out)])
    data = json.loads(out.read_text())
    assert calls == [("s0", "m"), ("s1", "m")]
    assert data["unclassified"] == ["e0"]
    assert data["accuracy"] == 0.5
