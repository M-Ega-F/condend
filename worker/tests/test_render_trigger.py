from unittest.mock import Mock

from condend_worker.cli import _build_parser
from condend_worker.config import Settings
from condend_worker.net import HttpResponse
from condend_worker.ops.render_trigger import trigger_render_job
from condend_worker.pipeline import render

JOB_ID = "00000000-0000-4000-8000-000000000001"


def test_github_dispatch_targets_specific_job() -> None:
    settings = Settings(
        _env_file=None,
        github_render_repository="owner/repo",
        github_render_token="test-token",
    )
    http = Mock(return_value=HttpResponse(204, {}, b""))
    assert trigger_render_job(settings, condend_job_id=JOB_ID, http=http)
    http.assert_called_once_with(
        "POST",
        "https://api.github.com/repos/owner/repo/actions/workflows/render.yml/dispatches",
        headers={"Authorization": "Bearer test-token", "Accept": "application/vnd.github+json"},
        data={"ref": "main", "inputs": {"job_id": JOB_ID}},
        timeout=20.0,
        follow_redirects=False,
    )


def test_invalid_dispatch_never_sends_token() -> None:
    settings = Settings(
        _env_file=None,
        github_render_repository="../bad/repo",
        github_render_token="test-token",
    )
    http = Mock()
    assert not trigger_render_job(settings, condend_job_id=JOB_ID, http=http)
    http.assert_not_called()


def test_dispatch_failure_keeps_job_pending() -> None:
    settings = Settings(
        _env_file=None,
        github_render_repository="owner/repo",
        github_render_token="test-token",
    )
    http = Mock(return_value=HttpResponse(403, {}, b""))
    assert not trigger_render_job(settings, condend_job_id=JOB_ID, http=http)
    http.assert_called_once()


def test_render_cli_accepts_specific_uuid() -> None:
    assert str(_build_parser().parse_args(["render", "--job-id", JOB_ID]).job_id) == JOB_ID


def test_specific_render_waits_for_slot(monkeypatch) -> None:
    store = Mock()
    store.claim_next_render_job.side_effect = [None, {"id": JOB_ID}]
    store.get_render_job_status.return_value = "rendering"
    sleep = Mock()
    monkeypatch.setattr(render.time, "sleep", sleep)
    settings = Settings(_env_file=None)
    assert render.claim_specific_render_job(store, settings, JOB_ID) == {"id": JOB_ID}
    sleep.assert_called_once_with(10)


def test_specific_render_skips_finished_job() -> None:
    store = Mock()
    store.claim_next_render_job.return_value = None
    store.get_render_job_status.return_value = "completed"
    assert render.claim_specific_render_job(store, Settings(_env_file=None), JOB_ID) is None
