"""Tests of file upload and processing."""
from datetime import datetime, timezone
from pathlib import Path

from app.worker import run_once

NOW = datetime(2026, 11, 16, tzinfo=timezone.utc)
DATA = Path(__file__).resolve().parents[2] / "data"


def upload(client, dataset_id, filename):
    """Upload a file from data/ and return the response."""
    return client.post(
        f"/api/datasets/{dataset_id}/ingestions?filename={filename}",
        content=(DATA / filename).read_bytes(),
        headers={"Content-Type": "text/csv"},
    )


def test_create_dataset(client):
    response = client.post("/api/datasets", json={"name": "  Building A  "})
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Building A"
    assert body["owner"] == "Team"
    assert body["measurement_count"] == 0


def test_name_errors(client):
    assert client.post("/api/datasets", json={"name": "ab"}).status_code == 422
    assert client.post("/api/datasets", json={"name": "Dataset", "id": "x"}).status_code == 422
    client.post("/api/datasets", json={"name": "Dataset A"})
    assert client.post("/api/datasets", json={"name": "Dataset A"}).status_code == 409


def test_upload_is_pending(client, dataset_id):
    response = upload(client, dataset_id, "room-measurements-2026-10-05.csv")
    assert response.status_code == 202
    assert response.json()["status"] == "pending"
    assert "content" not in response.json()
    assert response.headers["Location"].startswith("/api/ingestions/")


def test_upload_refused(client, dataset_id):
    url = f"/api/datasets/{dataset_id}/ingestions?filename=a.csv"
    assert client.post(url, content=b"", headers={"Content-Type": "text/csv"}).status_code == 422
    assert client.post(url, json={}).status_code == 415
    big = b"x" * 1_048_577
    assert client.post(url, content=big, headers={"Content-Type": "text/csv"}).status_code == 413


def test_reference_file(client, dataset_id):
    ingestion_id = upload(client, dataset_id, "room-measurements-2026-10-05.csv").json()["id"]
    run_once(NOW)
    body = client.get(f"/api/ingestions/{ingestion_id}").json()
    assert body["status"] == "succeeded"
    assert (body["rows_accepted"], body["rows_rejected"], body["rows_duplicate"]) == (63, 0, 0)
    assert client.get(f"/api/datasets/{dataset_id}").json()["measurement_count"] == 63


def test_error_file(client, dataset_id):
    ingestion_id = upload(client, dataset_id, "measurements-with-errors.csv").json()["id"]
    run_once(NOW)
    body = client.get(f"/api/ingestions/{ingestion_id}").json()
    assert (body["rows_accepted"], body["rows_rejected"], body["rows_duplicate"]) == (4, 7, 1)
    assert body["errors"] == [
        {"line": 5, "reason": "Invalid co2_ppm"},
        {"line": 6, "reason": "Invalid humidity_pct"},
        {"line": 7, "reason": "Invalid measured_at"},
        {"line": 8, "reason": "Invalid room"},
        {"line": 9, "reason": "measured_at in the future"},
        {"line": 10, "reason": "Invalid temperature_c"},
        {"line": 12, "reason": "Expected 5 columns"},
    ]


def test_second_upload_adds_nothing(client, dataset_id):
    upload(client, dataset_id, "room-measurements-2026-10-05.csv")
    run_once(NOW)
    second = upload(client, dataset_id, "room-measurements-2026-10-05.csv").json()["id"]
    run_once(NOW)
    body = client.get(f"/api/ingestions/{second}").json()
    assert (body["rows_accepted"], body["rows_duplicate"]) == (0, 63)
    assert client.get(f"/api/datasets/{dataset_id}").json()["measurement_count"] == 63


def test_invalid_header_and_retry(client, dataset_id):
    ingestion_id = upload(client, dataset_id, "invalid-header.csv").json()["id"]
    run_once(NOW)
    body = client.get(f"/api/ingestions/{ingestion_id}").json()
    assert (body["status"], body["error_message"]) == ("failed", "Invalid header")
    assert client.get(f"/api/datasets/{dataset_id}").json()["measurement_count"] == 0
    assert client.post(f"/api/ingestions/{ingestion_id}/retry").status_code == 200
    assert client.post(f"/api/ingestions/{ingestion_id}/retry").status_code == 409


def test_stats(client, dataset_id):
    upload(client, dataset_id, "room-measurements-2026-10-05.csv")
    run_once(NOW)
    rooms = client.get(f"/api/datasets/{dataset_id}/stats").json()["rooms"]
    assert [r["room"] for r in rooms] == ["A101", "A102", "B201"]
    a101 = rooms[0]
    assert (a101["measurements"], a101["co2_avg"], a101["co2_min"], a101["co2_max"]) == (21, 636.1, 430, 1092)
    assert (a101["temperature_avg"], a101["humidity_avg"]) == (20.3, 44.2)
    bad = client.get(f"/api/datasets/{dataset_id}/stats?from=2026-10-06T00:00:00Z&to=2026-10-05T00:00:00Z")
    assert bad.status_code == 422


def test_delete_dataset(client, dataset_id):
    upload(client, dataset_id, "room-measurements-2026-10-05.csv")
    run_once(NOW)
    response = client.delete(f"/api/datasets/{dataset_id}")
    assert response.status_code == 204 and response.content == b""
    assert client.get(f"/api/datasets/{dataset_id}").status_code == 404


def test_unknown_and_malformed_ids(client):
    assert client.get("/api/datasets/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/api/datasets/not-a-uuid").status_code == 422