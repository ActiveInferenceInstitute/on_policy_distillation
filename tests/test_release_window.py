"""Deterministic timing controls for hosted evidence, independent of live services."""

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from orchestration.release_window import report
from scripts.gate import CI_ARM_ORDER, CONFORMANCE_WORKFLOW, PROJECT_ROOT

WORKFLOW = PROJECT_ROOT / CONFORMANCE_WORKFLOW
SETUP_UV = next(
    step["uses"]
    for step in yaml.safe_load(WORKFLOW.read_bytes())["jobs"]["release-gate"]["steps"]
    if step.get("uses", "").startswith("astral-sh/setup-uv@")
)
SCRIPT = PROJECT_ROOT / "scripts/measure_release_window.py"
BASE = "https://github.com/ActiveInferenceInstitute/on_policy_distillation/actions/runs/"
SHA = "ab" * 20


def save(path, content):
    path.write_text(json.dumps(content))


def fixture(root: Path, count=1):
    """One-second resolution like the API. Observe a 90-minute job plus 11 s queue."""
    runs = []
    for i in range(1, count + 1):
        t = datetime(2026, 12, 16, i, tzinfo=UTC)

        def stamp(seconds):
            return (t + timedelta(seconds=seconds)).isoformat()

        folder = root / f"{i}-1"
        folder.mkdir()
        url = BASE + str(i)
        run = dict(
            id=i,
            run_attempt=1,
            workflow_id=404005963,
            name="on-policy-distillation-ci",
            html_url=url,
            head_sha=SHA,
            path=CONFORMANCE_WORKFLOW,
            status="completed",
            conclusion="success",
            event="push",
            created_at=stamp(-12),
        )
        setup = dict(
            name=f"Run {SETUP_UV}",
            number=4,
            status="completed",
            conclusion="success",
            started_at=stamp(12),
            completed_at=stamp(14),
        )
        arms = [
            dict(
                name="Run uv run --extra dev python scripts/gate.py " + arm,
                number=7 + k,
                status="completed",
                conclusion="success",
                started_at=stamp(100 + k * 100),
                completed_at=stamp(200 + k * 100 if k < 5 else 5390),
            )
            for k, arm in enumerate(CI_ARM_ORDER)
        ]
        job = dict(
            id=10 + i,
            name="gnn conformance (pinned)",
            head_sha=SHA,
            run_id=i,
            run_attempt=1,
            html_url=f"{url}/job/{10 + i}",
            runner_id=5,
            labels=["ubuntu-latest"],
            steps=[setup, *arms],
            created_at=stamp(-11),
            started_at=stamp(0),
            completed_at=stamp(5400),
            status="completed",
            conclusion="success",
        )
        details = dict(
            job_id=job["id"],
            head_sha=SHA,
            checkout_sha=SHA,
            cache="cold" if i == 1 else "warm",
            ubuntu="24.04",
            python="3.14.10",
            uv="0.13.6",
            evidence=job["html_url"] + "#step:4:5",
        )
        runs.insert(0, run)
        save(folder / "attempt.json", run)
        save(folder / "jobs.json", {"total_count": 1, "jobs": [job]})
        save(folder / "environment.json", details)
        (folder / "ci.yml").write_bytes(WORKFLOW.read_bytes())
    save(root / "runs.json", {"total_count": count, "workflow_runs": runs})
    return job, run, details


def change_attempt(root, run):
    directory = root / f"{run['id']}-{run['run_attempt']}"
    save(directory / "attempt.json", run)
    inventory = json.loads((root / "runs.json").read_text())
    inventory["workflow_runs"][0] = run
    save(root / "runs.json", inventory)


def assess(root):
    return report(root, WORKFLOW, CI_ARM_ORDER)


def test_first_five_by_completion_keep_all_and_measure_budget(tmp_path):
    fixture(tmp_path, 6)
    result = assess(tmp_path)
    assert result["measured"] is True
    assert result["first_five"] == [11, 12, 13, 14, 15]
    assert len(result["attempts"]) == 6
    assert result["minimum_headroom_s"] == 1800
    row = result["attempts"][0]
    assert row["queue_s"] == 11 and row["runtime_s"] == 5400
    assert row["setup_s"] == 100 and row["other_s"] == 10
    assert row["arms_s"]["full"] == 4790 and row["dominant_arm"] == "full"
    assert row["job_url"].endswith("/job/11")


def test_unassigned_runner_even_with_placeholder_start_and_no_job(tmp_path):
    job, run, _ = fixture(tmp_path, 2)
    job.update(runner_id=0, steps=[], conclusion="failure")
    run["conclusion"] = "failure"
    change_attempt(tmp_path, run)
    save(tmp_path / "2-1/jobs.json", dict(total_count=1, jobs=[job]))
    save(tmp_path / "1-1/jobs.json", dict(total_count=0, jobs=[]))
    for index in [1, 2]:
        (tmp_path / f"{index}-1/environment.json").unlink()
    result = assess(tmp_path)
    assert [r["state"] for r in result["attempts"]] == ["no_job", "unstarted"]
    assert all(r["runtime_s"] is None for r in result["attempts"])
    assert not result["measured"] and result["minimum_headroom_s"] is None


def test_timeout_retains_dominant_step_without_success_credit(tmp_path):
    job, run, _ = fixture(tmp_path)
    job["conclusion"] = run["conclusion"] = "timed_out"
    job["steps"][-1]["conclusion"] = "cancelled"
    change_attempt(tmp_path, run)
    save(tmp_path / "1-1/jobs.json", dict(total_count=1, jobs=[job]))
    result = assess(tmp_path)
    row = result["attempts"][0]
    assert row["state"] == "incomplete" and row["conclusion"] == "timed_out"
    assert row["dominant_arm"] == "full" and not result["first_five"]


def test_timeout_distinguishes_unfinished_arm_from_measured_steps(tmp_path):
    job, run, _ = fixture(tmp_path, 6)
    job["conclusion"] = run["conclusion"] = "timed_out"
    last = job["steps"][-1]
    last.update(completed_at=None, conclusion="cancelled")
    change_attempt(tmp_path, run)
    save(tmp_path / "6-1/jobs.json", dict(total_count=1, jobs=[job]))
    result = assess(tmp_path)
    row = result["attempts"][-1]
    assert row["state"] == "incomplete"
    assert row["last_started_step"] == {"arm": "full", "number": last["number"], "duration_s": None}
    assert row["longest_timed_step"]["duration_s"] == 100
    assert "full" not in row["arms_s"]
    assert result["first_five"] == [11, 12, 13, 14, 15]


@pytest.mark.parametrize("gate", ["absent", "skipped", "before_job", "after_job"])
def test_setup_timeout_does_not_invent_a_dominant_arm(tmp_path, gate):
    job, run, _ = fixture(tmp_path)
    setup, lint = job["steps"][:2]
    end = setup["completed_at"]
    if gate == "skipped":
        lint.update(conclusion="skipped", started_at=end, completed_at=end)
    elif gate == "before_job":
        lint.update(started_at=job["created_at"], completed_at=job["started_at"])
    # The original lint timestamps are later than the setup timeout.
    job.update(steps=[setup] if gate == "absent" else [setup, lint], conclusion="timed_out", completed_at=end)
    change_attempt(tmp_path, {**run, "conclusion": "timed_out"})
    save(tmp_path / "1-1/jobs.json", dict(total_count=1, jobs=[job]))
    result = assess(tmp_path)
    row = result["attempts"][0]
    assert row["state"] == "incomplete" and not row["complete_timing"]
    assert row["setup_s"] is None and row["arms_s"] == {} and row["dominant_arm"] is None
    assert row["last_started_step"] == row["longest_timed_step"] == {
        "arm": None, "number": setup["number"], "duration_s": 2
    }
    assert not result["first_five"] and not result["measured"] and result["slowest_s"] is None


@pytest.mark.parametrize("finished_in_job", [True, False])
def test_started_gate_needs_an_in_bounds_completion_for_duration(tmp_path, finished_in_job):
    job, run, _ = fixture(tmp_path)
    setup, lint = job["steps"][:2]
    end = lint["started_at"]
    if finished_in_job:
        lint["completed_at"] = end  # A real step may finish in the same second.
    job.update(steps=[setup, lint], conclusion="timed_out", completed_at=end)
    change_attempt(tmp_path, {**run, "conclusion": "timed_out"})
    save(tmp_path / "1-1/jobs.json", dict(total_count=1, jobs=[job]))
    result = assess(tmp_path)
    row = result["attempts"][0]
    assert row["setup_s"] == 100
    assert row["last_started_step"] == {
        "arm": "lint", "number": lint["number"], "duration_s": 0 if finished_in_job else None
    }
    assert row["longest_timed_step"] == {"arm": None, "number": setup["number"], "duration_s": 2}
    assert row["arms_s"] == ({"lint": 0} if finished_in_job else {})
    assert row["dominant_arm"] == ("lint" if finished_in_job else None)
    assert not result["first_five"] and not result["measured"]


@pytest.mark.parametrize("field", ["head_sha", "run_id", "run_attempt", "html_url", "labels", "name"])
def test_mixed_jobs_rejected(tmp_path, field):
    job, _, _ = fixture(tmp_path)
    job[field] = "wrong"
    save(tmp_path / "1-1/jobs.json", dict(total_count=1, jobs=[job]))
    with pytest.raises(ValueError):
        assess(tmp_path)


@pytest.mark.parametrize("mutation", ["missing", "order", "overlap", "skipped", "running", "duplicate", "unknown"])
def test_six_distinct_successful_nonoverlapping_arms_required(tmp_path, mutation):
    job, _, _ = fixture(tmp_path, 5)
    setup, *steps = job["steps"]
    if mutation == "missing":
        del steps[3]
    if mutation == "order":
        steps[1]["name"], steps[2]["name"] = steps[2]["name"], steps[1]["name"]
    if mutation == "overlap":
        steps[1]["started_at"] = steps[0]["started_at"]
    if mutation == "skipped":
        steps[4]["conclusion"] = "skipped"
    if mutation == "running":
        steps[4]["status"] = "in_progress"
    if mutation == "duplicate":
        steps.append(steps[0])
    if mutation == "unknown":
        steps[0]["name"] += " --wrong"
    job["steps"] = [setup, *steps]
    save(tmp_path / "5-1/jobs.json", dict(total_count=1, jobs=[job]))
    assert not assess(tmp_path)["measured"]


@pytest.mark.parametrize(
    "mutation",
    ["no_record", "other_job", "no_cold", "wrong_ref", "other_workflow", "wrong_tool", "log_url", "no_workflow"],
)
def test_evidence_must_cover_first_five_without_cherry_picking(tmp_path, mutation):
    fixture(tmp_path, 6)
    path = tmp_path / "1-1/environment.json"
    details = json.loads(path.read_text())
    changes = {
        "other_job": {"job_id": 42},
        "no_cold": {"cache": "warm"},
        "wrong_ref": {"checkout_sha": "1" * 40},
        "wrong_tool": {"python": "3.12.1"},
        "log_url": {"evidence": BASE},
    }
    details.update(changes.get(mutation, {}))
    save(path, details)
    if mutation == "no_record":
        path.unlink()
    if mutation == "other_workflow":
        (tmp_path / "1-1/ci.yml").write_text("name: other")
    if mutation == "no_workflow":
        (tmp_path / "1-1/ci.yml").unlink()
    result = assess(tmp_path)
    assert not result["measured"]
    assert result["first_five"] == [11, 12, 13, 14, 15]


def test_missing_attempt_or_truncated_inventory(tmp_path):
    _, run, _ = fixture(tmp_path)
    for count in (2, 1):
        run["run_attempt"] = 2
        save(tmp_path / "runs.json", dict(total_count=count, workflow_runs=[run]))
        with pytest.raises((ValueError, FileNotFoundError)):
            assess(tmp_path)


def test_command_default_reports_empty_and_check_fails(tmp_path):
    save(tmp_path / "runs.json", dict(total_count=0, workflow_runs=[]))
    for opt, code in (([], 0), (["--check"], 1)):
        proc = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), *opt], text=True, capture_output=True)
        assert proc.returncode == code
        assert json.loads(proc.stdout)["measured"] is False


def test_pull_request_merge_must_name_head_parent(tmp_path):
    _, run, details = fixture(tmp_path, 5)
    run["event"] = "pull_request"
    change_attempt(tmp_path, run)
    folder = tmp_path / "5-1"
    merge = "a" * 40
    save(folder / "environment.json", {**details, "checkout_sha": merge})
    assert not assess(tmp_path)["measured"]
    save(folder / "checkout.json", {"sha": merge, "parents": [{"sha": "e" * 40}]})
    assert not assess(tmp_path)["measured"]
    save(folder / "checkout.json", {"sha": merge, "parents": [{"sha": "e" * 40}, {"sha": SHA}]})
    assert assess(tmp_path)["measured"]


def test_retry_keeps_failed_and_rejects_job_reuse(tmp_path):
    job, run, _ = fixture(tmp_path)
    run["run_attempt"] = 2
    folder = tmp_path / "1-2"
    folder.mkdir()
    change_attempt(tmp_path, run)
    job.update(run_attempt=2, steps=[{"name": "Set up job"}, *job["steps"]])
    save(folder / "jobs.json", dict(total_count=1, jobs=[job]))
    with pytest.raises(ValueError, match="duplicate job"):
        assess(tmp_path)
    job.update(id=99, html_url=BASE + "1/job/99")
    save(folder / "jobs.json", dict(total_count=1, jobs=[job]))
    save(tmp_path / "1-1/attempt.json", {**run, "run_attempt": 1, "conclusion": "cancelled"})
    rows = assess(tmp_path)["attempts"]
    assert rows[0]["state"] == "incomplete"
    assert rows[1]["state"] == "missing_evidence" and rows[1]["queue_s"] == 11


def retry_fixture(root):
    """Make the fifth success a later job of run 1 with the same workflow and checkout."""
    job, retry, details = fixture(root, 5)
    inventory = json.loads((root / "runs.json").read_text())
    runs = inventory["workflow_runs"][1:]
    runs[-1]["run_attempt"] = 2
    save(root / "runs.json", dict(total_count=len(runs), workflow_runs=runs))
    folder = root / "1-2"
    (root / "5-1").rename(folder)
    save(folder / "attempt.json", {**runs[-1], "created_at": retry["created_at"]})
    job.update(run_id=1, run_attempt=2, html_url=f"{BASE}1/job/15")
    save(folder / "jobs.json", dict(total_count=1, jobs=[job]))
    save(folder / "environment.json", {**details, "evidence": job["html_url"] + "#step:4:5"})
    return folder, job


def test_retry_has_its_own_creation_time_and_queue(tmp_path):
    folder, job = retry_fixture(tmp_path)
    result = assess(tmp_path)
    assert result["measured"] and result["first_five"] == [11, 12, 13, 14, 15]
    retry = result["attempts"][-1]
    assert (retry["run_id"], retry["attempt"], retry["queue_s"]) == (1, 2, 11)

    # Even when the job is later than the original run, it cannot precede its own attempt.
    attempt = json.loads((folder / "attempt.json").read_text())
    save(folder / "attempt.json", {**attempt, "created_at": job["started_at"]})
    result = assess(tmp_path)
    assert not result["measured"] and result["first_five"][-1] == 15
    assert result["attempts"][-1]["queue_s"] is None
    assert result["attempts"][-1]["state"] == "missing_evidence"


@pytest.mark.parametrize("number,created", [(1, "2026-12-16T01:00:00Z"), (2, None), (2, "2026-12-16T00:00:00Z")])
def test_attempt_creation_must_match_or_follow_the_run(tmp_path, number, created):
    retry_fixture(tmp_path)
    path = tmp_path / f"1-{number}" / "attempt.json"
    save(path, {**json.loads(path.read_text()), "created_at": created})
    with pytest.raises(ValueError, match="created_at|creation time"):
        assess(tmp_path)


def test_retry_cannot_predate_the_previous_retry_even_without_a_job(tmp_path):
    folder, _ = retry_fixture(tmp_path)
    retry = json.loads((folder / "attempt.json").read_text())
    inventory = json.loads((tmp_path / "runs.json").read_text())
    inventory["workflow_runs"][-1].update(run_attempt=3, conclusion="cancelled")
    save(tmp_path / "runs.json", inventory)
    third = tmp_path / "1-3"
    third.mkdir()
    save(
        third / "attempt.json",
        {**retry, "run_attempt": 3, "conclusion": "cancelled", "created_at": "2026-12-16T03:00:00Z"},
    )
    save(third / "jobs.json", dict(total_count=0, jobs=[]))
    with pytest.raises(ValueError, match="creation time"):
        assess(tmp_path)


def test_no_success_substitution_missing_job_or_timestamp(tmp_path):
    job, _, _ = fixture(tmp_path, 6)
    save(tmp_path / "1-1/jobs.json", dict(total_count=0, jobs=[]))
    assert not assess(tmp_path)["measured"]
    job["completed_at"] = None
    save(tmp_path / "6-1/jobs.json", dict(total_count=1, jobs=[job]))
    assert next(r for r in assess(tmp_path)["attempts"] if r["run_id"] == 6)["runtime_s"] is None
    job["started_at"] = "2026-12-16T06:00:00"
    save(tmp_path / "6-1/jobs.json", dict(total_count=1, jobs=[job]))
    with pytest.raises(ValueError, match="offset"):
        assess(tmp_path)


def test_duplicate_bad_identity_and_local_order(tmp_path):
    _, run, _ = fixture(tmp_path, 1)
    with pytest.raises(ValueError, match="disagree"):
        report(tmp_path, WORKFLOW, CI_ARM_ORDER[::-1])
    for mutation in (
        {"id": True},
        {"workflow_id": 0},
        {"event": "schedule"},
        {"path": "other"},
        {"head_sha": "abc"},
        {},
    ):
        save(tmp_path / "runs.json", dict(total_count=2, workflow_runs=[run, {**run, **mutation}]))
        with pytest.raises(ValueError):
            assess(tmp_path)


@pytest.mark.parametrize(
    "parents,base,expected",
    [
        ([SHA], None, False),
        ([SHA, SHA], None, False),
        ([SHA, "e" * 40], None, False),
        (["e" * 40, "e" * 40, SHA], None, False),
        (["invalid", SHA], None, False),
        (["e" * 40, SHA], "c" * 40, False),
        (["e" * 40, SHA], "e" * 40, True),
        (["e" * 40, SHA], None, True),
    ],
)
def test_synthetic_parent_order_and_attempt_base(tmp_path, parents, base, expected):
    _, run, details = fixture(tmp_path, 5)
    run["event"] = "pull_request"
    run["pull_requests"] = [] if not base else [{"head": {"sha": SHA}, "base": {"sha": base}}]
    change_attempt(tmp_path, run)
    folder = tmp_path / "5-1"
    merge = "a" * 40
    save(folder / "environment.json", {**details, "checkout_sha": merge})
    save(folder / "checkout.json", {"sha": merge, "parents": [{"sha": p} for p in parents]})
    result = assess(tmp_path)
    assert result["measured"] is expected
    if expected:
        assert result["attempts"][-1]["environment"]["attempt_base_sha"] == base


def test_distinct_head_in_attempt_reference_is_not_a_fallback(tmp_path):
    _, run, details = fixture(tmp_path, 5)
    run["event"] = "pull_request"
    run["pull_requests"] = [{"head": {"sha": "f" * 40}, "base": {"sha": "c" * 40}}]
    change_attempt(tmp_path, run)
    folder = tmp_path / "5-1"
    merge = "a" * 40
    save(folder / "environment.json", {**details, "checkout_sha": merge})
    save(folder / "checkout.json", {"sha": merge, "parents": [{"sha": "c" * 40}, {"sha": SHA}]})
    assert not assess(tmp_path)["measured"]


def test_declared_start_rejects_earlier_runs_by_utc_instant(tmp_path):
    fixture(tmp_path, 5)
    marker = tmp_path / "start"
    marker.write_text("2026-12-16\n")
    run = json.loads((tmp_path / "1-1/attempt.json").read_text())
    run["created_at"] = "2026-12-15T23:00:00-01:00"
    inventory = json.loads((tmp_path / "runs.json").read_text())
    inventory["workflow_runs"][-1] = run
    save(tmp_path / "1-1/attempt.json", run)
    save(tmp_path / "runs.json", inventory)
    assert assess(tmp_path)["measured"]
    marker.write_text("2026-12-17\n")
    with pytest.raises(ValueError, match="before the declared window"):
        assess(tmp_path)
    marker.write_text("20261216")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        assess(tmp_path)


def test_undated_snapshot_remains_identifiable(tmp_path):
    fixture(tmp_path)
    assert assess(tmp_path)["window_start_utc"] is None
    (tmp_path / "start").write_text("2026-12-15")
    assert assess(tmp_path)["window_start_utc"] == "2026-12-15"


def test_job_before_workflow_cannot_be_replaced_by_a_later_success(tmp_path):
    fixture(tmp_path, 6)
    path = tmp_path / "2-1/jobs.json"
    jobs = json.loads(path.read_text())
    jobs["jobs"][0]["created_at"] = "2026-12-16T01:59:45+00:00"
    save(path, jobs)
    summary = assess(tmp_path)
    assert summary["first_five"] == [11, 12, 13, 14, 15]
    assert not summary["measured"] and summary["minimum_headroom_s"] is None
    row = summary["attempts"][1]
    assert row["state"] == "missing_evidence" and not row["complete_timing"]
    assert row["queue_s"] is None and row["runtime_s"] == 5400


@pytest.mark.parametrize("mutation", ["step", "line", "id"])
def test_cache_log_reference_requires_positive_coordinates_and_integer_job_id(tmp_path, mutation):
    fixture(tmp_path, 5)
    path = tmp_path / "1-1/environment.json"
    record = json.loads(path.read_text())
    if mutation == "id":
        record["job_id"] = float(record["job_id"])
    else:
        coords = "0:5" if mutation == "step" else "4:0"
        record["evidence"] = record["evidence"].split("#")[0] + "#step:" + coords
    save(path, record)
    assert not assess(tmp_path)["measured"]


@pytest.mark.parametrize(
    "mutation",
    [
        "post_save", "other_arm", "missing", "wrong_pin", "skipped", "running",
        "duplicate_number", "float_number", "duplicate_setup", "before_start", "after_lint", "reversed",
    ],
)
def test_only_the_pinned_dependency_restore_can_supply_cache_evidence(tmp_path, mutation):
    fixture(tmp_path, 6)
    folder = tmp_path / "1-1"
    jobs = json.loads((folder / "jobs.json").read_text())
    steps = jobs["jobs"][0]["steps"]
    setup = steps[0]
    record = json.loads((folder / "environment.json").read_text())
    # A cold runner can save a cache after testing. Its post step is a different observation.
    steps.append({**setup, "name": f"Post Run {SETUP_UV}", "number": 21})
    if mutation == "post_save":
        record["evidence"] = record["evidence"].replace("#step:4:", "#step:21:")
    elif mutation == "other_arm":
        record["evidence"] = record["evidence"].replace("#step:4:", "#step:7:")
    elif mutation == "missing":
        del steps[0]
    elif mutation == "wrong_pin":
        setup["name"] = "Run astral-sh/setup-uv@" + "a" * 40
    elif mutation == "skipped":
        setup["conclusion"] = "skipped"
    elif mutation == "running":
        setup["status"] = "in_progress"
    elif mutation == "duplicate_number":
        steps[-1]["number"] = setup["number"]
    elif mutation == "float_number":
        setup["number"] = 4.0
    elif mutation == "duplicate_setup":
        steps.insert(1, {**setup, "number": 5})
    elif mutation == "before_start":
        setup["started_at"] = jobs["jobs"][0]["created_at"]
    elif mutation == "after_lint":
        setup["completed_at"] = steps[1]["completed_at"]
    elif mutation == "reversed":
        setup["started_at"], setup["completed_at"] = setup["completed_at"], setup["started_at"]
    save(folder / "jobs.json", jobs)
    save(folder / "environment.json", record)
    result = assess(tmp_path)
    assert result["first_five"] == [11, 12, 13, 14, 15]
    assert result["attempts"][0]["state"] == "missing_evidence"
    assert not result["measured"] and result["minimum_headroom_s"] is None


def test_cache_step_uses_api_number_even_when_position_changes(tmp_path):
    job, _, details = fixture(tmp_path, 5)
    setup = job["steps"][0]
    setup["number"] = 5
    job["steps"].append({**setup, "name": f"Post Run {SETUP_UV}", "number": 21})
    save(tmp_path / "5-1/jobs.json", dict(total_count=1, jobs=[job]))
    details["evidence"] = job["html_url"] + "#step:5:37"
    save(tmp_path / "5-1/environment.json", details)
    assert assess(tmp_path)["measured"]


def test_setup_failure_keeps_a_completed_restore_without_success_credit(tmp_path):
    job, run, _ = fixture(tmp_path)
    setup = job["steps"][0]
    job.update(steps=[setup], conclusion="failure", completed_at=setup["completed_at"])
    change_attempt(tmp_path, {**run, "conclusion": "failure"})
    save(tmp_path / "1-1/jobs.json", dict(total_count=1, jobs=[job]))
    result = assess(tmp_path)
    row = result["attempts"][0]
    assert row["environment"]["cache"] == "cold"
    assert row["state"] == "incomplete" and row["setup_s"] is None
    assert not result["first_five"] and not result["measured"]


def test_unfinished_job_keeps_step_durations_and_breaks_start_ties_by_number(tmp_path):
    job, run, _ = fixture(tmp_path)
    setup, lint, docs = job["steps"][:3]
    docs.update(started_at=lint["started_at"], completed_at=None, status="in_progress", conclusion=None)
    job.update(steps=[setup, lint, docs], status="in_progress", conclusion=None)
    del job["completed_at"]
    change_attempt(tmp_path, {**run, "status": "in_progress", "conclusion": None})
    save(tmp_path / "1-1/jobs.json", dict(total_count=1, jobs=[job]))
    result = assess(tmp_path)
    row = result["attempts"][0]
    assert row["last_started_step"] == {"number": 8, "arm": CI_ARM_ORDER[1], "duration_s": None}
    assert row["longest_timed_step"] == {"number": 7, "arm": CI_ARM_ORDER[0], "duration_s": 100}
    assert row["state"] == "incomplete" and row["runtime_s"] is None
    assert row["arms_s"] == {"lint": 100} and row["dominant_arm"] == "lint"
    assert not row["complete_timing"] and not result["first_five"] and not result["measured"]


def test_conflicting_cache_observations_cannot_supply_both_cache_states(tmp_path):
    fixture(tmp_path, 5)
    path = tmp_path / "1-1/environment.json"
    path.write_text('{"cache": "warm", ' + path.read_text()[1:])
    with pytest.raises(ValueError, match="duplicate field"):
        assess(tmp_path)


def test_run_needs_a_creation_instant_even_without_a_start_file(tmp_path):
    _, run, _ = fixture(tmp_path)
    change_attempt(tmp_path, {**run, "created_at": None})
    with pytest.raises(ValueError, match="missing workflow creation time"):
        assess(tmp_path)
