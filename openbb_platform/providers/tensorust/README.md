# Tensorust job postings

Install this provider alongside the economy extension. No API key is needed.

```python
from openbb import obb

sample = obb.economy.job_postings(
    keywords="software engineer", location="United States", provider="tensorust"
)
print(sample.to_dataframe())
print(sample.extra)
```

This sends the two public search fields to the [Tensorust public feed](https://tools.tensorust.com/research-api/openapi.json). It returns up to ten public LinkedIn listings. Use it to track examples of job titles, employers and disclosed compensation. This is a limited search sample and cannot estimate total vacancies or representative pay.

For a scheduled notebook, allow at least 15 minutes between requests. Store the query, posting ID and observation time together. A repeated observation can be a cached response, including during upstream outages. A missing listing does not establish that a vacancy closed. Salary is raw text and can be missing.

The sample status contains coverage warnings, a review URL, and an optional link to a separately paid web report at the cap. These URLs include search terms. No link is followed by the provider. A throttled or unavailable feed raises an error.
