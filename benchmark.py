"""Measure planning and fresh SQLite writes using synthetic records."""
import argparse
import json
import platform
import statistics
import tempfile
import time
import tracemalloc
from pathlib import Path

from guideline_diff import enqueue, load_json, plan_review


def measure(operation, repetitions):
    durations = []
    peaks = []
    for index in range(repetitions):
        start = time.perf_counter()
        operation(f"timing-{index}")
        durations.append(time.perf_counter() - start)
        tracemalloc.start()
        try:
            operation(f"memory-{index}")
            peaks.append(tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
    return {"median_seconds": round(statistics.median(durations), 4),
            "peak_python_mib": round(max(peaks) / 1024**2, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[10_000, 100_000])
    parser.add_argument("--repetitions", type=int, default=3)
    args = parser.parse_args()
    if min(*args.sizes, args.repetitions) < 1:
        parser.error("sizes and repetitions must be positive")

    root = Path(__file__).resolve().parent
    before, after = (load_json(root / name) for name in ("v1.json", "v2.json"))
    results = []
    for size in args.sizes:
        rules = ("positive", "neutral", "negative")
        records = [{"id": f"r{index:08d}", "rule_id": rules[index % len(rules)]}
                   for index in range(size)]
        plan = plan_review(before, after, records)
        with tempfile.TemporaryDirectory() as directory:
            results.append({
                "records": size,
                "review_rows": plan["review_count"],
                "plan": measure(lambda _: plan_review(before, after, records), args.repetitions),
                "sqlite_write": measure(
                    lambda run: enqueue(Path(directory) / f"{run}.sqlite", plan),
                    args.repetitions,
                ),
            })

    print(json.dumps({
        "python": platform.python_version(), "platform": platform.platform(),
        "repetitions": args.repetitions, "results": results,
    }, indent=2))


if __name__ == "__main__":
    main()
