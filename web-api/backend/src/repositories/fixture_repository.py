
import json
from pathlib import Path


FIXTURE_REGION_FALLBACKS = {
    "dl-bmt": "dak-lak",
    "dl-bh": "dak-lak",
    "dn-gn": "dak-lak",
    "ld-dl": "dak-lak",
    "gl-pl": "gia-lai",
}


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
            fixture_region_id = FIXTURE_REGION_FALLBACKS.get(region_id)
            if fixture_region_id:
                path = (
                    self.fixture_dir
                    / "regions"
                    / fixture_region_id
                    / "briefing.json"
                )
            path = (
                path if path.exists() else
                self.fixture_dir / "regions" / region_id / "briefing.json"
            )
            if not path.exists():
                return None

        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
        region = self.get_region(region_id)
        if region:
            data["regionId"] = region_id
            data["weatherRegionId"] = region["weatherRegionId"]
            data["marketRegionId"] = region["marketRegionId"]
            data["regionName"] = region["name"]
        return data
