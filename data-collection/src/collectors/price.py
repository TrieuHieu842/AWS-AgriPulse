
import csv
import hashlib
import json
import logging
import re
import time

from datetime import date, datetime, timedelta, timezone

import requests

from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from ..utils.schema import (
    price_pk,
    date_key,
    utc_now,
    SCHEMA_VERSION
)

from ..utils.validation import (
    ValidationError,
    validate_price,
    validate_required
)


logger = logging.getLogger(__name__)


# ==================================================
# 1. CONFIGURATION
# ==================================================

SERIES_ID = "robusta-domestic"

SOURCE_NAME = "chocaphe.vn"

CHO_CAPHE_URLS = {
    "dak-lak": "https://chocaphe.vn/gia-ca-phe-dak-lak.cfx",
    "dak-nong": "https://chocaphe.vn/gia-ca-phe-dak-nong.cfx",
    "gia-lai": "https://chocaphe.vn/gia-ca-phe-gia-lai.cfx",
    "lam-dong": "https://chocaphe.vn/gia-ca-phe-lam-dong.cfx"
}

MARKET_REGIONS = set(CHO_CAPHE_URLS)

REQUIRED_FIELDS = [
    "marketRegionId",
    "marketDate",
    "priceVndPerKg",
    "source"
]

VN_TIMEZONE = timezone(timedelta(hours=7))

REQUEST_TIMEOUT = (5, 15)
REQUEST_DELAY = 1


# ==================================================
# 2. HTTP SESSION
# ==================================================

def create_session():
    retry = Retry(
        total=2,
        connect=2,
        read=2,
        status=2,
        backoff_factor=1,
        status_forcelist=[500, 502, 503, 504],
        allowed_methods={"GET"},
        respect_retry_after_header=False,
        raise_on_status=False
    )

    session = requests.Session()

    adapter = HTTPAdapter(max_retries=retry)

    session.mount("https://", adapter)

    session.headers.update({
        "User-Agent": "AgriPulseAI/1.0",
        "Accept": "text/html"
    })

    return session


# ==================================================
# 3. PRICE VALIDATION
# ==================================================

def parse_price_value(value):
    if type(value) is int:
        price = value

    elif isinstance(value, str):
        value = value.strip()
        # Chocaphe may append a single dong symbol, with or without a space.
        if value.endswith(("đ", "₫")):
            value = value[:-1].rstrip()

        if not re.fullmatch(
            r"(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)",
            value
        ):
            raise ValidationError(
                f"Invalid price format: {value}"
            )

        price = int(value.replace(".", ""))

    else:
        raise ValidationError("Invalid price type")

    validate_price(price)

    return price


# ==================================================
# 4. NORMALIZATION
# ==================================================

def normalize_price(
    row,
    *,
    is_fixture=True,
    collection_method="CSV",
    source_url=None
):
    validate_required(row, REQUIRED_FIELDS)

    region = str(row["marketRegionId"]).strip()
    source = str(row["source"]).strip()

    if region not in MARKET_REGIONS:
        raise ValidationError(
            f"Invalid market region: {region}"
        )

    if not source:
        raise ValidationError("Missing price source")

    try:
        market_date = date.fromisoformat(
            str(row["marketDate"]).strip()
        )

    except (ValueError, TypeError) as error:
        raise ValidationError(
            "Invalid market date"
        ) from error

    today = datetime.now(VN_TIMEZONE).date()

    if market_date > today:
        raise ValidationError("Future market date")

    price = parse_price_value(row["priceVndPerKg"])

    business_data = {
        "marketRegionId": region,
        "marketDate": market_date.isoformat(),
        "seriesId": SERIES_ID,
        "priceVndPerKg": price,
        "currency": "VND",
        "unit": "kg",
        "source": source
    }

    snapshot_id = hashlib.sha256(
        json.dumps(
            business_data,
            sort_keys=True
        ).encode("utf-8")
    ).hexdigest()

    record = {
        "PK": price_pk(region, SERIES_ID),
        "SK": date_key(market_date.isoformat()),
        "schemaVersion": SCHEMA_VERSION,
        "isFixture": is_fixture,
        "dataType": "PRICE",
        "collectionMethod": collection_method,
        "snapshotId": snapshot_id,
        "fetchedAt": utc_now(),
        "marketTimezone": "Asia/Ho_Chi_Minh",
        **business_data
    }

    if source_url:
        record["sourceUrl"] = source_url

    return record


# ==================================================
# 5. HTML PARSER
# ==================================================

def find_price_table(soup):
    matched_tables = []

    for table in soup.find_all("table"):
        first_row = table.find("tr")

        if first_row is None:
            continue

        headers = [
            cell.get_text(" ", strip=True)
            for cell in first_row.find_all(["th", "td"])
        ]

        if (
            "Ngày" in headers
            and any(
                "Giá trung bình" in header
                and "/kg" in header
                for header in headers
            )
        ):
            matched_tables.append(table)

    if len(matched_tables) != 1:
        raise ValidationError(
            "Expected exactly one price history table"
        )

    return matched_tables[0]


def parse_chocaphe(html, region):
    if region not in MARKET_REGIONS:
        raise ValidationError("Invalid market region")

    soup = BeautifulSoup(html, "html.parser")

    table = find_price_table(soup)

    records = []
    seen_dates = set()

    for row in table.find_all("tr")[1:]:
        cells = row.find_all("td")

        if not cells:
            continue

        if len(cells) != 4:
            raise ValidationError(
                "Unexpected price table structure"
            )

        date_text = cells[0].get_text(strip=True)
        price_text = cells[1].get_text(strip=True)

        try:
            market_date = datetime.strptime(
                date_text,
                "%d/%m/%Y"
            ).date().isoformat()

        except ValueError as error:
            raise ValidationError(
                f"Invalid market date: {date_text}"
            ) from error

        if market_date in seen_dates:
            raise ValidationError(
                f"Duplicate market date: {market_date}"
            )

        price = parse_price_value(price_text)

        record = normalize_price(
            {
                "marketRegionId": region,
                "marketDate": market_date,
                "priceVndPerKg": price,
                "source": SOURCE_NAME
            },
            is_fixture=False,
            collection_method="WEB_SCRAPING",
            source_url=CHO_CAPHE_URLS[region]
        )

        seen_dates.add(market_date)
        records.append(record)

    if not records:
        raise ValidationError(
            "No price records found"
        )

    return sorted(
        records,
        key=lambda item: item["marketDate"],
        reverse=True
    )


# ==================================================
# 6. AUTOMATIC PRICE COLLECTION
# ==================================================

def collect_chocaphe(region, session=None):
    if region not in MARKET_REGIONS:
        raise ValidationError("Invalid market region")

    owns_session = session is None

    if owns_session:
        session = create_session()

    try:
        url = CHO_CAPHE_URLS[region]

        response = session.get(
            url,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False
        )

        if response.status_code != 200:
            raise requests.HTTPError(
                f"Unexpected HTTP {response.status_code}",
                response=response
            )

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "text/html" not in content_type:
            raise ValidationError(
                "Expected HTML response"
            )

        records = parse_chocaphe(
            response.content,
            region
        )

        logger.info(
            "Collected %s price records for %s",
            len(records),
            region
        )

        return records

    finally:
        if owns_session:
            session.close()


def collect_all_prices():
    records = []
    errors = {}

    regions = list(CHO_CAPHE_URLS)

    with create_session() as session:

        for index, region in enumerate(regions):

            try:
                result = collect_chocaphe(
                    region,
                    session=session
                )

                records.extend(result)

            except requests.HTTPError as error:
                errors[region] = str(error)

                status = (
                    error.response.status_code
                    if error.response is not None
                    else None
                )

                logger.error(
                    "Price collection failed: %s - %s",
                    region,
                    error
                )

                # Stop if the source restricts access.
                if status in (401, 403, 429):
                    for remaining in regions[index + 1:]:
                        errors[remaining] = (
                            "Skipped: source restricted access"
                        )

                    break

            except (
                requests.RequestException,
                ValidationError
            ) as error:
                errors[region] = str(error)

                logger.error(
                    "Price collection failed: %s - %s",
                    region,
                    error
                )

            if index < len(regions) - 1:
                time.sleep(REQUEST_DELAY)

    return records, errors


# ==================================================
# 7. CSV FALLBACK
# ==================================================

def collect_price_csv(file_path, *, is_fixture=True):
    records = []
    seen_keys = set()

    with open(
        file_path,
        mode="r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        if not reader.fieldnames:
            raise ValidationError("Empty CSV file")

        if not set(REQUIRED_FIELDS).issubset(
            reader.fieldnames
        ):
            raise ValidationError(
                "Missing CSV columns"
            )

        for line_number, row in enumerate(
            reader, start=2
        ):
            try:
                record = normalize_price(
                    row,
                    is_fixture=is_fixture,
                    collection_method="CSV"
                )

                key = (
                    record["PK"],
                    record["SK"]
                )

                if key in seen_keys:
                    raise ValidationError(
                        f"Duplicate record: {key}"
                    )

                seen_keys.add(key)
                records.append(record)

            except ValidationError as error:
                raise ValidationError(
                    f"CSV line {line_number}: {error}"
                ) from error

    if not records:
        raise ValidationError("No price records")

    return records
