import sys
import urllib.parse

import pytest

from scripts import daily_refresh_claim
from scripts.daily_refresh_claim import evaluate_claim


def _run(
    run_id: int,
    created_at: str,
    *,
    event: str = "workflow_dispatch",
    title: str = "Daily data refresh [normal]",
    attempt: int = 1,
):
    return {
        "id": run_id,
        "created_at": created_at,
        "event": event,
        "display_title": title,
        "run_attempt": attempt,
    }


def test_earliest_normal_run_owns_eastern_day():
    external = _run(100, "2026-09-28T06:00:02Z")
    delayed_schedule = _run(
        200,
        "2026-09-28T12:49:28Z",
        event="schedule",
        title="Daily data refresh [schedule]",
    )

    result = evaluate_claim(
        current_run=external,
        workflow_runs=[delayed_schedule, external],
    )
    assert result["claimed"] is True
    assert result["claim_date"] == "2026-09-28"
    assert result["owner_run_id"] == 100


def test_delayed_github_schedule_cannot_repeat_external_refresh():
    external = _run(100, "2026-09-28T06:00:02Z")
    delayed_schedule = _run(
        200,
        "2026-09-28T12:49:28Z",
        event="schedule",
        title="Daily data refresh [schedule]",
    )

    result = evaluate_claim(
        current_run=delayed_schedule,
        workflow_runs=[external, delayed_schedule],
    )
    assert result["claimed"] is False
    assert result["owner_run_id"] == 100


def test_provider_free_recovery_never_blocks_normal_claim():
    recovery = _run(
        50,
        "2026-09-28T05:30:00Z",
        title="Daily data refresh [provider-free-recovery]",
    )
    normal = _run(100, "2026-09-28T06:00:02Z")

    result = evaluate_claim(current_run=normal, workflow_runs=[recovery, normal])
    assert result["claimed"] is True
    assert result["owner_run_id"] == 100


def test_normal_rerun_attempt_cannot_reissue_provider_refresh():
    normal = _run(100, "2026-09-28T06:00:02Z", attempt=2)
    result = evaluate_claim(current_run=normal, workflow_runs=[normal])
    assert result["claimed"] is False
    assert "provider-free recovery" in result["reason"]


def test_claim_date_uses_eastern_calendar_day():
    run = _run(100, "2026-09-28T03:30:00Z")
    result = evaluate_claim(current_run=run, workflow_runs=[run])
    assert result["claim_date"] == "2026-09-27"


def test_off_branch_dispatch_cannot_own_main_refresh():
    other = dict(_run(10, "2026-09-28T05:20:00Z"), head_branch="feature")
    normal = dict(_run(20, "2026-09-28T06:00:00Z"), head_branch="main")
    result = evaluate_claim(current_run=normal, workflow_runs=[other, normal])
    assert result["claimed"] is True
    with pytest.raises(RuntimeError, match="No eligible normal refresh"):
        evaluate_claim(current_run=other, workflow_runs=[other])


def test_claim_reads_every_page_and_refuses_incomplete_results(monkeypatch, tmp_path):
    output = tmp_path / "output"
    current = _run(101, "2026-09-28T06:10:02Z")
    runs = [current] + [_run(i, "2026-09-28T06:00:02Z") for i in range(100, 0, -1)]
    listing = runs.copy()

    def github(url, token):
        if url.endswith("/runs/101"):
            return current
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        assert params["branch"] == ["main"]
        assert params["created"] == [">=2026-09-28T00:00:00Z"]
        page = int(params["page"][0])
        return {"total_count": len(runs), "workflow_runs": listing[(page - 1) * 100:page * 100]}

    monkeypatch.setattr(daily_refresh_claim, "_github_json", github)
    monkeypatch.setenv("GITHUB_TOKEN", "test")
    monkeypatch.setattr(sys, "argv", ["claim", "--repository", "owner/name", "--run-id", "101",
                                     "--github-output", str(output)])
    assert daily_refresh_claim.main() == 0
    assert "claimed=false" in output.read_text() and "owner_run_id=1" in output.read_text()
    output.unlink()
    listing.pop()
    with pytest.raises(RuntimeError, match="run list"):
        daily_refresh_claim.main()
    assert not output.exists()
