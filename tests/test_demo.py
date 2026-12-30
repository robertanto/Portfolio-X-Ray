"""The demo's Python side, run the way the web page runs it: from the bundle, in a process of its own."""
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "demo"))
import build  # noqa: E402

CALLS = """
import json, sys, yaml
sys.path.insert(0, ".")
import bridge
def get(path, body=None):
    return json.loads(bridge.handle(path, json.dumps(body) if body is not None else ""))
start = get("start")["data"]
mine, world = start["positions"], start["benchmarks"]["Sample World"]
every = [{"url": f["url"], "weight": 1 / len(start["funds"])} for f in start["funds"]]
print(json.dumps({
    "start": start,
    "analyze": get("analyze", {"positions": mine, "reference": world}),
    "every": get("analyze", {"positions": every}),
    "market": get("market", {"positions": mine + every + world}),
    "holdings": get("holdings", {"positions": mine, "search": "bank"}),
    "save": get("scenarios", {"name": "Mine", "positions": mine}),
    "again": get("scenarios", {"name": "Mine", "positions": mine}),
    "load": get("scenarios/Mine"),
    "save_spaced": get("scenarios", {"name": "Più Europa", "positions": mine}),
    "load_spaced": get("scenarios/Pi%C3%B9%20Europa"),
    "real_fund": get("analyze", {"positions": [{"url": "https://www.ishares.com/x", "weight": 1}]}),
    "bad_weight": get("analyze", {"positions": [{"name": "x", "weight": -1}]}),
    "nowhere": get("nowhere"),
}))
"""


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo")
    build.pack(folder / "demo.zip")
    with zipfile.ZipFile(folder / "demo.zip") as archive:
        archive.extractall(folder / "app")
    return folder / "app"


@pytest.fixture(scope="module")
def answers(bundle):
    run = subprocess.run([sys.executable, "-c", CALLS], cwd=bundle, capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_every_figure_is_there(answers):
    for name in ("analyze", "every"):
        data = answers[name]["data"]
        assert answers[name]["status"] == 200 and data["issues"] == []
        assert data["total"] == pytest.approx(1, abs=1e-4)
    market = answers["market"]["data"]
    assert market["issues"] == [] and market["months"][-1] == "2026-11"
    for key, asset in market["assets"].items():
        assert None not in asset["returns"], key
        if key.startswith("http"):
            assert asset["ter"], key
            assert (asset["pe"] and asset["pb"]) if asset["kind"] == "equity" else (asset["yield"] and asset["duration"]), key


def test_funds_that_should_overlap_do(answers):
    overlap = answers["analyze"]["data"]["overlap"]
    share = dict(zip(overlap["funds"], overlap["matrix"][overlap["funds"].index("Sample USA Large Caps")]))
    assert share["Demo USA Large Caps"] > 0.95
    assert 0.3 < share["Mock USA Large Caps Swap"] < 0.8


def test_scenarios_and_errors(answers):
    assert answers["save"]["data"]["scenarios"] == ["Mine"] and answers["again"]["status"] == 409
    assert answers["load"]["data"] == answers["start"]["positions"]
    # Names arrive the way web addresses spell them
    assert answers["save_spaced"]["data"]["name"] == "Più Europa"
    assert answers["load_spaced"]["data"] == answers["start"]["positions"]
    assert answers["holdings"]["data"]["count"] > 0
    assert (answers["real_fund"]["status"], answers["bad_weight"]["status"], answers["nowhere"]["status"]) == (422, 422, 404)


def test_no_provider_data_or_personal_files(bundle):
    names = {p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file()}
    assert not [n for n in names if "local" in n or "ishares" in n or "amundi" in n or "xtrackers" in n]
    data = "".join(p.read_text(encoding="utf-8") for p in (bundle / "data").rglob("*.*"))
    assert not re.search(r"ishares|blackrock|amundi|xtrackers|dws|vanguard|msci|s&p|isin", data, re.I)


def test_same_data_every_time(bundle, tmp_path):
    import invent
    invent.write(tmp_path)
    for path in (p for p in tmp_path.rglob("*.*") if p.is_file()):
        assert path.read_bytes() == (bundle / "data" / path.relative_to(tmp_path)).read_bytes()
