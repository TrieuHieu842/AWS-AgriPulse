
import os

from src.repositories.fixture_repository import FixtureRepository
from src.repositories.dynamodb_repository import DynamoDBRepository
from src.services.forecast import select_upcoming_forecast
from src.services.freshness import apply_freshness
from src.utils.response import response

ROUTES = {
    "/briefing": "briefing",
    "/price": "price",
    "/weather": "weather"
}


def _get_repository():
    if os.getenv("REPOSITORY_MODE", "fixture").lower() == "dynamo":
        return DynamoDBRepository()
    return FixtureRepository()


def _public_briefing(region_id, data):
    if not isinstance(data, dict):
        return None

    public = {
        "schemaVersion": data.get("schemaVersion", 1),
        "isFixture": data.get("isFixture", False),
        "regionId": data.get("regionId", region_id),
        "weatherRegionId": data.get("weatherRegionId"),
        "marketRegionId": data.get("marketRegionId"),
        "regionName": data.get("regionName"),
        "version": data.get("version"),
        "generatedAt": data.get("generatedAt"),
        "expiresAt": data.get("expiresAt"),
        "status": data.get("status"),
        "modelFreshness": data.get("modelFreshness"),
        "freshnessDetail": data.get("freshnessDetail"),
        "price": data.get("price"),
        "weather": data.get("weather"),
        "weatherWindows": data.get("weatherWindows", []),
        "advice": data.get("advice", []),
        "verification": data.get("verification"),
        "waterBalance": data.get("waterBalance"),
    }
    return apply_freshness(public)


def _with_upcoming_forecast(data):
    result = dict(data)
    weather = dict(result.get("weather") or {})
    weather["forecastHourly"] = select_upcoming_forecast(
        weather.get("forecastHourly")
    )
    result["weather"] = weather
    return result


def lambda_handler(event, context):
    method = event.get("requestContext", {}).get(
        "http", {}
    ).get("method", "")

    path = event.get("rawPath", "")
    path_parts = path.strip("/").split("/")

    if method != "GET":
        return response(405, {"message": "Method not allowed"})

    if len(path_parts) != 3 or path_parts[0] != "regions":
        return response(404, {"message": "Route not found"})

    region_id = path_parts[1]
    resource = "/" + path_parts[2]

    if resource not in ROUTES:
        return response(404, {"message": "Route not found"})

    repository = _get_repository()
    region = repository.get_region(region_id)

    if region is None:
        return response(404, {"message": "Region not found"})

    data_type = ROUTES[resource]

    data = repository.get_data(region_id, data_type)

    if data is None:
        return response(
            503,
            {"message": "No usable data available"}
        )

    if data_type == "briefing":
        public_data = _public_briefing(region_id, data)
        if public_data is None:
            return response(503, {"message": "No usable data available"})
        return response(200, _with_upcoming_forecast(public_data))

    briefing = _public_briefing(region_id, data)
    if briefing is None:
        return response(503, {"message": "No usable data available"})

    if data_type == "price":
        return response(200, {
            "regionId": region_id,
            "generatedAt": briefing["generatedAt"],
            "expiresAt": briefing["expiresAt"],
            "status": briefing["status"],
            "price": briefing["price"]
        })

    return response(200, {
        "regionId": region_id,
        "generatedAt": briefing["generatedAt"],
        "expiresAt": briefing["expiresAt"],
        "status": briefing["status"],
        "modelFreshness": briefing["modelFreshness"],
        "freshnessDetail": briefing["freshnessDetail"],
        "weather": _with_upcoming_forecast(briefing)["weather"],
        "weatherWindows": briefing["weatherWindows"],
        "verification": briefing["verification"],
        "waterBalance": briefing["waterBalance"]
    })
