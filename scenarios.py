"""Named portfolio variants, saved as YAML in data/scenarios (git-ignored, like all of data/)."""
import re
from pathlib import Path
from typing import Dict, List

import yaml

SCENARIO_DIR = Path("data") / "scenarios"


def _path(name: str) -> Path:
    safe = re.sub(r"[^\w\- ]+", "", name).strip()
    if not safe:
        raise ValueError("Give the scenario a name with letters or numbers.")
    return SCENARIO_DIR / f"{safe}.yaml"


def list_scenarios() -> List[str]:
    return sorted(p.stem for p in SCENARIO_DIR.glob("*.yaml"))


def save_scenario(name: str, config: List[Dict]) -> str:
    """Save under a file-safe version of the name, which is returned. Never overwrites."""
    path = _path(name)
    if path.exists():
        raise ValueError(f'A scenario called "{path.stem}" already exists. Choose another name.')
    SCENARIO_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path.stem


def load_scenario(name: str) -> List[Dict]:
    return yaml.safe_load(_path(name).read_text(encoding="utf-8"))


def portfolio_file() -> Path:
    """
    The starting portfolio: your own portfolio.local.yaml (git-ignored, so it is never
    committed) if it exists, otherwise the public example.
    """
    local = Path("portfolio.local.yaml")
    return local if local.exists() else Path("portfolio.yaml")
