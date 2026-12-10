# Annotation Guideline Diff

A local Python CLI that compares versioned labeling rules and builds an auditable queue of records that need another human review.

[Watch the 90-second walkthrough](annotation-guideline-demo.mp4) to see why two records are flagged and how retries avoid duplicate tasks.

## Run the demo

Requires Python 3.10 or later. Uses the standard library.

```bash
python guideline_diff.py v1.json v2.json records.json
```

The sample flags **r01** because the old `positive` rule was removed when it was split into `satisfied` and `enthusiastic`. It flags **r03** because the `negative` rule changed. **r02** keeps its original classification because its rule is unchanged.

The same command with `--apply review.sqlite` writes the plan and both review tasks in a single transaction. Run it twice and `queued_this_run` reports `2`, then `0`. The default dry run writes JSON to stdout and leaves the source files untouched.

## Input and output

- Rules use a version string and a map of stable rule IDs to objects with a `criteria` string. Removing or editing an existing rule flags records carrying that ID.
- The dataset is an array of records with unique string IDs and a `rule_id` from the source rules. Additional record fields are allowed.
- The report includes rule and dataset hashes, item-level reasons, and a deterministic plan ID. It reports newly added rules separately.

## Design decisions

A rule split needs human judgment. The CLI sends affected records to review and leaves their labels intact. New rules alone do not reclassify earlier records. Changes to an existing rule object trigger review even when the change is editorial.

SQLite gives a local queue one transaction for the plan and all its tasks. The unique key on plan and record ID makes an exact retry safe, and a second process writing to the same database waits for the active transaction. The CLI loads and sorts a full dataset snapshot in memory. For workloads that exceed that memory budget, the next design to evaluate is streaming records into indexed storage. A queue shared across hosts would call for a server database.

## Tests

```bash
python -m unittest -v
```

## Install and export

From a checkout, run:

```bash
python -m pip install .
guideline-diff v1.json v2.json records.json
guideline-diff v1.json v2.json records.json --csv > review.csv
```

CSV exports `record_id`, `rule_id`, and `reason`. Export is a dry run. Use a separate `--apply` invocation to persist the plan. If datasets come from untrusted sources, import the CSV columns as text in spreadsheet software.

Exit code 0 means the command completed, including when it finds records to review. Exit code 2 means invalid arguments, invalid input, or an I/O or database failure. For example, changing a sample record's `rule_id` to `unknown` produces an unknown source rule error and exits with code 2.

## Benchmark

```bash
python benchmark.py --sizes 10000 100000 --repetitions 3
```

Measured on a Linux x86-64 hosted runner with Python 3.12.16. Time is the median of three untraced runs. Peak Python allocations are the maximum across three separate traced runs. Memory figures exclude the prepared inputs, interpreter baseline, and native SQLite memory. Planning excludes JSON file reads. The write phase uses a fresh database on each run.

| Records | Review rows | Plan time | Plan memory | SQLite write time | Write memory |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10,000 | 6,667 | 12.5 ms | 2.55 MiB | 17.5 ms | 0.43 MiB |
| 100,000 | 66,667 | 120.7 ms | 24.55 MiB | 179.2 ms | 4.98 MiB |
