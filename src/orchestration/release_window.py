"""Reduce retained GitHub attempts offline. No workflow or cache mutations."""

from __future__ import annotations

from datetime import UTC, date, datetime
import hashlib
import json
from pathlib import Path
import re

import yaml

BASE = "https://github.com/ActiveInferenceInstitute/on_policy_distillation/actions/runs/"
WORKFLOW_ID = 404005963
PREFIX = "uv run --extra dev python scripts/gate.py "


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field in a retained JSON record")
        result[key] = value
    return result


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)


def _window_start(root):
    """Preserve undated inventories and enforce the documented UTC bound when supplied."""
    try:
        marker = (root / "start").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", marker):
        raise ValueError("expected a YYYY-MM-DD window start")
    return date.fromisoformat(marker)


def _identity(record, **expected):
    for key, value in expected.items():
        if type(record.get(key)) is not type(value) or record[key] != value:
            raise ValueError(f"wrong {key}, expected {value!r}")


def _positive(value):
    if type(value) is not int or value < 1:
        raise ValueError("expected positive integer ID or attempt")
    return value


def _stamp(value):
    if not value:
        return None
    date = datetime.fromisoformat(value)
    if date.utcoffset() is None:
        raise ValueError("timestamp has no UTC offset")
    return date


def _elapsed(start, end):
    return (end - start).total_seconds() if start and end and start <= end else None


def _step_timing(step, start, end):
    """Keep starts within the job and time only completions within the observed window."""
    if step.get("conclusion") == "skipped":
        return None
    left = _stamp(step.get("started_at"))
    if _elapsed(start, left) is None or (end is not None and _elapsed(left, end) is None):
        return None
    right = _stamp(step.get("completed_at"))
    seconds = _elapsed(left, right) if end is None or _elapsed(right, end) is not None else None
    return left, right, seconds


def _timings(job, order, attempt_created):
    """Measure queue time from job creation, bounded by the matching attempt."""
    start, end = _stamp(job.get("started_at")), _stamp(job.get("completed_at"))
    created = _stamp(job.get("created_at"))
    queue = _elapsed(created, start) if _elapsed(attempt_created, created) is not None else None
    total = _elapsed(start, end)
    previous = start
    names = []
    durations = {}
    valid = total is not None and queue is not None
    setup = None
    for step in job["steps"]:
        command = step["name"].removeprefix("Run ")
        if not command.startswith(PREFIX):
            continue
        arm = command[len(PREFIX) :]
        timing = _step_timing(step, start, end)
        if timing is None:
            valid = False
            continue
        left, right, seconds = timing
        if not names:
            setup = _elapsed(start, left)
        valid &= (
            _elapsed(previous, left) is not None
            and seconds is not None
            and step.get("status") == "completed"
            and step["conclusion"] == "success"
        )
        names.append(arm)
        if seconds is not None and arm in order:
            durations[arm] = seconds
        previous = right
    valid &= tuple(names) == order
    return {
        "runtime_s": total,
        "queue_s": queue,
        "setup_s": setup,
        "arms_s": durations,
        "other_s": total - setup - sum(durations.values()) if valid else None,
        "dominant_arm": max(durations, key=durations.get, default=None),
        "complete_timing": valid,
    }


def _interrupted_steps(job, order):
    """Locate setup or gate bottlenecks without estimating a missing end time."""
    start, end = _stamp(job["started_at"]), _stamp(job.get("completed_at"))
    timed = []
    started = []
    for step in job["steps"]:
        timing = _step_timing(step, start, end)
        if timing is None:
            continue
        left, _, seconds = timing
        command = step["name"].removeprefix("Run ")
        arm = next((arm for arm in order if command == PREFIX + arm), None)
        detail = {"number": step.get("number"), "arm": arm, "duration_s": seconds}
        # GitHub timestamps have second resolution. Use the API order for ties.
        number = detail["number"]
        started.append(((left, number if type(number) is int else 0), detail))
        if seconds is not None:
            timed.append(detail)
    return {
        "last_started_step": max(started, key=lambda pair: pair[0])[1] if started else None,
        "longest_timed_step": max(timed, key=lambda step: step["duration_s"], default=None),
    }


def _cache_evidence(job, setup, row, link):
    """Bind the log line to the pinned restore step, distinct from its post-job save."""
    name = setup.get("name", f"Run {setup['uses']}")
    candidates = [step for step in job["steps"] if step["name"] == name]
    if len(candidates) != 1:
        return False
    step = candidates[0]
    number = step.get("number")
    start = _stamp(job["started_at"])
    left = _elapsed(start, _stamp(step.get("started_at")))
    right = _elapsed(start, _stamp(step.get("completed_at")))
    # WHY: A failed job can finish during setup, before any gate arm starts.
    limit = row["setup_s"] if row["setup_s"] is not None else row["runtime_s"]
    return (
        type(number) is int
        and number > 0
        and sum(s.get("number") == number for s in job["steps"]) == 1
        and step.get("status") == "completed"
        and step.get("conclusion") == "success"
        and left is not None
        and right is not None
        and limit is not None
        and left <= right <= limit
        and re.fullmatch(re.escape(job["html_url"]) + rf"#step:{number}:[1-9][0-9]*", link) is not None
    )


def _environment(folder, row, setup, digest, attempt, job):
    """Cache state and checkout identity need job-specific observations from the logs."""
    path = folder / "environment.json"
    source = folder / "ci.yml"
    if not (path.is_file() and source.is_file()):
        return None
    data = _read(path)
    sha = data.get("checkout_sha", "")
    observed_base = None
    if sha != row["head_sha"]:
        # A PR can execute a synthetic merge instead of the submitted head.
        commit = folder / "checkout.json"
        if row["event"] != "pull_request" or not commit.is_file():
            return None
        merge = _read(commit)
        parents = [p["sha"] for p in merge["parents"]]
        if (
            merge["sha"] != sha
            or len(parents) != 2
            or parents[1] != row["head_sha"]
            or not re.fullmatch("[0-9a-f]{40}", parents[0])
            or parents[0] == parents[1]
            or sha in parents
        ):
            return None
        # Fork attempts can have no PR records. Never substitute today's base for an absent historical one.
        refs = attempt.get("pull_requests", [])
        if refs:
            if any([ref["base"]["sha"], ref["head"]["sha"]] != parents for ref in refs):
                return None
            observed_base = parents[0]
    if (
        hashlib.sha256(source.read_bytes()).hexdigest() == digest
        and type(data.get("job_id")) is int
        and data["job_id"] == row["job_id"]
        and data.get("head_sha") == row["head_sha"]
        and re.fullmatch("[0-9a-f]{40}", sha)
        and data.get("cache") in ("warm", "cold")
        and re.fullmatch(r"\d{2}\.\d{2}", data.get("ubuntu", ""))
        and re.fullmatch(re.escape(setup["with"]["python-version"]) + r"\.\d+", data.get("python", ""))
        and data.get("uv") == setup["with"]["version"]
        and _cache_evidence(job, setup, row, data.get("evidence", ""))
    ):
        observed = {k: data[k] for k in ("checkout_sha", "ubuntu", "python", "uv", "cache", "evidence")}
        return dict(observed, attempt_base_sha=observed_base)
    return None


def _attempt_records(root, run):
    """Keep the inventory's original run date while checking each rerun's own clock."""
    previous = None
    for number in range(1, _positive(run["run_attempt"]) + 1):
        folder = root / f"{run['id']}-{number}"
        attempt = _read(folder / "attempt.json")
        _identity(
            attempt,
            run_attempt=number,
            **{k: run[k] for k in ("id", "event", "head_sha", "path", "name", "workflow_id", "html_url")},
        )
        created = _stamp(attempt["created_at"])
        if number == 1:
            _identity(attempt, created_at=run["created_at"])
        elif _elapsed(previous, created) is None:
            raise ValueError("missing or out-of-order retry creation time")
        previous = created
        if number == run["run_attempt"]:
            _identity(attempt, status=run["status"], conclusion=run["conclusion"])
        yield folder, attempt


def _attempt(folder, run, attempt, spec, order, setup, digest):
    number = attempt["run_attempt"]
    jobs = _read(folder / "jobs.json")
    _identity(jobs, total_count=len(jobs["jobs"]))
    row = {
        "run_id": run["id"],
        "attempt": number,
        "run_url": run["html_url"] + f"/attempts/{number}",
        "head_sha": run["head_sha"],
        "event": run["event"],
        "state": "no_job",
        "runtime_s": None,
        "created_at": attempt["created_at"],
        "run_conclusion": attempt["conclusion"],
    }
    if not jobs["jobs"]:
        return row
    (job,) = jobs["jobs"]
    url = run["html_url"] + f"/job/{_positive(job['id'])}"
    _identity(job, run_id=run["id"], run_attempt=number, head_sha=run["head_sha"], name=spec["name"], html_url=url)
    row.update(
        job_id=job["id"],
        job_url=url,
        conclusion=job["conclusion"],
        completed_at=job.get("completed_at"),
        created_at=job["created_at"],
    )
    # GitHub can populate both timestamps on a failed job with no runner and no steps.
    if not (job.get("runner_id") and job.get("steps") and job.get("started_at")):
        row["state"] = "unstarted"
        return row
    _positive(job["runner_id"])
    _identity(job, labels=[spec["runs-on"]])
    row.update(_timings(job, order, _stamp(attempt["created_at"])))
    row["environment"] = _environment(folder, row, setup, digest, attempt, job)
    row["state"] = "incomplete"
    if all(x["status"] == "completed" and x["conclusion"] == "success" for x in (attempt, job)):
        row["state"] = "observed" if row["complete_timing"] and row["environment"] else "missing_evidence"
    else:
        row.update(_interrupted_steps(job, order))
    return row


def report(root: Path, workflow: Path, order: tuple[str, ...]) -> dict:
    """Select by completion order before checking provenance to avoid replacing missing evidence."""
    raw = workflow.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    config = yaml.safe_load(raw)
    spec = config["jobs"]["release-gate"]
    steps = spec["steps"]
    (setup,) = [s for s in steps if s.get("uses", "").startswith("astral-sh/setup-uv@")]
    if tuple(s["run"][len(PREFIX) :] for s in steps if s.get("run", "").startswith(PREFIX)) != order:
        raise ValueError("workflow and local gate disagree")
    budget = spec["timeout-minutes"] * 60
    window_start = _window_start(root)
    inventory = _read(root / "runs.json")
    _identity(inventory, total_count=len(inventory["workflow_runs"]))
    rows = []
    seen = set()
    for run in inventory["workflow_runs"]:
        rid = _positive(run["id"])
        _identity(
            run, path=".github/workflows/ci.yml", name=config["name"], workflow_id=WORKFLOW_ID, html_url=BASE + str(rid)
        )
        if (
            rid in seen
            or run["event"] not in ("push", "pull_request")
            or not re.fullmatch("[0-9a-f]{40}", run["head_sha"])
        ):
            raise ValueError("invalid or repeated workflow run")
        created = _stamp(run["created_at"])
        if created is None:
            raise ValueError("missing workflow creation time")
        if window_start and created.astimezone(UTC).date() < window_start:
            raise ValueError("workflow run before the declared window")
        seen.add(rid)
        for folder, attempt in _attempt_records(root, run):
            rows.append(_attempt(folder, run, attempt, spec, order, setup, digest))
    ids = [r["job_id"] for r in rows if "job_id" in r]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate job")
    rows.sort(key=lambda r: (_stamp(r.get("completed_at") or r["created_at"]), r["run_id"], r["attempt"]))
    first = [r for r in rows if r["state"] in ("observed", "missing_evidence")][:5]
    measured = (
        len(first) == 5
        and all(r["state"] == "observed" for r in first)
        and not any(
            r["run_conclusion"] == "success" and r["state"] in ("no_job", "unstarted", "incomplete") for r in rows
        )
        and {r["environment"]["cache"] for r in first} == {"cold", "warm"}
    )
    slowest = max((r["runtime_s"] for r in first), default=None) if measured else None
    return {
        "workflow_sha256": digest,
        "window_start_utc": window_start.isoformat() if window_start else None,
        "budget_s": budget,
        "attempts": rows,
        "first_five": [r["job_id"] for r in first],
        "measured": measured,
        "slowest_s": slowest,
        "minimum_headroom_s": budget - slowest if measured else None,
    }
