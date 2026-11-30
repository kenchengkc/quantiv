from pathlib import Path

import yaml

from scripts.production_smoke_gate import evaluate_smoke


ROOT = Path(__file__).resolve().parents[2]


def test_only_a_merged_pin_or_explicit_main_repair_can_advance_discovery():
    workflow = yaml.safe_load((ROOT / ".github/workflows/frontend-publication.yml").read_text())
    triggers = workflow[True]
    assert set(triggers) == {"push", "workflow_dispatch", "schedule", "deployment_status"}
    assert triggers["push"] == {"branches": ["main"], "paths": ["apps/frontend/frontend-release.json"]}
    assert workflow["permissions"] == {"contents": "read"}
    publish = workflow["jobs"]["publish"]
    assert "github.ref == 'refs/heads/main'" in publish["if"]
    assert "github.event.deployment.creator.login == 'vercel[bot]'" in publish["if"]
    assert "github.event.deployment.environment == 'Production'" in publish["if"]
    assert "github.event.deployment_status.state == 'success'" in publish["if"]
    assert publish["steps"][0]["with"]["ref"] == "main"
    assert "frontend_release.py promote" in publish["steps"][-1]["run"]


def test_smoke_runs_after_successful_frontend_publish_job():
    result = evaluate_smoke(
        event_name="workflow_run",
        workflow_run={
            "id": 456,
            "name": "Frontend publication release",
            "conclusion": "success",
            "head_branch": "main",
        },
        jobs=[{"name": "publish", "conclusion": "success"}],
    )
    assert result["should_smoke"] is True


def test_smoke_skips_after_frontend_publish_job_is_skipped():
    result = evaluate_smoke(
        event_name="workflow_run",
        workflow_run={
            "id": 456,
            "name": "Frontend publication release",
            "conclusion": "success",
            "head_branch": "main",
        },
        jobs=[
            {"name": "gate", "conclusion": "success"},
            {"name": "publish", "conclusion": "skipped"},
        ],
    )
    assert result["should_smoke"] is False
    assert "skipped" in result["reason"]


def test_direct_push_and_manual_smoke_still_run():
    assert evaluate_smoke(
        event_name="push",
        workflow_run=None,
    )["should_smoke"] is True
    assert evaluate_smoke(
        event_name="workflow_dispatch",
        workflow_run=None,
    )["should_smoke"] is True


def test_failed_frontend_publication_does_not_smoke():
    result = evaluate_smoke(
        event_name="workflow_run",
        workflow_run={
            "id": 456,
            "name": "Frontend publication release",
            "conclusion": "failure",
            "head_branch": "main",
        },
        jobs=[{"name": "publish", "conclusion": "success"}],
    )
    assert result["should_smoke"] is False


def test_production_smoke_workflow_uses_publish_job_gate():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/production-smoke.yml").read_text()
    )
    gate = workflow["jobs"]["gate"]
    smoke = workflow["jobs"]["smoke"]

    assert workflow["permissions"]["actions"] == "read"
    assert workflow["permissions"]["contents"] == "read"
    assert "production_smoke_gate.py" in gate["steps"][1]["run"]
    assert smoke["needs"] == "gate"
    assert smoke["if"] == "needs.gate.outputs.should_smoke == 'true'"
