"""Read the local phase ledger and fail closed before an unready release."""

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def release_readiness(ledger):
    pattern = re.compile(r"^\|\s*(\d{2})\s*\|\s*([A-Z_]+)\s*\|", re.MULTILINE)
    states = dict(pattern.findall(ledger))
    required = [f"{phase:02d}" for phase in range(3, 31)]
    return {"status": "blocked" if states.get("30") != "DONE" else "approval_required",
            "unfinished": [phase for phase in required if states.get(phase) != "DONE"],
            "deploy_attempted": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", default=ROOT / "docs/PROGRESS.md", type=Path)
    args = parser.parse_args()
    result = release_readiness(args.ledger.read_text(encoding="utf-8"))
    print(json.dumps(result))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
