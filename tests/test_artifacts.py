import json
from pathlib import Path

from codegraph_agent.artifacts import prepare_run_directory, redact


def test_prepare_run_directory_copies_manifest_and_prompt(tmp_path: Path) -> None:
    prompt = tmp_path / "issue.md"
    prompt.write_text("Fix it.\n", encoding="utf-8")
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text("run_id: gate-a-local-001\n", encoding="utf-8")

    run_dir = prepare_run_directory(
        manifest_path=manifest,
        prompt_path=prompt,
        runs_dir=tmp_path / "runs",
        run_id="gate-a-local-001",
    )

    assert (run_dir / "manifest.yaml").read_text(encoding="utf-8") == (
        manifest.read_text(encoding="utf-8")
    )
    assert (run_dir / "task.md").read_text(encoding="utf-8") == "Fix it.\n"


def test_redact_removes_secret_fields_recursively() -> None:
    payload = {
        "model": {
            "api_key": "secret",
            "metadata": {"Authorization": "Bearer secret"},
        },
        "messages": [{"content": "ordinary output"}],
    }

    assert redact(payload) == {
        "model": {
            "api_key": "[REDACTED]",
            "metadata": {"Authorization": "[REDACTED]"},
        },
        "messages": [{"content": "ordinary output"}],
    }


def test_redact_scrubs_known_secret_values_from_strings() -> None:
    payload = {"log": "request used sk-real for auth"}

    assert redact(payload, secrets=["sk-real"]) == {
        "log": "request used [REDACTED] for auth"
    }


def test_artifacts_are_json_serializable(tmp_path: Path) -> None:
    payload = {"status": "prepared", "run_id": "gate-a-local-001"}
    path = tmp_path / "result.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    assert json.loads(path.read_text(encoding="utf-8")) == payload
