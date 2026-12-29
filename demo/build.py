"""
Build the demo, a page that needs no server, into web/dist-demo:

    python demo/build.py
    python -m http.server 8010 --bind 127.0.0.1 --directory web/dist-demo
"""
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "web" / "dist-demo"
APP = ["api.py", "analysis.py", "market.py", "portfolio_manager.py", "scenarios.py", "providers/__init__.py", "providers/base.py", "providers/taxonomy.py"]

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "demo"))


def pack(target: Path):
    """Everything Python needs in the browser. Listed by name, so nothing of yours can slip in."""
    import yaml

    import invent

    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in APP:
            bundle.write(ROOT / name, name)
        bundle.write(ROOT / "demo" / "factory.py", "providers/factory.py")
        for name in ("bridge.py", "invent.py"):
            bundle.write(ROOT / "demo" / name, name)
        bundle.writestr("portfolio.yaml", yaml.safe_dump(invent.PORTFOLIO, sort_keys=False))
        invent.write(Path(folder))
        for path in sorted(Path(folder).rglob("*.*")):
            bundle.write(path, Path("data") / path.relative_to(folder))


if __name__ == "__main__":
    subprocess.run([shutil.which("npm") or "npm", "run", "build:demo"], cwd=ROOT / "web", check=True)
    pack(OUTPUT / "demo.zip")
    print(f"Demo built in {OUTPUT}")
