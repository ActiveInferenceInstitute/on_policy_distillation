"""Durable test-isolation soak report contract."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest


def _load_soak_module(project_root: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "run_test_isolation_soak",
        project_root / "scripts" / "run_test_isolation_soak.py",
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _green_row(index: int, seed: int) -> dict[str, object]:
    return {
        "run_index": index,
        "shuffle_seed": seed,
        "returncode": 0,
        "ok": True,
        "summary": "TOTAL: 529 passed, 0 failed, 1 skipped across 11 chunks",
        "passed": 529,
        "failed": 0,
        "skipped": 1,
        "chunk_count": 11,
        "failed_chunk_ids": [],
        "failed_tests": [],
        "diagnostics_complete": True,
    }


def _red_row(soak: ModuleType, index: int, seed: int) -> dict[str, object]:
    row = {
        "run_index": index,
        "shuffle_seed": seed,
        "returncode": 1,
        "ok": False,
        "summary": "TOTAL: 528 passed, 1 failed, 1 skipped across 11 chunks",
        "passed": 528,
        "failed": 1,
        "skipped": 1,
        "chunk_count": 11,
        "stdout_tail": [
            "chunk 4/11 [EXIT 1]: tests/test_alpha.py tests/test_beta.py",
            "FAILED tests/test_alpha.py::test_order_sensitive - AssertionError: leaked state",
            "TOTAL: 528 passed, 1 failed, 1 skipped across 11 chunks",
        ],
        "stderr_tail": [],
    }
    return soak.attach_failure_diagnostics(row)


def test_parse_total_line_extracts_chunked_summary(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    payload = """
shuffle-seed: 61300 (deterministic file-order shuffle)
chunk 1/2 [ok]: 8 passed in 3.21s
chunk 2/2 [ok]: 7 passed, 1 skipped in 2.98s
TOTAL: 15 passed, 0 failed, 1 skipped across 2 chunks
"""

    totals = soak.parse_total_line(payload)

    assert totals == {
        "passed": 15,
        "failed": 0,
        "skipped": 1,
        "chunks": 2,
        "summary": "TOTAL: 15 passed, 0 failed, 1 skipped across 2 chunks",
    }


def test_soak_report_distinguishes_partial_and_complete_runs(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    green_row = _green_row(1, 61300)

    partial = soak.build_report([green_row], required_runs=5)
    complete = soak.build_report([_green_row(index + 1, 61300 + index) for index in range(5)], required_runs=5)

    assert partial["all_runs_green"] is True
    assert partial["complete_soak"] is False
    assert partial["max_consecutive_green_count"] == 1
    assert complete["all_runs_green"] is True
    assert complete["complete_soak"] is True
    assert complete["max_consecutive_green_count"] == 5


def test_soak_report_resets_consecutive_count_on_failure(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    rows = [
        _green_row(1, 61300),
        _green_row(2, 61301),
        _red_row(soak, 3, 61302),
        _green_row(4, 61303),
    ]

    report = soak.build_report(rows, required_runs=3)

    assert report["all_runs_green"] is False
    assert report["complete_soak"] is False
    assert report["max_consecutive_green_count"] == 2
    assert report["trailing_consecutive_green_count"] == 1


def test_failure_diagnostics_extract_chunk_and_failed_test(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    row = _red_row(soak, 1, 61300)

    assert row["failed_chunk_ids"] == [4]
    assert row["failed_tests"] == ["tests/test_alpha.py::test_order_sensitive"]
    assert row["diagnostics_complete"] is True


def test_validate_report_accepts_complete_soak(project_root: Path, tmp_path: Path) -> None:
    soak = _load_soak_module(project_root)
    report = soak.build_report([_green_row(index + 1, 61300 + index) for index in range(5)], required_runs=5)
    report_path = tmp_path / "soak.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")

    assert soak.validate_report_payload(report, require_complete=True) == []
    assert soak.main(["--validate-report", str(report_path), "--require-complete"]) == 0


def test_validate_report_rejects_false_complete_soak(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    report = soak.build_report([_green_row(1, 61300)], required_runs=5)
    report["complete_soak"] = True

    issues = soak.validate_report_payload(report)

    assert any("complete_soak" in issue for issue in issues)


def test_validate_report_rejects_red_rows_without_diagnostics(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    row = _red_row(soak, 1, 61300)
    row["stdout_tail"] = []
    row["failed_chunk_ids"] = []
    row["failed_tests"] = []
    row["diagnostics_complete"] = False
    report = soak.build_report([row], required_runs=5)

    issues = soak.validate_report_payload(report)

    assert any("red without complete failure diagnostics" in issue for issue in issues)


def test_validate_report_rejects_non_consecutive_seeds(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    report = soak.build_report([_green_row(1, 61300), _green_row(2, 61302)], required_runs=2)

    issues = soak.validate_report_payload(report)

    assert any("consecutive" in issue for issue in issues)


def test_validate_report_rejects_malformed_totals(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    row = _green_row(1, 61300)
    row["summary"] = "TOTAL: 528 passed, 0 failed, 1 skipped across 11 chunks"
    report = soak.build_report([row], required_runs=1)

    issues = soak.validate_report_payload(report)

    assert any("passed disagrees" in issue for issue in issues)


def test_validate_report_missing_file_fails_closed(project_root: Path, tmp_path: Path) -> None:
    soak = _load_soak_module(project_root)
    missing = tmp_path / "absent-soak.json"

    assert soak.main(["--validate-report", str(missing), "--require-complete"]) == 1


def test_validate_report_rejects_failed_chunk_even_if_flagged_ok(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    report = soak.build_report([_green_row(index + 1, 61300 + index) for index in range(5)], required_runs=5)
    report["rows"][0]["stdout_tail"] = ["chunk 4/11 [EXIT 1]: tests/test_alpha.py"]
    report["failed_chunk_ids"] = [4]
    report["complete_soak"] = True

    issues = soak.validate_report_payload(report, require_complete=True)

    assert any("failed chunk ids present" in issue for issue in issues)


def test_gate_soak_arm_fails_closed_on_missing_incomplete_and_red_reports(
    project_root: Path, tmp_path: Path
) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("gate", project_root / "scripts" / "gate.py")
    assert spec is not None and spec.loader is not None
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    soak = _load_soak_module(project_root)

    missing = tmp_path / "missing.json"
    assert gate.run_commands("soak", gate.soak_commands(missing)) != 0

    incomplete = tmp_path / "incomplete.json"
    incomplete.write_text(
        json.dumps(soak.build_report([_green_row(1, 61300)], required_runs=5)), encoding="utf-8"
    )
    assert gate.run_commands("soak", gate.soak_commands(incomplete)) != 0

    red = tmp_path / "red.json"
    red.write_text(
        json.dumps(soak.build_report([_red_row(soak, 1, 61300)], required_runs=5)), encoding="utf-8"
    )
    assert gate.run_commands("soak", gate.soak_commands(red)) != 0

    complete = tmp_path / "complete.json"
    complete.write_text(
        json.dumps(
            soak.build_report([_green_row(index + 1, 61300 + index) for index in range(5)], required_runs=5)
        ),
        encoding="utf-8",
    )
    assert gate.run_commands("soak", gate.soak_commands(complete)) == 0


@pytest.mark.parametrize("stream", ["stdout_tail", "stderr_tail"])
def test_all_retained_totals_must_match_the_row(project_root: Path, stream: str) -> None:
    soak = _load_soak_module(project_root)
    rows = [_green_row(i + 1, 61300 + i) for i in range(5)]
    report = soak.build_report(rows, required_runs=5)
    row = rows[0]
    row[stream] = [row["summary"]]
    assert soak.validate_report_payload(report, require_complete=True) == []
    for line in ("TOTAL: 528 passed, 1 failed, 1 skipped across 11 chunks", "TOTAL: truncated"):
        row[stream] = [line, row["summary"]]
        issues = soak.validate_report_payload(report, require_complete=True)
        assert any(stream in issue and "TOTAL" in issue for issue in issues)


def test_soak_snapshots_preserve_prior_sessions_and_detect_intervening_writes(project_root, tmp_path):
    soak = _load_soak_module(project_root)
    output = tmp_path / "soak.json"
    original = b'{"interrupted": true}\n'
    output.write_bytes(original)
    rows = [_green_row(1, 61300)]
    first = soak.write_report(rows, required_runs=5, output_path=output)
    (backup,) = tmp_path.glob("soak.json.*.previous")
    assert backup.read_bytes() == original
    with output.open("rb") as reader:
        rows.append(_green_row(2, 61301))
        second = soak.write_report(rows, required_runs=5, output_path=output, previous=first)
        assert json.load(reader) == first
    assert json.loads(output.read_bytes()) == second
    assert first["run_count"] == len(first["rows"]) == 1
    assert backup.read_bytes() == original
    output.write_bytes(b"other session")
    with pytest.raises(ValueError, match="changed between runs"):
        soak.write_report(rows, required_runs=5, output_path=output, previous=second)
    assert output.read_bytes() == b"other session"
    assert set(tmp_path.iterdir()) == {output, backup}


def test_soak_will_not_write_through_a_link(project_root, tmp_path):
    soak = _load_soak_module(project_root)
    source = tmp_path / "other"
    source.write_bytes(b"preserve")
    output = tmp_path / "soak.json"
    output.symlink_to(source)
    with pytest.raises(ValueError, match="regular file"):
        soak.write_report([_green_row(1, 61300)], required_runs=5, output_path=output)
    assert output.is_symlink() and source.read_bytes() == b"preserve"


def test_diagnostic_run_cannot_lower_five_run_closure_floor(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    report = soak.build_report([_green_row(1, 61300)], required_runs=1)
    assert report["all_runs_green"] is True and report["complete_soak"] is False
    assert soak.validate_report_payload(report) == []
    assert soak.validate_report_payload(report, require_complete=True)
    report["complete_soak"] = True
    assert soak.validate_report_payload(report, require_complete=True)


@pytest.mark.parametrize("damage", ["summary", "no_chunks", "failed_test", "boolean", "bad_count", "bad_tail"])
def test_five_green_flags_do_not_replace_evidence(project_root: Path, damage: str) -> None:
    soak = _load_soak_module(project_root)
    rows = [_green_row(i + 1, 61300 + i) for i in range(5)]
    if damage == "summary":
        del rows[0]["summary"]
    elif damage == "no_chunks":
        rows[0]["chunk_count"] = 0
        rows[0]["summary"] = "TOTAL: 529 passed, 0 failed, 1 skipped across 0 chunks"
    elif damage == "failed_test":
        rows[0]["stdout_tail"] = ["FAILED tests/test_alpha.py::test_order_sensitive"]
        soak.attach_failure_diagnostics(rows[0])
    elif damage == "boolean":
        rows[0]["returncode"] = False
    elif damage == "bad_count":
        rows[0]["passed"] = "invalid"
    elif damage == "bad_tail":
        rows[0]["stderr_tail"] = 3
    report = soak.build_report(rows, required_runs=5)
    assert soak.validate_report_payload(report, require_complete=True)


def test_recorded_commands_bind_the_run_seeds(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    rows = [_green_row(i + 1, 61300 + i) for i in range(5)]
    for row in rows:
        row["command"] = ["python", "run_tests_chunked.py", "--shuffle-seed", str(row["shuffle_seed"])]
    report = soak.build_report(rows, required_runs=5)
    assert not soak.validate_report_payload(report, require_complete=True)
    for tail in [[], ["--shuffle-seed"], ["--shuffle-seed", "27"], ["--shuffle-seed", "61300", "--shuffle-seed=4"]]:
        rows[0]["command"] = ["python", "run_tests_chunked.py", *tail]
        assert any(
            "command disagrees" in issue for issue in soak.validate_report_payload(report, require_complete=True)
        )


def test_truncated_tail_still_identifies_failed_chunks(project_root: Path) -> None:
    soak = _load_soak_module(project_root)
    row = _red_row(soak, 1, 61300)
    row["stdout_tail"] = [
        "TOTAL: 528 passed, 1 failed, 1 skipped across 11 chunks",
        "FAIL: chunk(s) [4, 9] did not exit clean",
    ]
    assert soak.attach_failure_diagnostics(row)["failed_chunk_ids"] == [4, 9]
