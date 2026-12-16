import os


REGION_DEFINITIONS = {
    "dl-bmt": {"weatherRegionId": "dl-bmt", "marketRegionId": "dak-lak"},
    "dl-bh": {"weatherRegionId": "dl-bh", "marketRegionId": "dak-lak"},
    "dn-gn": {"weatherRegionId": "dn-gn", "marketRegionId": "dak-nong"},
    "ld-dl": {"weatherRegionId": "ld-dl", "marketRegionId": "lam-dong"},
    "gl-pl": {"weatherRegionId": "gl-pl", "marketRegionId": "gia-lai"},
    "dak-lak": {"weatherRegionId": "dl-bmt", "marketRegionId": "dak-lak"},
    "dak-nong": {"weatherRegionId": "dn-gn", "marketRegionId": "dak-nong"},
    "lam-dong": {"weatherRegionId": "ld-dl", "marketRegionId": "lam-dong"},
    "gia-lai": {"weatherRegionId": "gl-pl", "marketRegionId": "gia-lai"},
}


def _normalize_price(price):
    price = price or {}
    return {
        "currentPrice": price.get("latestPrice"),
        "previousPrice": price.get("previousPrice"),
        "change": price.get("deltaVndPerKg"),
        "changePercent": price.get("deltaPct"),
        "sma7": price.get("sma7"),
        "sma30": price.get("sma30"),
        "currency": price.get("currency"),
        "unit": price.get("unit"),
        "latestDate": price.get("latestDate"),
        "previousDate": price.get("previousDate"),
        "fetchedAt": price.get("fetchedAt"),
        "status": price.get("status"),
    }


def _normalize_weather(weather, insight_status):
    weather = weather or {}
    current = weather.get("current") or {}
    return {
        "temperatureC": current.get("temperatureC"),
        "precipitationMm": current.get("precipitationMm"),
        "humidityPercent": current.get("humidityPct"),
        "windSpeedKmh": current.get("windSpeedKmh"),
        "weatherCode": current.get("weatherCode"),
        "validTime": weather.get("currentValidTime"),
        "source": weather.get("currentSource"),
        "status": current.get("status") or insight_status,
        "forecastModel": weather.get("forecastModel"),
        "forecastValidFrom": weather.get("forecastValidFrom"),
        "forecastValidTo": weather.get("forecastValidTo"),
        "forecastHourly": weather.get("forecastHourly") or [],
    }


def _normalize_verification(verification):
    verification = verification or {}
    raw_leads = verification.get("leads") or {}
    leads = []

    for key, lead in sorted(
        raw_leads.items(),
        key=lambda item: int(item[0]) if str(item[0]).isdigit() else 0,
    ):
        lead = lead or {}
        date_range = lead.get("dateRange") or {}
        leads.append({
            "leadHours": lead.get("leadHours", int(key) if str(key).isdigit() else None),
            "model": lead.get("model"),
            "referenceModel": lead.get("referenceModel"),
            "n": lead.get("n"),
            "accuracy": lead.get("accuracyPct"),
            "recall": lead.get("recallPct"),
            "maeTemperature": lead.get("maeTempC"),
            "maeRain": lead.get("maeRainMm"),
            "startDate": date_range.get("startDate"),
            "endDate": date_range.get("endDate"),
            "referenceSource": lead.get("referenceSource"),
            "status": lead.get("status"),
            "missingReason": lead.get("missingReason"),
            "minRequired": lead.get("minRequired", verification.get("minSamples")),
        })

    return {
        "leads": leads,
        "minSamples": verification.get("minSamples"),
        "rainThresholdMm": verification.get("rainThresholdMm"),
    }


def _normalize_water_balance(water_balance):
    water_balance = water_balance or {}
    raw_windows = water_balance.get("windows") or {}
    windows = {}

    for period in ("7", "14"):
        raw_window = raw_windows.get(period)
        if not raw_window:
            continue
        windows[period] = {
            "startDate": raw_window.get("startDate"),
            "endDate": raw_window.get("endDate"),
            "n": raw_window.get("n"),
            "ET0": raw_window.get("totalEt0Mm"),
            "rain": raw_window.get("totalRainMm"),
            "difference": raw_window.get("differenceMm"),
            "lagDays": raw_window.get("lagDays"),
            "source": raw_window.get("source"),
            "status": raw_window.get("status"),
            "missingReason": raw_window.get("missingReason"),
            "note": raw_window.get("note"),
        }

    return {
        "latestReferenceDate": water_balance.get("latestReferenceDate"),
        "referenceType": water_balance.get("referenceType"),
        "windows": windows,
    }


def _normalize_advice(advice):
    normalized = []
    for item in advice or []:
        if not isinstance(item, dict):
            continue
        normalized.append({
            "ruleId": item.get("ruleId"),
            "version": item.get("version"),
            "message": item.get("message"),
            "sensitive": item.get("sensitiveToRain", False),
            "reviewStatus": item.get("reviewStatus"),
            "sourceReference": item.get("sourceReference"),
            "seasonContext": item.get("seasonContext"),
        })
    return normalized


def _normalize_weather_windows(weather_windows):
    weather_windows = weather_windows or {}
    windows = weather_windows.get("windows") or []
    normalized = []

    for window in windows:
        if not isinstance(window, dict):
            continue
        normalized.append({
            "startTime": window.get("startTime"),
            "startTimeVn": window.get("startTimeVn"),
            "endTime": window.get("endTime"),
            "endTimeVn": window.get("endTimeVn"),
            "durationHours": window.get("durationHours"),
            "totalPrecipitationMm": window.get("totalPrecipitationMm"),
            "maxRainProbabilityPct": window.get("maxRainProbabilityPct"),
            "note": window.get("note"),
        })

    return {
        "criteria": weather_windows.get("criteria") or {},
        "status": weather_windows.get("status"),
        "updatedAt": weather_windows.get("updatedAt"),
        "missingReason": weather_windows.get("missingReason"),
        "windows": normalized,
    }


def normalize_insight(item, public_region_id):
    insight_status = item.get("status")
    weather = _normalize_weather(item.get("weather"), insight_status)

    return {
        "schemaVersion": item.get("schemaVersion", 1),
        "isFixture": item.get("isFixture", False),
        "regionId": public_region_id,
        "weatherRegionId": item.get("weatherRegionId"),
        "marketRegionId": item.get("marketRegionId"),
        "regionName": item.get("regionName"),
        "version": item.get("version"),
        "generatedAt": item.get("generatedAt"),
        "expiresAt": item.get("expiresAt"),
        "status": insight_status,
        "modelFreshness": item.get("modelFreshness"),
        "freshnessDetail": item.get("freshnessDetail"),
        "price": _normalize_price(item.get("price")),
        "weather": weather,
        "weatherWindows": _normalize_weather_windows(item.get("weatherWindows")),
        "advice": _normalize_advice(item.get("advice")),
        "verification": _normalize_verification(item.get("verification")),
        "waterBalance": _normalize_water_balance(item.get("waterBalance")),
    }


class DynamoDBRepository:
    def __init__(self):
        import boto3

        configuration_table_name = os.getenv("CONFIGURATION_TABLE")
        insights_table_name = os.getenv("INSIGHTS_TABLE")
        if not configuration_table_name or not insights_table_name:
            raise RuntimeError(
                "CONFIGURATION_TABLE and INSIGHTS_TABLE must be configured"
            )

        endpoint = os.getenv("DYNAMODB_ENDPOINT")
        kwargs = {"region_name": os.getenv("AWS_REGION", "ap-southeast-1")}
        if endpoint:
            kwargs["endpoint_url"] = endpoint

        self.resource = boto3.resource("dynamodb", **kwargs)
        self.configuration_table = self.resource.Table(configuration_table_name)
        self.insights_table = self.resource.Table(insights_table_name)

    def get_region(self, region_id):
        definition = REGION_DEFINITIONS.get(region_id)
        if not definition:
            return None

        response = self.configuration_table.get_item(
            Key={
                "PK": "REGIONS",
                "SK": f"REGION#{definition['weatherRegionId']}",
            }
        )
        item = response.get("Item")
        if (
            not item
            or item.get("weatherRegionId") != definition["weatherRegionId"]
            or item.get("marketRegionId") != definition["marketRegionId"]
            or item.get("enabled") is False
        ):
            return None
        return item

    def get_data(self, region_id, data_type):
        if data_type not in ("briefing", "price", "weather"):
            return None

        definition = REGION_DEFINITIONS.get(region_id)
        if not definition:
            return None

        response = self.insights_table.get_item(
            Key={
                "PK": f"REGION#{definition['weatherRegionId']}",
                "SK": "BRIEFING#LATEST",
            }
        )
        item = response.get("Item")
        if (
            not item
            or item.get("weatherRegionId") != definition["weatherRegionId"]
            or item.get("marketRegionId") != definition["marketRegionId"]
        ):
            return None

        return normalize_insight(item, region_id)
