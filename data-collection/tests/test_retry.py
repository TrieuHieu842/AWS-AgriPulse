
import pytest
import requests
import responses

from src.utils.retry import get_json

URL = "https://example.com/api"


@pytest.fixture(autouse=True)
def disable_sleep(monkeypatch):
    monkeypatch.setattr(
        "src.utils.retry.time.sleep",
        lambda seconds: None
    )


@responses.activate
def test_success():
    responses.get(URL, json={"status": "ok"})

    assert get_json(URL) == {"status": "ok"}
    assert len(responses.calls) == 1


@responses.activate
def test_retry_server_error():
    responses.get(URL, status=503)
    responses.get(URL, json={"status": "ok"})

    assert get_json(URL) == {"status": "ok"}
    assert len(responses.calls) == 2


@responses.activate
def test_retry_timeout():
    responses.get(URL, body=requests.Timeout())
    responses.get(URL, json={"status": "ok"})

    assert get_json(URL) == {"status": "ok"}
    assert len(responses.calls) == 2


@responses.activate
def test_retry_rate_limit():
    responses.get(
        URL,
        status=429,
        headers={"Retry-After": "2"}
    )

    responses.get(URL, json={"status": "ok"})

    assert get_json(URL) == {"status": "ok"}
    assert len(responses.calls) == 2


@responses.activate
def test_no_retry_bad_request():
    responses.get(URL, status=400)

    with pytest.raises(requests.HTTPError):
        get_json(URL)

    assert len(responses.calls) == 1


@responses.activate
def test_max_attempts():
    for _ in range(3):
        responses.get(URL, status=503)

    with pytest.raises(requests.HTTPError):
        get_json(URL)

    assert len(responses.calls) == 3


@responses.activate
def test_no_retry_forbidden():
    responses.get(URL, status=403)

    with pytest.raises(requests.HTTPError):
        get_json(URL)

    assert len(responses.calls) == 1


@responses.activate
def test_excessive_retry_after():
    responses.get(
        URL,
        status=429,
        headers={"Retry-After": "60"}
    )

    with pytest.raises(RuntimeError):
        get_json(URL)

    assert len(responses.calls) == 1
