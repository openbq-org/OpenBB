"""Exercise the public feed contract with synthetic postings."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from openbb_core.app.model.abstract.error import OpenBBError
from pydantic import ValidationError

from openbb_tensorust.models import job_postings
from openbb_tensorust.models.job_postings import TensorustJobPostingsFetcher as Fetcher

PARAMS = {"location": "New York", "keywords": "C++ & data"}


@pytest.fixture
def snapshot():
    observed = "2026-01-10T10:00:00Z"
    return {
        "sample_status": {
            "product": "linkedin-jobs",
            "id": "sample",
            "observed_at": observed,
            "cap_reached": False,
            "item_count": 1,
            "warnings": [],
            "review_url": "https://example.org/",
        },
        "items": [
            {
                "id": "linkedin:123",
                "sample_id": "sample",
                "observed_at": observed,
                "title": "Engineer",
                "salary": None,
                "url": "https://example.org/job",
            }
        ],
    }


def test_public_snapshot(monkeypatch, snapshot):
    request = AsyncMock(return_value=snapshot)
    monkeypatch.setattr(job_postings, "amake_request", request)
    result = asyncio.run(
        Fetcher.fetch_data(params=PARAMS, credentials={"other": "ignored"})
    )
    request.assert_awaited_once_with(
        "https://tools.tensorust.com/research-feeds/linkedin-jobs",
        params={**PARAMS, "format": "json", "channel": "openbb"},
        timeout=30,
        allow_redirects=False,
        response_callback=job_postings._read_sample,
    )
    assert result.metadata["sample_status"]["item_count"] == 1
    assert result.result[0].salary is None
    assert result.result[0].published_at is None


def test_empty_sample(snapshot):
    snapshot["items"] = []
    snapshot["sample_status"]["item_count"] = 0
    result = Fetcher.transform_data(Fetcher.transform_query(PARAMS), snapshot)
    assert result.result == []
    assert result.metadata["sample_status"]["item_count"] == 0


@pytest.mark.parametrize("value", ["  ", "x" * 101])
def test_invalid_input(value):
    with pytest.raises(ValidationError):
        Fetcher.transform_query({**PARAMS, "keywords": value})


@pytest.mark.parametrize("code", [429, 503])
def test_unavailable(code):
    with pytest.raises(OpenBBError, match="15 minutes"):
        asyncio.run(job_postings._read_sample(Mock(status=code), None))


def test_mixed_snapshot(snapshot):
    snapshot["items"][0]["sample_id"] = "different"
    with pytest.raises(OpenBBError, match="different snapshots"):
        Fetcher.transform_data(Fetcher.transform_query(PARAMS), snapshot)


@pytest.mark.integration
def test_economy_command(monkeypatch, snapshot):
    """Route a synthetic response through both public interfaces."""
    from fastapi.testclient import TestClient
    from openbb import obb
    from openbb_core.api.rest_api import app

    request = AsyncMock(return_value=snapshot)
    monkeypatch.setattr(job_postings, "amake_request", request)
    result = obb.economy.job_postings(provider="tensorust", **PARAMS)
    assert result.results[0].id == "linkedin:123"
    response = TestClient(app).get(
        "/api/v1/economy/job_postings", params={**PARAMS, "provider": "tensorust"}
    )
    assert response.status_code == 200
    assert (
        response.json()["extra"]["results_metadata"]["sample_status"]["item_count"] == 1
    )
    assert request.await_count == 2
