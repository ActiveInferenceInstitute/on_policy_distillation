# Measuring the hosted release window

[Issue 56](https://github.com/ActiveInferenceInstitute/on_policy_distillation/issues/56)
asks how much of the Ubuntu job budget remains after setup and all six
[gate arms](gate.md). The [offline report](../../scripts/measure_release_window.py)
reads retained evidence. It makes no network requests and never starts a job.

## Retain the complete window

When hosted execution resumes, record the UTC date on which it resumed. Set
`START` to that date in YYYY-MM-DD format. Keep a **new** directory for each
snapshot. Include all conclusions, branches and retries. The commands below use
read-only GitHub CLI requests and jq. Protect raw logs as private evidence.

```bash
set -eu
: "${START:?Set the first date of hosted measurements in UTC}"
repo=ActiveInferenceInstitute/on_policy_distillation
api="repos/$repo/actions"
bundle="output/window-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p output
mkdir "$bundle"
printf '%s\n' "$START" > "$bundle/start"
gh api "$api/workflows/ci.yml/runs?created=%3E%3D$START&per_page=100" > "$bundle/runs.json"
jq -e '.total_count == (.workflow_runs | length)' "$bundle/runs.json"
jq -r '.workflow_runs[] | .id as $id | range(1; .run_attempt+1) | [$id,.] | @tsv' \
    "$bundle/runs.json" > "$bundle/attempts.tsv"
while read -r run attempt; do
    dir="$bundle/$run-$attempt"
    mkdir "$dir"
    attempt_api="$api/runs/$run/attempts/$attempt"
    gh api "$attempt_api" > "$dir/attempt.json"
    gh api "$attempt_api/jobs" > "$dir/jobs.json"
done < "$bundle/attempts.tsv"
```

If a single page is too short, retain every page and combine the
`workflow_runs` arrays once under the original `total_count` before proceeding.
Use bounded date ranges when the API caps a search. Inspect pagination and any
jobs still changing before interpreting the result. Keep runs with no job and
failed jobs with no runner. A pair of API timestamps alone cannot establish a
runtime.

The `start` file sets the inclusive UTC lower bound on **run creation**.
For example, a run created at 23:00 with an offset of −01:00 belongs to
the next UTC day. The run list keeps the original creation time across
retries. Each retry can have a later `created_at` in its own `attempt.json`.
Preserve both timestamps. The first attempt must match the run list, and
subsequent attempts must be in chronological order. To include an earlier
run, extend the window and collect that entire interval. A run outside the
declared interval invalidates the snapshot. The report records `window_start_utc`
or `null` for earlier snapshots without a marker. Verify the date and
inventory separately before using an undated result.

## Record checkout, environment and cache evidence

Follow the job URL and inspect the logs. In its attempt directory, record an
`environment.json` with the following fields. Omit this file when evidence is
insufficient. An observation without evidence stays in the report.

| Field | Required observation |
| --- | --- |
| `job_id`, `head_sha` | Numeric job ID and full API head SHA from the matching job |
| `checkout_sha` | Full commit printed by checkout, which may be a PR merge |
| `ubuntu`, `python`, `uv` | Version strings from the runner image and tool logs, such as `24.04`, `3.14.10` and `0.13.6` |
| `cache` | `warm` for a confirmed dependency-cache restore, `cold` for a confirmed miss on a fresh runner |
| `evidence` | Link to the cache log line using the job URL plus `#step:N:L` |

Record job IDs as integers. Link to the cache outcome in the pinned
`Run astral-sh/setup-uv@…` step. A cold job can save a cache during
`Post Run astral-sh/setup-uv@…` after testing. That save says nothing about
what the job restored at startup.

Use the step's `number` from `jobs.json` and a positive line number. The
offline tool matches the job URL and requires a unique, successful setup
step at that number, completed within the setup interval. Open the exact
line to confirm the outcome. The tool cannot inspect the log text. Duplicate
JSON fields invalidate the snapshot because they could hide conflicting
observations.

Do not infer cache state from runtime. Save the matching workflow bytes too.
For a PR merge retain the commit response. The merge must have exactly two
distinct parents, with the submitted head second. When the attempt lists PR
references, each must match both parents in base-then-head order. Some attempt
records have an empty `pull_requests` array. In that case `attempt_base_sha`
is null and the first parent's identity remains independently unverified.
Preserve the attempt record in full, since dropping these fields removes
historical evidence.

```bash
sha=$(jq -r .checkout_sha "$dir/environment.json")
gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/.github/workflows/ci.yml?ref=$sha" > "$dir/ci.yml"
if [ "$sha" != "$(jq -r .head_sha "$dir/environment.json")" ]; then
    gh api "repos/$repo/commits/$sha" > "$dir/checkout.json"
fi
```

## Interpret the report

```bash
uv run --locked --extra dev python scripts/measure_release_window.py "$bundle" --check > "$bundle/report.json"
```

The reducer checks identity, step order, timestamps and the workflow digest
against this checkout. Its input is a retained snapshot, so review the original
log lines and the inventory boundaries independently. The first five successful
jobs in completion order remain selected even when a cache record or step is
missing. Both cache states are required. `--check` exits 1 when the window is
incomplete and 2 on malformed input. Omit it for a descriptive report.

Queue time runs from job creation to runner start. A job created before
its own attempt leaves the queue duration unknown and the timing
incomplete. The row keeps its position among the first five successes.
Setup runs from runner start to the first gate arm that actually started.
If no arm started, `setup_s` and `dominant_arm` are null. The report ignores
skipped steps and starts outside the job window, even if GitHub supplies
both timestamps. A step that ran can take zero seconds at API resolution.
The report shows each measured arm in seconds and separates gaps and teardown
as `other_s`. Runtime excludes queue time. Minimum headroom is the workflow
ceiling minus the slowest complete runtime and may be negative.

For interrupted attempts, inspect `last_started_step` and `longest_timed_step`
at the recorded job URL using each step number. These fields include setup
and cleanup. A step with an end time retains its duration even if the job
has no end time. If steps start in the same second, the higher step number
identifies the later step. Unfinished steps keep a null `duration_s`.
A null `arm` identifies a step outside the six gates. Check the runner logs
before attributing a timeout to the longest timed step, since an unfinished
step may have taken longer. Record the bottleneck and compare any proposed
change on the same revision, toolchain and cache state. Preserve coverage,
negative controls, the artifact chain and the upstream pin. Interrupted
attempts never establish successful completion. A measured sample alone
cannot certify a future timeout ceiling.
