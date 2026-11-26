"""Shared test set-up: the campus_test database is emptied before each test."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

assert os.environ.get("DATABASE_URL", "").endswith("_test"), "DATABASE_URL must target campus_test"

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def clean_database():
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE datasets CASCADE"))


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def dataset_id(client):
    response = client.post("/api/datasets", json={"name": "Test dataset"})
    assert response.status_code == 201
    return response.json()["id"]