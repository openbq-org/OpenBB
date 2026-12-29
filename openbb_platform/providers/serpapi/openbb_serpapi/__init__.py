"""SerpApi provider."""

from openbb_core.provider.abstract.provider import Provider

from openbb_serpapi.models.equity_search import SerpApiEquitySearchFetcher
from openbb_serpapi.models.world_news import SerpApiWorldNewsFetcher

serpapi_provider = Provider(
    name="serpapi",
    repr_name="SerpApi",
    description="World news and equity lookup from Google News and Google Finance.",
    website="https://serpapi.com/",
    credentials=["api_key"],
    fetcher_dict={
        "EquitySearch": SerpApiEquitySearchFetcher,
        "WorldNews": SerpApiWorldNewsFetcher,
    },
)
