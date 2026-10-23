"""Tests for POST /report (step 018c). Offline: the database write is monkeypatched."""

from __future__ import annotations

import logging

import psycopg
import pytest
from fastapi.testclient import TestClient

from api import main

client = TestClient(main.app, raise_server_exceptions=False)

# Distinctive strings so a leak into a log or response is unmistakable.
EMAIL = "leakcheck.person@example.com"
DETAILS = "UNIQUE-DETAILS-TEXT-12345"


def body(**over):
    base = {"reason": "wrong_fee", "details": DETAILS, "email": EMAIL, "page": "/en/ask?q=x", "lang": "en"}
    base.update(over)
    return base


@pytest.fixture(autouse=True)
def fresh_limiter():
    main._report_times.clear()
    yield
    main._report_times.clear()


@pytest.fixture
def stored(monkeypatch):
    rows = []
    monkeypatch.setattr(main, "_store_report", lambda r: rows.append(r))
    return rows


def test_happy_path_stores_values_and_returns_201(stored):
    r = client.post("/report", json=body(details="  padded  ", email=" a@b.co "))
    assert r.status_code == 201
    assert r.json() == {"status": "received"}
    (row,) = stored
    assert (row.reason, row.details, row.email, row.page, row.lang) == ("wrong_fee", "padded", "a@b.co", "/en/ask?q=x", "en")


def test_email_and_page_are_optional(stored):
    r = client.post("/report", json={"reason": "outdated", "details": "", "lang": "ne"})
    assert r.status_code == 201
    assert stored[0].email is None and stored[0].page == ""


def test_blank_email_becomes_none(stored):
    assert client.post("/report", json=body(email="  ")).status_code == 201
    assert stored[0].email is None


@pytest.mark.parametrize(
    "over",
    [
        {"reason": "nonsense"},
        {"reason": "other", "details": "   "},  # "other" needs a description, as in the form
        {"details": "x" * 2001},
        {"email": "not-an-email"},
        {"email": "a@b.co" + "x" * 260},
        {"page": "https://evil.example/x"},
        {"page": "//evil.example"},
        {"page": "ne/ask"},
        {"page": "/" + "a" * 500},
        {"lang": "rn"},
    ],
)
def test_validation_failures_are_422_and_store_nothing(stored, over):
    assert client.post("/report", json=body(**over)).status_code == 422
    assert stored == []


def test_missing_fields_are_422(stored):
    assert client.post("/report", json={"details": "x"}).status_code == 422


def test_database_down_is_503(monkeypatch):
    def boom(_):
        raise psycopg.OperationalError("could not connect to postgresql://u:pw@host/db")

    monkeypatch.setattr(main, "_store_report", boom)
    r = client.post("/report", json=body())
    assert r.status_code == 503
    assert "pw@host" not in r.text and "postgresql" not in r.text


def test_other_errors_are_generic_500(monkeypatch):
    def boom(_):
        raise RuntimeError("secret internals postgresql://u:pw@host/db")

    monkeypatch.setattr(main, "_store_report", boom)
    r = client.post("/report", json=body())
    assert r.status_code == 500
    assert r.json() == {"detail": main._GENERIC_500}
    assert "secret" not in r.text and "Traceback" not in r.text


def test_rate_limit_returns_429_with_retry_after(stored):
    for _ in range(main.REPORT_LIMIT):
        assert client.post("/report", json=body()).status_code == 201
    r = client.post("/report", json=body())
    assert r.status_code == 429
    seconds = r.json()["retry_after_seconds"]
    assert 1 <= seconds <= main.REPORT_WINDOW_SECONDS
    assert r.headers["Retry-After"] == str(seconds)
    assert len(stored) == main.REPORT_LIMIT


def test_rate_limit_window_expires(stored, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(main.time, "monotonic", lambda: now[0])
    for _ in range(main.REPORT_LIMIT):
        client.post("/report", json=body())
    assert client.post("/report", json=body()).status_code == 429
    now[0] += main.REPORT_WINDOW_SECONDS + 1
    assert client.post("/report", json=body()).status_code == 201


def test_email_and_details_never_reach_logs(stored, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    client.post("/report", json=body())  # success path
    monkeypatch.setattr(main, "_store_report", lambda r: (_ for _ in ()).throw(RuntimeError(EMAIL + DETAILS)))
    client.post("/report", json=body())  # failure path
    assert "report stored reason=wrong_fee" in caplog.text
    assert EMAIL not in caplog.text and DETAILS not in caplog.text


@pytest.mark.parametrize("field", ["details", "email", "page"])
def test_nul_byte_is_422_without_echo(stored, field):
    value = {"details": "a\x00b", "email": "a\x00@b.co", "page": "/a\x00b"}[field]
    r = client.post("/report", json=body(**{field: value}))
    assert r.status_code == 422
    assert stored == []
    assert "NUL" in r.text


def test_prune_expires_old_entries_for_all_clients(stored, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(main.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(main, "REPORT_MAX_CLIENTS", 3)
    for i in range(4):  # four clients with one old, non-empty entry each
        main._report_retry_after(f"old{i}")
    now[0] += main.REPORT_WINDOW_SECONDS + 1
    assert main._report_retry_after("new") == 0  # 5 keys > cap of 3: triggers the prune
    assert list(main._report_times) == ["new"]
