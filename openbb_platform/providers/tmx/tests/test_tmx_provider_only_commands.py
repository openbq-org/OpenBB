"""Discovery of TMX-only commands in standalone and full-platform installs."""

from importlib.machinery import ModuleSpec
from importlib.util import find_spec
from multiprocessing import get_context
from unittest.mock import patch

import pytest


def _check_registration(companions_installed):
    # Each interpreter builds its own registry from the provider entry points.
    def detect(name, *args, **kwargs):
        if name in {"openbb_fixedincome", "openbb_index"}:
            return ModuleSpec(name, loader=None) if companions_installed else None
        return find_spec(name, *args, **kwargs)

    with patch("importlib.util.find_spec", side_effect=detect):
        from openbb_core.app.route_iter import iter_api_routes

        from openbb_tmx import tmx_provider
        from openbb_tmx.models.bond_trades import TmxBondTradesFetcher
        from openbb_tmx.models.index_info import TmxIndexInfoFetcher
        from openbb_tmx.tmx_router import router

        routes = list(iter_api_routes(router.api_router))
        for path, model, fetcher in (
            ("/fixedincome/trades", "TmxBondTrades", TmxBondTradesFetcher),
            ("/index/info", "TmxIndexInfo", TmxIndexInfoFetcher),
        ):
            assert [
                key for key, val in tmx_provider.fetcher_dict.items() if val is fetcher
            ] == [model]
            matching = [r for r in routes if r.path == path and "GET" in r.methods]
            assert len(matching) == 1
            assert matching[0].openapi_extra["model"] == model

        for path in ("/fixedincome/prices", "/index/available"):
            assert sum(r.path == path for r in routes) == int(not companions_installed)


@pytest.mark.parametrize(
    "companions_installed", [False, True], ids=["standalone", "full"]
)
def test_provider_only_commands(companions_installed):
    process = get_context("spawn").Process(
        target=_check_registration, args=(companions_installed,)
    )
    process.start()
    process.join(90)
    if process.is_alive():
        process.kill()
        process.join()
        pytest.fail("TMX registration timed out")
    assert process.exitcode == 0
