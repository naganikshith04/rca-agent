# Data

**All incidents here are hand-authored synthetic scenarios.** They are not real production data and are easier than real incidents.

| file | purpose |
|---|---|
| `taxonomy.yaml` | fixed enum of 12 cause ids (11 causes plus `unknown`). JSON content, which is valid YAML, so no YAML library is required |
| `runbooks/*.md` | 16 runbooks: 12 cause runbooks (including a stale `rb_db_pool_old` that contradicts `rb_db_pool`, and a near-duplicate pair `rb_disk_full` / `rb_inode`) and 4 distractors |
| `incidents.yaml` | 30 scenario specs: gold cause, gold runbook (or null), fault lines, red-herring lines, difficulty tag |
| `split.json` | fixed split: 10 dev (prompt tuning and calibrator fit) and 20 test (reporting), stratified by difficulty |
| `generated/` | built by `python -m rca.data.build` (git-ignored, byte-for-byte reproducible, hashes in `MANIFEST.json`) |
| `noise/hdfs.jsonl` | optional real background noise from Loghub (see below) |

Incidents with no matching runbook (clock skew, provider rate limiting, hardware fault, vendor outage, native crash, abusive traffic) use gold cause `unknown`; the `note` field records what was seeded.

## Noise modes

The builder draws background log lines from `data/noise/hdfs.jsonl` when it exists (`noise_mode: loghub`) and otherwise from a seeded template generator (`noise_mode: template`). Run `python scripts/fetch_loghub.py` to create the Loghub cache. The mode used is stored in `generated/MANIFEST.json` and printed in every report.

Loghub (https://github.com/logpai/loghub) provides anomaly labels but no root-cause labels, so it is used only as noise. Attribution: Zhu et al., "Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics" (ISSRE 2023). Check the Loghub repository for its current licence terms before redistributing the files; this repository does not commit them.

## Extending

1. Add a runbook as `runbooks/<id>.md` with a `# Title`, `Cause: <taxonomy id or none>` and `Status: current|stale` lines, then `##` sections.
2. Add a cause to `taxonomy.yaml` and to `CAUSE_IDS` in `backend/rca/models.py` (a test keeps them equal).
3. Add scenarios to `incidents.yaml`; fault lines must not contain the gold runbook's title (a test enforces this). Add the id to `split.json` (dev or test, never both).
4. Re-run `python -m rca.data.build` and `python -m rca.ingest`.
