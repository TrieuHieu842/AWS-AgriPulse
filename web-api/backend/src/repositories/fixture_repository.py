
import json
from pathlib import Path


class FixtureRepository:
    def __init__(self):
        self.fixture_dir = Path(__file__).resolve().parents[3] / "fixtures"

    def get_regions(self):
        path = self.fixture_dir / "regions.json"

        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)["regions"]

    def get_region(self, region_id):
        regions = self.get_regions()

        return next(
            (
                region for region in regions
                if region["id"] == region_id
                and region["enabled"]
            ),
            None
        )

    def get_data(self, region_id, data_type):
        path = (
            self.fixture_dir
            / "regions"
            / region_id
            / f"{data_type}.json"
        )

        if not path.exists():
            path = (
                self.fixture_dir
                / "regions"
                / region_id
                / "briefing.json"
            )
            if not path.exists():
                return None

        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
