# OpenBB SerpApi Provider

Use SerpApi as a data provider for OpenBB's world news and equity search commands.

From the OpenBB repository root, install the provider into your OpenBB environment:

```bash
pip install ./openbb_platform/providers/serpapi
openbb-build
```

The commands require the `openbb-news` and `openbb-equity` router extensions,
respectively. Set `SERPAPI_API_KEY` in the environment before starting Python, or
set `serpapi_api_key` in your OpenBB user credentials. Get a key at
[serpapi.com](https://serpapi.com/users/sign_up).

```python
from openbb import obb

news = obb.news.world(provider="serpapi", limit=5)
quotes = obb.equity.search(query="AAPL:NASDAQ", is_symbol=True, provider="serpapi")
```

- **World news** returns the current English-language Google News World feed.
  Date bounds and their defaults use UTC, and `limit` applies after filtering
  and removing duplicates. Older headlines are not backfilled.
- **Equity search** returns ticker and exchange matches found in the Google
  Finance response, with price and currency when available. It is not a
  complete listing directory; exchange-qualified tickers are the most precise.

Queries with no matching rows raise `EmptyDataError`. SerpApi credential
rejections raise `UnauthorizedError`.
