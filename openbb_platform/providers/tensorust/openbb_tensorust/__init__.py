"""Tensorust public alternative data provider."""

from openbb_core.provider.abstract.provider import Provider

from openbb_tensorust.models.job_postings import TensorustJobPostingsFetcher

tensorust_provider = Provider(
    name="tensorust",
    repr_name="Tensorust",
    website="https://tools.tensorust.com/research-api/openapi.json",
    description="Cached samples of public job listings by keyword and location.",
    fetcher_dict={"JobPostings": TensorustJobPostingsFetcher},
)
