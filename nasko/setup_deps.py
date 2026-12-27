"""Install the libraries, once per version: python -m nasko.setup_deps

The main ones must work. The extra ones (PDF, video, charts...) are tried one by one, so a library that has no build for your
Python version yet only switches off its own tools instead of stopping Nasko. Uses only the standard library.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAMP = ROOT / "data" / "libraries.txt"


def pip(*args: str) -> bool:
    return subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", *args]).returncode == 0


def main() -> int:
    files = [ROOT / "requirements.txt", ROOT / "requirements-extra.txt"]
    want = hashlib.sha256(sys.version.encode() + b"".join(f.read_bytes() for f in files)).hexdigest()
    if STAMP.exists() and STAMP.read_text().startswith(want):
        return 0
    print("  Installing libraries. The first time takes a few minutes...")
    if not pip("-r", str(files[0])):
        print("  [!] Some libraries didn't install. Check your internet connection and try again.")
        return 1
    failed = [lib for lib in files[1].read_text().split() if not pip("--only-binary=:all:", lib)]
    if failed:
        print(f"  [!] Optional libraries without a version for your Python: {', '.join(failed)}. Everything else works.")
    STAMP.parent.mkdir(exist_ok=True)
    STAMP.write_text(want + "\nmissing: " + ", ".join(failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
