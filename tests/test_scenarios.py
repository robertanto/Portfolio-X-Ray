import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).parent.parent))

import scenarios

CONFIG = [{"name": "Liquidità", "asset_class": "Liquidità", "weight": 0.4}, {"url": "http://x.com/a", "weight": 0.6}]


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(scenarios, "SCENARIO_DIR", tmp_path / "scenarios")
    return tmp_path


def test_save_list_and_load():
    assert scenarios.list_scenarios() == []
    scenarios.save_scenario("Less US", CONFIG)
    assert scenarios.list_scenarios() == ["Less US"]
    assert scenarios.load_scenario("Less US") == CONFIG


def test_existing_scenario_is_never_overwritten():
    scenarios.save_scenario("Mine", CONFIG)
    with pytest.raises(ValueError, match="already exists"):
        scenarios.save_scenario("Mine", [])
    assert scenarios.load_scenario("Mine") == CONFIG


def test_names_cannot_escape_the_folder(folder):
    assert scenarios.save_scenario("../../evil", CONFIG) == "evil"
    assert (folder / "scenarios" / "evil.yaml").exists()
    with pytest.raises(ValueError):
        scenarios.save_scenario("../", CONFIG)
