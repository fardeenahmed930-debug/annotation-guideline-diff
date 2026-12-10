# Annotation Guideline Diff

A local Python CLI that compares versioned labeling rules and builds an auditable queue of records that need another human review.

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
