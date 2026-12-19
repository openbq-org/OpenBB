"""Public job listings from Tensorust's cached LinkedIn sample."""

from datetime import datetime
from typing import Any, Literal

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.annotated_result import AnnotatedResult
from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.utils.helpers import amake_request
from pydantic import BaseModel, Field, field_validator


class TensorustJobPostingsQueryParams(QueryParams):
    """Public search fields sent to Tensorust."""

    keywords: str = Field(
        description="Job title or public search terms.", min_length=1, max_length=100
    )
    location: str = Field(
        description="City, region or country.", min_length=1, max_length=100
    )

    @field_validator("keywords", "location", mode="before")
    @classmethod
    def trim(cls, value: Any) -> Any:
        """Reject whitespace-only fields before making a request."""
        return value.strip() if isinstance(value, str) else value


class TensorustJobPostingsData(Data):
    """One posting observed in a bounded public search."""

    id: str = Field(description="Stable source posting ID.")
    sample_id: str = Field(description="Observation ID within this search.")
    observed_at: datetime = Field(description="When the provider sampled the listing.")
    published_at: datetime | None = Field(
        default=None, description="Posting date, when available."
    )
    title: str = Field(description="Advertised job title.")
    employer: str | None = Field(default=None, description="Advertised employer.")
    location: str | None = Field(default=None, description="Advertised location.")
    salary: str | None = Field(
        default=None, description="Unmodified compensation text, if disclosed."
    )
    url: str = Field(description="Original job posting URL.")


class _Status(BaseModel):
    """Coverage information preserved separately from the posting rows."""

    product: Literal["linkedin-jobs"]
    id: str
    observed_at: datetime
    item_count: int = Field(ge=0, le=10)
    cap_reached: bool
    warnings: list[str]
    review_url: str
    upgrade_url: str | None = None


async def _read_sample(response, _session) -> dict:
    """Surface unavailable snapshots without silently producing empty results."""
    if response.status in (429, 502, 503):
        raise OpenBBError(
            "Job sample unavailable. Wait at least 15 minutes before retrying."
        )
    if response.status != 200:
        raise OpenBBError(f"Job search failed (HTTP {response.status}).")
    return await response.json()


class TensorustJobPostingsFetcher(
    Fetcher[TensorustJobPostingsQueryParams, list[TensorustJobPostingsData]]
):
    """Fetch a public job snapshot without credentials or pagination."""

    require_credentials = False

    @staticmethod
    def transform_query(params: dict[str, Any]) -> TensorustJobPostingsQueryParams:
        """Validate the public search."""
        return TensorustJobPostingsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: TensorustJobPostingsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> dict:
        """Request the public snapshot once."""
        sample = await amake_request(
            "https://tools.tensorust.com/research-feeds/linkedin-jobs",
            params={
                "format": "json",
                "channel": "openbb",
                "keywords": query.keywords,
                "location": query.location,
            },
            response_callback=_read_sample,
            allow_redirects=False,
            timeout=30,
        )
        if not isinstance(sample, dict):
            raise OpenBBError("Expected a job snapshot.")
        return sample

    @staticmethod
    def transform_data(
        query: TensorustJobPostingsQueryParams, data: dict, **kwargs: Any
    ) -> AnnotatedResult[list[TensorustJobPostingsData]]:
        """Preserve the observation time and cap even on a valid empty result."""
        status = _Status.model_validate(data.get("sample_status"))
        items = data.get("items")
        if not isinstance(items, list) or len(items) != status.item_count:
            raise OpenBBError("Job sample count does not match its coverage metadata.")
        rows = [TensorustJobPostingsData.model_validate(item) for item in items]
        if any(
            row.sample_id != status.id or row.observed_at != status.observed_at
            for row in rows
        ):
            raise OpenBBError("Job postings came from different snapshots.")
        return AnnotatedResult(
            result=rows, metadata={"sample_status": status.model_dump(mode="json")}
        )
