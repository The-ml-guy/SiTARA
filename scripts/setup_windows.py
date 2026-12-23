"""Install into the checkout's virtual environment and start the desktop preview."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv"


def run(*args):
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--install-only", action="store_true", help="Check setup without starting SiTARA")
    parser.add_argument("--repair", action="store_true", help="Recheck dependencies and imports")
    args = parser.parse_args()
    if os.name != "nt" or Path(sys.prefix).resolve() != ENV.resolve():
        raise SystemExit("Run Start SiTARA.cmd from the extracted folder on Windows.")
    stamp = ENV / ".sitara-setup"
    signature = hashlib.sha256((ROOT / "pyproject.toml").read_bytes()).hexdigest()
    if args.repair or not stamp.exists() or stamp.read_text() != signature:
        print("Installing SiTARA into .venv. The first run requires internet access.", flush=True)
        run("-m", "pip", "install", "--disable-pip-version-check", "-e", ".")
        run("-m", "pip", "check")
        run("-c", "import sys; sys.path.insert(0, 'scripts'); "
            "import main, launch_sitara, sitara_orb, faster_whisper, sounddevice, tkinter")
        stamp.write_text(signature)
    if not args.install_only:
        print("Starting SiTARA. The first speech model download may take several minutes.", flush=True)
        run("scripts/launch_sitara.py")
    else:
        print("SiTARA installation ready.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Setup step failed with exit code {exc.returncode}. See the output above.")
