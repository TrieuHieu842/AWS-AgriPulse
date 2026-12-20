
import pytest

from src.collectors.price import (
    parse_price_value,
    normalize_price,
    parse_chocaphe,
    collect_price_csv,
    collect_chocaphe
)

from src.utils.validation import ValidationError


HTML_SAMPLE = """
<html>
<body>
<table>
    <thead>
        <tr>
            <th>Ngày</th>
            <th>Giá trung bình (₫/kg)</th>
            <th>Thay đổi</th>
            <th>Xu hướng</th>
        </tr>
    </thead>
    <tbody>
        <tr>
            <td>05/12/2026</td>
            <td>72.800</td>
            <td>-500</td>
            <td>Giảm nhẹ</td>
        </tr>
        <tr>
            <td>04/12/2026</td>
            <td>73.300</td>
            <td>-600</td>
            <td>Giảm nhẹ</td>
        </tr>
    </tbody>
</table>
</body>
</html>
"""


@pytest.fixture
def price_row():
    return {
        "marketRegionId": "dak-lak",
        "marketDate": "2026-12-05",
        "priceVndPerKg": 72800,
        "source": "chocaphe.vn"
    }


# ==================================================
# PRICE VALUE TESTS
# ==================================================

@pytest.mark.parametrize(
    "value, expected",
    [
        ("72.800", 72800),
        ("72.300đ", 72300),
        ("72.500 đ", 72500),
        ("71.800\u00a0₫", 71800),
        (" 72300₫ ", 72300),
        ("73.000", 73000),
        ("72800", 72800),
        (72800, 72800)
    ]
)
def test_valid_price(value, expected):
    assert parse_price_value(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "-500",
        "abc",
        "72.80",
        "72,800",
        "72.30đ",
        "72.300đđ",
        "72đ300",
        "đ72.300",
        "72.300đ/kg",
        "0₫",
        "đ",
        0,
        -1,
        True,
        None,
        72800.5
    ]
)
def test_invalid_price(value):
    with pytest.raises(ValidationError):
        parse_price_value(value)


# ==================================================
# NORMALIZATION TESTS
# ==================================================

def test_normalize_price(price_row):
    record = normalize_price(
        price_row,
        is_fixture=False
    )

    assert record["priceVndPerKg"] == 72800
    assert record["isFixture"] is False
    assert record["currency"] == "VND"
    assert record["unit"] == "kg"


def test_price_keys(price_row):
    record = normalize_price(price_row)

    assert record["PK"] == (
        "PRICE#dak-lak#robusta-domestic"
    )

    assert record["SK"] == "DATE#2026-12-05"


def test_invalid_region(price_row):
    price_row["marketRegionId"] = "unknown"

    with pytest.raises(ValidationError):
        normalize_price(price_row)


def test_future_date(price_row):
    price_row["marketDate"] = "2099-01-01"

    with pytest.raises(ValidationError):
        normalize_price(price_row)


def test_invalid_date(price_row):
    price_row["marketDate"] = "invalid"

    with pytest.raises(ValidationError):
        normalize_price(price_row)


def test_empty_source(price_row):
    price_row["source"] = ""

    with pytest.raises(ValidationError):
        normalize_price(price_row)


def test_same_snapshot(price_row):
    first = normalize_price(price_row)
    second = normalize_price(price_row)

    assert first["snapshotId"] == second["snapshotId"]


def test_changed_snapshot(price_row):
    first = normalize_price(price_row)

    price_row["priceVndPerKg"] = 73000

    second = normalize_price(price_row)

    assert first["snapshotId"] != second["snapshotId"]


# ==================================================
# HTML PARSER TESTS
# ==================================================

def test_parse_html():
    records = parse_chocaphe(
        HTML_SAMPLE,
        "dak-lak"
    )

    assert len(records) == 2
    assert records[0]["priceVndPerKg"] == 72800
    assert records[0]["marketDate"] == "2026-12-05"
    assert records[0]["isFixture"] is False
    assert records[0]["source"] == "chocaphe.vn"
    assert records[0]["collectionMethod"] == "WEB_SCRAPING"


def test_currency_suffix_does_not_change_html_price_or_snapshot():
    html = HTML_SAMPLE.replace("72.800", "72.800đ").replace("73.300", "73.300&nbsp;₫")
    original = parse_chocaphe(HTML_SAMPLE, "dak-lak")
    parsed = parse_chocaphe(html, "dak-lak")

    assert [row["priceVndPerKg"] for row in parsed] == [72800, 73300]
    assert [row["snapshotId"] for row in parsed] == [row["snapshotId"] for row in original]


def test_sorted_dates():
    records = parse_chocaphe(
        HTML_SAMPLE,
        "dak-lak"
    )

    dates = [
        record["marketDate"]
        for record in records
    ]

    assert dates == sorted(
        dates,
        reverse=True
    )


def test_missing_table():
    with pytest.raises(ValidationError):
        parse_chocaphe(
            "<html>No table</html>",
            "dak-lak"
        )


def test_duplicate_date():
    html = HTML_SAMPLE.replace(
        "04/12/2026",
        "05/12/2026"
    )

    with pytest.raises(ValidationError):
        parse_chocaphe(html, "dak-lak")


def test_invalid_html_price():
    html = HTML_SAMPLE.replace(
        "72.800",
        "unknown"
    )

    with pytest.raises(ValidationError):
        parse_chocaphe(html, "dak-lak")


def test_invalid_html_date():
    html = HTML_SAMPLE.replace(
        "05/12/2026",
        "invalid"
    )

    with pytest.raises(ValidationError):
        parse_chocaphe(html, "dak-lak")


# ==================================================
# HTTP TESTS
# ==================================================


def test_http_collection(responses_mock):
    responses_mock.add(
        responses_mock.GET,
        "https://chocaphe.vn/gia-ca-phe-dak-lak.cfx",
        body=HTML_SAMPLE.encode("utf-8"),
        status=200,
        content_type="text/html; charset=utf-8"
    )

    records = collect_chocaphe("dak-lak")

    assert len(records) == 2
    assert records[0]["priceVndPerKg"] == 72800



@pytest.fixture
def responses_mock():
    import responses

    with responses.RequestsMock() as mock:
        yield mock


# ==================================================
# CSV FALLBACK TESTS
# ==================================================

def test_csv_fallback(tmp_path):
    file = tmp_path / "price.csv"

    file.write_text(
        "marketRegionId,marketDate,"
        "priceVndPerKg,source\n"
        "dak-lak,2026-12-05,72800,manual\n",
        encoding="utf-8"
    )

    records = collect_price_csv(file)

    assert len(records) == 1
    assert records[0]["isFixture"] is True
    assert records[0]["collectionMethod"] == "CSV"


def test_csv_duplicate(tmp_path):
    file = tmp_path / "price.csv"

    file.write_text(
        "marketRegionId,marketDate,"
        "priceVndPerKg,source\n"
        "dak-lak,2026-12-05,72800,manual\n"
        "dak-lak,2026-12-05,72800,manual\n",
        encoding="utf-8"
    )

    with pytest.raises(ValidationError):
        collect_price_csv(file)


def test_csv_missing_columns(tmp_path):
    file = tmp_path / "price.csv"

    file.write_text(
        "marketRegionId,marketDate\n"
        "dak-lak,2026-12-05\n",
        encoding="utf-8"
    )

    with pytest.raises(ValidationError):
        collect_price_csv(file)
