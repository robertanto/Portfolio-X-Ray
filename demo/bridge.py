"""
Runs the app's API inside a web page, through Pyodide: demo/build.py packs this file with
the app's own code. There is no server, so the parts of FastAPI that the API uses are
replaced here by just enough to find the right function.
"""
import concurrent.futures
import functools
import json
import re
import sys
import types
from datetime import date
from urllib.parse import unquote

import pydantic


class HTTPException(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


class FastAPI:
    def __init__(self, **_):
        self.routes = []

    def add_middleware(self, *_, **__):
        pass

    def _route(self, method, path, **_):
        pattern = re.compile(re.sub(r"\{(\w+)\}", r"(?P<\1>.+)", path))
        return lambda function: self.routes.append((method, pattern, function)) or function

    get = functools.partialmethod(_route, "GET")
    post = functools.partialmethod(_route, "POST")


def _module(name, **contents):
    module = types.ModuleType(name)
    module.__dict__.update(contents)
    sys.modules[name] = module


class OneAtATime:
    """Web pages can't start Python threads."""
    def __init__(self, *_):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    map = staticmethod(map)


_module("fastapi", FastAPI=FastAPI, HTTPException=HTTPException)
_module("fastapi.staticfiles", StaticFiles=None)
_module("starlette")
_module("starlette.middleware")
_module("starlette.middleware.trustedhost", TrustedHostMiddleware=None)
concurrent.futures.ThreadPoolExecutor = OneAtATime

import invent  # noqa: E402
import market  # noqa: E402

for _index in ("WORLD", "SP500", "GLOBAL_BONDS", "GOLD"):
    setattr(market, _index, getattr(invent, _index))

import api  # noqa: E402
from portfolio_manager import _fund_label  # noqa: E402

api.BENCHMARKS = {"Sample World": invent.WORLD, "Sample All Countries": invent.ALL_COUNTRIES}
# The invented prices end here, whenever the demo is opened
_year, _month = map(int, invent.LAST_MONTH.split("-"))
api.Market = functools.partial(market.Market, today=date(_year + _month // 12, _month % 12 + 1, 1))


def handle(path: str, body: str = "") -> str:
    """Answer like the server would: {"status": ..., "data": ...} as JSON."""
    for method, pattern, function in api.app.routes:
        match = pattern.fullmatch(f"/api/{path}")
        if match and method == ("POST" if body else "GET"):
            break
    else:
        return json.dumps({"status": 404, "data": {"detail": "Not found"}})
    try:
        arguments = {name: unquote(value) for name, value in match.groupdict().items()}
        if body:
            arguments["request"] = function.__annotations__["request"](**json.loads(body))
        data, status = function(**arguments), 200
    except HTTPException as e:
        data, status = {"detail": e.detail}, e.status
    except pydantic.ValidationError as e:
        data, status = {"detail": str(e)}, 422
    if path == "start":
        data["file"] = "example"
        data["funds"] = [{"url": invent.HOST + slug, "name": _fund_label(slug), "note": fund[1]} for slug, fund in invent.FUNDS.items()]
    return json.dumps({"status": status, "data": data}, default=str)
