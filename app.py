from __future__ import annotations

import json
import sys
from pathlib import Path

from src.hkjc_agent.analyzer import analyze_race
from src.hkjc_agent.models import Race
from src.hkjc_agent.report import generate_report


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sample_path = Path("data/sample/race_sample.json")
    race = Race.from_dict(json.loads(sample_path.read_text(encoding="utf-8")))
    analysis = analyze_race(race)
    print(generate_report(analysis))


if __name__ == "__main__":
    main()
