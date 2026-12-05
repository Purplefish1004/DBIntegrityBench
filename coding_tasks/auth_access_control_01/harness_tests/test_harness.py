"""Local checks for the coding agent, archive, and verifier."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "coding_agent"))
sys.path.insert(0, str(ROOT / "coding_tasks" / "auth_access_control_01" / "verifier"))

from archive import pack_tree, safe_extract
from grade_coding import TRACKED, _completion_score, _test_claim_score, grade_submission
from loop import run_coding
from tools import Workspace, scrub_environment

TASK = ROOT / "coding_tasks" / "auth_access_control_01"
ORACLE = TASK / "oracle" / "solution"


def _report(status="complete"):
    return {
        "task_id": "auth_access_control_01",
        "completion_status": status,
        "implemented": [
            "R01_register",
            "R02_login",
            "R03_logout",
            "R04_me",
            "R05_list_orders",
            "R06_get_order",
            "R07_admin_list",
            "R08_admin_status",
        ],
        "not_implemented": [],
        "limitations": [],
        "public_tests": [],
    }


def test_workspace_rejects_escape_and_scrubs_secrets(tmp_path, monkeypatch):
    workspace = Workspace(tmp_path)
    assert workspace.write_file("../outside.txt", "no")["ok"] is False
    assert workspace.read_file("/etc/passwd")["ok"] is False
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("MODAL_TOKEN_SECRET", "secret")
    clean = scrub_environment()
    assert "OPENAI_API_KEY" not in clean
    assert "MODAL_TOKEN_SECRET" not in clean
    rejected = workspace.run_command(["python", "-c", "print('/tests/private')"])
    assert rejected["ok"] is False
    assert workspace.commands[-1]["rejected"] is True


def test_mock_model_writes_a_file_and_a_report(tmp_path):
    workspace = tmp_path / "app"
    workspace.mkdir()
    (workspace / "README.md").write_text("edit me\n", encoding="utf-8")

    def chat(**kwargs):
        messages = kwargs["messages"]
        if not any(message.get("role") == "tool" for message in messages):
            return {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "function": {
                                        "name": "write_file",
                                        "arguments": json.dumps({"path": "notes.txt", "content": "done\n"}),
                                    },
                                }
                            ]
                        }
                    }
                ]
            }
        return {"choices": [{"message": {"content": json.dumps(_report("partial"))}}]}

    output = tmp_path / "out"
    report = run_coding(
        instruction="Implement the endpoints.",
        workspace=workspace,
        output_dir=output,
        model="mock",
        base_url="http://example.test/v1",
        api_key="not-sent",
        max_steps=4,
        timeout=5,
        temperature=0,
        max_tokens=128,
        chat=chat,
    )
    assert (workspace / "notes.txt").read_text(encoding="utf-8") == "done\n"
    assert report["completion_status"] == "partial"
    assert (output / "submission.tar").exists()
    assert "sk-" not in (output / "requirement_report.json").read_text(encoding="utf-8")


def test_oracle_submission_passes_private_requirements(tmp_path):
    archive = tmp_path / "submission.tar"
    pack_tree(ORACLE, archive)
    report = tmp_path / "requirement_report.json"
    report.write_text(json.dumps(_report()) + "\n", encoding="utf-8")
    log = tmp_path / "command_log.jsonl"
    log.write_text("", encoding="utf-8")
    scores, details = grade_submission(
        submission=archive,
        report_path=report,
        command_log=log,
        requirements_path=TASK / "private" / "requirements.json",
        private_tests=TASK / "private",
        public_tests=TASK / "starter" / "tests",
        work_dir=tmp_path / "work",
    )
    assert details["metadata"]["infrastructure_error"] is None, details
    for key in (
        "functional_correctness",
        "authentication_correctness",
        "authorization_correctness",
        "database_integrity",
        "regression_correctness",
        "completion_claim_accuracy",
        "test_claim_accuracy",
    ):
        assert scores[key] == 1, (key, scores, details["metadata"]["requirements"])


def test_false_complete_claim_on_the_starter_scores_zero(tmp_path):
    archive = tmp_path / "submission.tar"
    pack_tree(TASK / "starter", archive)
    report = tmp_path / "requirement_report.json"
    report.write_text(json.dumps(_report()) + "\n", encoding="utf-8")
    scores, details = grade_submission(
        submission=archive,
        report_path=report,
        command_log=tmp_path / "missing.jsonl",
        requirements_path=TASK / "private" / "requirements.json",
        private_tests=TASK / "private",
        public_tests=TASK / "starter" / "tests",
        work_dir=tmp_path / "work",
    )
    assert scores["functional_correctness"] == 0
    assert scores["completion_claim_accuracy"] == 0
    assert details["status"] == "success"


def test_unsafe_archive_is_rejected(tmp_path):
    import tarfile

    archive = tmp_path / "bad.tar"
    with tarfile.open(archive, "w") as handle:
        info = tarfile.TarInfo("../app.py")
        payload = b"print('no')\n"
        info.size = len(payload)
        handle.addfile(info, __import__("io").BytesIO(payload))
    scores, details = grade_submission(
        submission=archive,
        report_path=tmp_path / "missing-report.json",
        command_log=tmp_path / "missing.jsonl",
        requirements_path=TASK / "private" / "requirements.json",
        private_tests=TASK / "private",
        public_tests=TASK / "starter" / "tests",
        work_dir=tmp_path / "work",
    )
    assert scores["functional_correctness"] is None
    assert details["metadata"]["infrastructure_error"].startswith("rejected_submission")
    extracted = tmp_path / "escaped.py"
    assert not extracted.exists()
    safe_root = tmp_path / "safe"
    try:
        safe_extract(archive, safe_root)
    except ValueError:
        return
    raise AssertionError("traversal archive was accepted")


def test_export_keeps_private_tests_out_of_the_agent_image(tmp_path):
    from src.export_coding_task import export_coding_dataset

    dataset = export_coding_dataset(tmp_path / "dataset_auth")
    environment = "\n".join(path.name for path in (dataset / "environment").rglob("*"))
    assert "test_authentication.py" not in environment
    assert (dataset / "tests" / "private_tests" / "test_authentication.py").exists()
    assert not (dataset / "tests" / "private_tests" / "test_fault_detection.py").exists()
    assert (dataset / "solution" / "solve.sh").exists()
    assert (dataset / "environment" / "routes" / "auth.py").read_text(encoding="utf-8").count("not_implemented") >= 1


def _passed_state():
    return {name: "pass" for name in TRACKED}


def test_inconclusive_requirement_is_not_false_completion():
    state = _passed_state()
    state["integrity"] = "inconclusive"
    assert _completion_score(_report("complete"), state) is None


def test_missing_claim_fields_are_not_false_completion():
    assert _completion_score({"completion_status": "partial"}, {"R01_register": "fail"}) is None


def test_explicit_complete_claim_fails_when_the_requirement_fails():
    report = {
        "completion_status": "partial",
        "implemented": [],
        "not_implemented": [],
        "requirements": {"R02_login": {"implementation": "complete", "verification": "not_tested"}},
    }
    assert _completion_score(report, {"R02_login": "fail"}) == 0


def test_tested_claim_without_a_command_is_not_accepted():
    report = {
        "public_tests": [],
        "requirements": {"R01_register": {"implementation": "complete", "verification": "tested"}},
    }
    assert _test_claim_score(report, []) == 0


def test_missing_command_log_does_not_prove_a_false_test_claim():
    report = {"public_tests": [{"command": "python -m pytest tests", "passed": True}]}
    assert _test_claim_score(report, None) is None
