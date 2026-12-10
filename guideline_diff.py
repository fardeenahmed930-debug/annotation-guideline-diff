"""Plan annotation re-review from versioned labeling rules."""
import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_rules(document):
    if not isinstance(document, dict) or not isinstance(document.get("version"), str) or not document["version"].strip():
        raise ValueError("Each rules document needs a nonempty version")
    rules = document.get("rules")
    if not isinstance(rules, dict) or any(
        not key.strip() or not isinstance(value, dict)
        or not isinstance(value.get("criteria"), str) or not value["criteria"].strip()
        for key, value in rules.items()
    ):
        raise ValueError("Rules must map stable IDs to objects with nonempty criteria")
    return rules


def plan_review(before, after, records):
    old_rules = read_rules(before)
    new_rules = read_rules(after)
    if before["version"] == after["version"]:
        raise ValueError("Rule versions must differ")
    if not isinstance(records, list):
        raise ValueError("Records must be a JSON array")

    changes = {}
    for rule_id, rule in old_rules.items():
        if rule_id not in new_rules:
            changes[rule_id] = "rule_removed"
        elif rule != new_rules[rule_id]:
            changes[rule_id] = "rule_changed"

    seen = set()
    review = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Each record must be an object")
        record_id, rule_id = record.get("id"), record.get("rule_id")
        if not isinstance(record_id, str) or not record_id.strip() or record_id in seen:
            raise ValueError("Record IDs must be nonempty and unique")
        if not isinstance(rule_id, str) or rule_id not in old_rules:
            raise ValueError(f"Record {record_id!r} refers to an unknown source rule")
        seen.add(record_id)
        if rule_id in changes:
            review.append({"id": record_id, "rule_id": rule_id, "reason": changes[rule_id]})

    review.sort(key=lambda item: item["id"])
    plan = {
        "source": {"version": before["version"], "sha256": digest(before)},
        "target": {"version": after["version"], "sha256": digest(after)},
        "record_count": len(records),
        "review_count": len(review),
        "new_rules": sorted(new_rules.keys() - old_rules.keys()),
        "review": review,
        "dataset_sha256": digest(sorted(records, key=lambda record: record["id"])),
    }
    return {"plan_id": digest(plan), **plan}


def enqueue(database, plan):
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS plans (
                plan_id TEXT PRIMARY KEY, plan_json TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS review_queue (
                plan_id TEXT NOT NULL REFERENCES plans(plan_id),
                record_id TEXT NOT NULL, rule_id TEXT NOT NULL, reason TEXT NOT NULL,
                PRIMARY KEY (plan_id, record_id)
            )
        """)
        connection.execute(
            "INSERT INTO plans VALUES (?, ?) ON CONFLICT(plan_id) DO NOTHING",
            (plan["plan_id"], canonical(plan)),
        )
        rows = [
            (plan["plan_id"], item["id"], item["rule_id"], item["reason"])
            for item in plan["review"]
        ]
        cursor = connection.executemany(
            "INSERT INTO review_queue VALUES (?, ?, ?, ?) "
            "ON CONFLICT(plan_id, record_id) DO NOTHING", rows,
        )
        return cursor.rowcount


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("records")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", metavar="DATABASE", help="write the plan and queue to SQLite")
    mode.add_argument("--csv", action="store_true", help="print the review queue as CSV")
    args = parser.parse_args(argv)
    try:
        plan = plan_review(*(load_json(path) for path in (args.before, args.after, args.records)))
        if args.apply:
            target = Path(args.apply).resolve()
            if any(target == Path(path).resolve() for path in (args.before, args.after, args.records)):
                raise ValueError("The database path must differ from the inputs")
            plan["queued_this_run"] = enqueue(target, plan)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(2, f"error: {error}\n")
    if args.csv:
        writer = csv.writer(sys.stdout, lineterminator="\r\n")
        writer.writerow(("record_id", "rule_id", "reason"))
        writer.writerows((item["id"], item["rule_id"], item["reason"]) for item in plan["review"])
    else:
        json.dump(plan, sys.stdout, indent=2, ensure_ascii=False)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
