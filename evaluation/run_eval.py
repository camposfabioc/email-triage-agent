"""Evaluate the ACTION / FYI / NOISE classifier against a labeled synthetic set.

Usage (from the repository root)::

    python -m evaluation.run_eval --backend baseline          # offline keyword baseline
    python -m evaluation.run_eval --backend ollama            # live LLM (needs Ollama running)
    python -m evaluation.run_eval --backend ollama --model gpt-oss:20b --json out.json

The ``ollama`` backend calls the production ``emailtriage.classifier.classify``
function, so what is measured is exactly what runs on the Pi. The ``baseline``
backend is a naive keyword heuristic; it needs no network and gives the LLM a
reference point to beat.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from emailtriage.classifier import CATEGORIES, Classification, OllamaConfig, classify
from emailtriage.gmail_client import Email

DEFAULT_DATASET = Path(__file__).with_name("dataset.jsonl")
UNCLASSIFIED_MARK = "[não classificado]"  # summary prefix of classifier._fallback

Predictor = Callable[[dict], str]


# ---------- Data ----------


def load_dataset(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row["label"] not in CATEGORIES:
            raise ValueError(f"{row['id']}: unknown label {row['label']!r}")
        rows.append(row)
    return rows


def to_email(row: dict) -> Email:
    return Email(
        account="eval",
        from_=row["from"],
        subject=row["subject"],
        snippet=row["body"][:100],
        body_text=row["body"],
        received_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        gmail_id=row["id"],
    )


# ---------- Metrics ----------


def confusion_matrix(y_true: list[str], y_pred: list[str]) -> dict[str, dict[str, int]]:
    """matrix[true][pred] = count."""
    counts = Counter(zip(y_true, y_pred, strict=False))
    return {t: {p: counts[(t, p)] for p in CATEGORIES} for t in CATEGORIES}


def per_class_metrics(matrix: dict[str, dict[str, int]]) -> dict[str, dict[str, float]]:
    out = {}
    for c in CATEGORIES:
        tp = matrix[c][c]
        fp = sum(matrix[t][c] for t in CATEGORIES if t != c)
        fn = sum(matrix[c][p] for p in CATEGORIES if p != c)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        out[c] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": tp + fn,
        }
    return out


def summarize(y_true: list[str], y_pred: list[str]) -> dict:
    matrix = confusion_matrix(y_true, y_pred)
    classes = per_class_metrics(matrix)
    correct = sum(matrix[c][c] for c in CATEGORIES)
    return {
        "n": len(y_true),
        "accuracy": correct / len(y_true) if y_true else 0.0,
        "macro_f1": sum(m["f1"] for m in classes.values()) / len(CATEGORIES),
        "per_class": classes,
        "confusion": matrix,
    }


# ---------- Backends ----------

_ACTION_HINTS = (
    "confirme", "confirm", "responda", "reply", "assine", "please", "por favor",
    "vence", "até amanhã", "preciso", "approve", "aprova", "review", "pague",
    "regularize", "retire", "remarcar", "invited",
)
_NOISE_HINTS = (
    "% off", "desconto", "oferta", "newsletter", "promo", "black friday",
    "pontos", "curtiu", "weekly", "this week", "webinar", "vagas", "carrinho",
)


def baseline_predictor(row: dict) -> str:
    """Naive keyword rules: NOISE hints first, then ACTION hints, else FYI."""
    text = f"{row['from']} {row['subject']} {row['body']}".lower()
    if any(h in text for h in _NOISE_HINTS):
        return "NOISE"
    if any(h in text for h in _ACTION_HINTS):
        return "ACTION"
    return "FYI"


def make_ollama_predictor(host: str, model: str, stats: dict) -> Predictor:
    config = OllamaConfig(host=host, model=model)

    def predict(row: dict) -> str:
        t0 = time.perf_counter()
        result: Classification = classify(to_email(row), config)
        stats["latencies"].append(time.perf_counter() - t0)
        if result.summary.startswith(UNCLASSIFIED_MARK):
            stats["unclassified"].append(row["id"])
        return result.category

    return predict


# ---------- Reporting ----------


def format_report(name: str, summary: dict, extra: dict | None = None) -> str:
    lines = [
        f"Backend: {name}   n={summary['n']}   accuracy={summary['accuracy']:.1%}   "
        f"macro-F1={summary['macro_f1']:.3f}",
        "",
        "| Class  | Precision | Recall | F1    | Support |",
        "|--------|-----------|--------|-------|---------|",
    ]
    for c in CATEGORIES:
        m = summary["per_class"][c]
        lines.append(
            f"| {c:<6} | {m['precision']:>9.2f} | {m['recall']:>6.2f} | "
            f"{m['f1']:>5.2f} | {m['support']:>7d} |"
        )
    lines += ["", "Confusion matrix (rows = true, columns = predicted):", ""]
    lines.append("| true \\ pred | " + " | ".join(CATEGORIES) + " |")
    lines.append("|-------------|" + "|".join("-------" for _ in CATEGORIES) + "|")
    for t in CATEGORIES:
        lines.append(f"| {t:<11} | " + " | ".join(f"{summary['confusion'][t][p]:>6d}" for p in CATEGORIES) + " |")
    if extra:
        lines.append("")
        lines += [f"{k}: {v}" for k, v in extra.items()]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--backend", choices=["baseline", "ollama"], default="baseline")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--host", default="http://localhost:11434")
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--json", type=Path, help="also write the summary to this JSON file")
    args = parser.parse_args(argv)

    rows = load_dataset(args.dataset)
    stats: dict = {"latencies": [], "unclassified": []}
    if args.backend == "ollama":
        predictor = make_ollama_predictor(args.host, args.model, stats)
        name = f"ollama:{args.model}"
    else:
        predictor, name = baseline_predictor, "keyword-baseline"

    y_true = [r["label"] for r in rows]
    y_pred = [predictor(r) for r in rows]
    summary = summarize(y_true, y_pred)
    summary["backend"] = name
    summary["misclassified"] = [
        {"id": r["id"], "subject": r["subject"], "true": t, "pred": p}
        for r, t, p in zip(rows, y_true, y_pred, strict=False)
        if t != p
    ]

    extra = {}
    if stats["latencies"]:
        lat = sorted(stats["latencies"])
        summary["latency_s"] = {"mean": sum(lat) / len(lat), "p95": lat[int(0.95 * (len(lat) - 1))]}
        summary["unclassified"] = stats["unclassified"]
        extra["mean latency per email"] = f"{summary['latency_s']['mean']:.2f}s (this machine)"
        extra["unclassified (fallback to NOISE)"] = len(stats["unclassified"])

    print(format_report(name, summary, extra))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
