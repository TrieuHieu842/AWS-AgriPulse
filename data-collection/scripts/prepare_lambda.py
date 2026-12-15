import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SOURCE = ROOT / "src"
BUILD = ROOT / "build" / "lambda"

if BUILD.exists():
    shutil.rmtree(BUILD)

BUILD.mkdir(parents=True)

shutil.copytree(
    SOURCE,
    BUILD / "src",
    ignore=shutil.ignore_patterns(
        "__pycache__",
        "*.pyc",
        "requirements.txt"
    )
)

shutil.copy2(
    SOURCE / "requirements.txt",
    BUILD / "requirements.txt"
)

print("Lambda source prepared successfully.")
print(f"Build directory: {BUILD}")
