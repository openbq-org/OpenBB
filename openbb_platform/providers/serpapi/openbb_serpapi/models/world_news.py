"""SerpApi World News model."""

import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.world_news import (
    WorldNewsData,
    WorldNewsQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_serpapi._client import search

WORLD_TOPIC = "CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx1YlY4U0FtVnVHZ0pWVXlnQVAB"


class SerpApiWorldNewsData(WorldNewsData):
    """Google News article."""

    source: str | None = Field(default=None, description="Publisher of the article.")


class SerpApiWorldNewsFetcher(
    Fetcher[WorldNewsQueryParams, list[SerpApiWorldNewsData]]
):
    """Fetch the Google News World topic through SerpApi."""

    @staticmethod
    def transform_query(params: dict[str, Any]) -> WorldNewsQueryParams:
        """Apply the standard news date defaults and validate the query."""
        today = datetime.now(UTC).date()
        return WorldNewsQueryParams.model_validate(
            {
                **params,
                "start_date": params.get("start_date") or today - timedelta(weeks=2),
                "end_date": params.get("end_date") or today,
            }
        )

    @staticmethod
    async def aextract_data(
        query: WorldNewsQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> dict[str, Any]:
        """Fetch the current English-language World section."""
        if query.limit == 0:
            return {}
        return await search(
            "google_news",
            {"topic_token": WORLD_TOPIC, "gl": "us", "hl": "en"},
            credentials,
            **kwargs,
        )

    @staticmethod
    def transform_data(
        query: WorldNewsQueryParams, data: dict[str, Any], **kwargs: Any
    ) -> list[SerpApiWorldNewsData]:
        """Flatten story groups and filter articles by UTC publication date."""
        results: list[SerpApiWorldNewsData] = []
        seen: set[str] = set()
        for item in data.get("news_results") or []:
            for story in _stories(item):
                title, url = story.get("title"), story.get("link")
                if not title or not url or url in seen:
                    continue
                published = _publication_date(story)
                if published is None:
                    continue
                day = published.date()
                if (query.start_date and day < query.start_date) or (
                    query.end_date and day > query.end_date
                ):
                    continue
                source = story.get("source")
                results.append(
                    SerpApiWorldNewsData(
                        date=published,
                        title=title,
                        url=url,
                        source=source.get("name")
                        if isinstance(source, dict)
                        else source,
                        excerpt=story.get("snippet") or story.get("excerpt"),
                    )
                )
                seen.add(url)
                if len(results) == query.limit:
                    return results
        if not results:
            raise EmptyDataError()
        return results


def _stories(item: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield item
    if highlight := item.get("highlight"):
        yield from _stories(highlight)
    for story in item.get("stories") or []:
        yield from _stories(story)


def _publication_date(story: dict[str, Any]) -> datetime | None:
    if value := story.get("iso_date"):
        try:
            date = datetime.fromisoformat(value)
        except ValueError:
            pass
        else:
            return date.replace(tzinfo=date.tzinfo or UTC).astimezone(UTC)
    if value := story.get("date"):
        value = re.sub(r"([+-]\d{4}) \S+$", r"\1", value)
        try:
            return datetime.strptime(value, "%m/%d/%Y, %I:%M %p, %z").astimezone(UTC)
        except ValueError:
            pass
    return None
