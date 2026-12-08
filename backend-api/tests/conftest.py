import os
import sys
import tempfile
from pathlib import Path
from zlib import crc32

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PYTEST_DIRECTORY = tempfile.TemporaryDirectory(prefix="rota-inteligente-pytest-")
PYTEST_DATABASE_PATH = Path(PYTEST_DIRECTORY.name) / "test.db"
PYTEST_DATABASE_URL = f"sqlite:///{PYTEST_DATABASE_PATH.as_posix()}"

os.environ.update(
    APP_ENV="test",
    DATABASE_URL=PYTEST_DATABASE_URL,
    SEED_DATABASE="true",
    JWT_SECRET="fixture-only-jwt-signing-key-not-for-production",
    GEOCODING_PROVIDER="nominatim",
    NOMINATIM_EMAIL="",
    GOOGLE_MAPS_API_KEY="",
    GOOGLE_MAPS_RESTRICTED_KEY="",
    USE_GOOGLE_ROUTE_OPTIMIZATION="false",
    GOOGLE_ROUTE_OPTIMIZATION_SERVICE_ACCOUNT_JSON="",
    GOOGLE_ROUTE_OPTIMIZATION_SERVICE_ACCOUNT_FILE="",
    GOOGLE_ROUTE_OPTIMIZATION_ENDPOINT="",
    GOOGLE_ROUTE_OPTIMIZATION_PROJECT_ID="",
)

import pytest
from fastapi.testclient import TestClient

from app import seed
from app.config import settings
from app.database import engine
from app.main import app

# Prevent local .env secrets from being loaded while keeping the suite's default file-only behavior.
settings.google_route_optimization_service_account_json = None


@pytest.fixture(autouse=True)
def disposable_database():
    yield
    engine.dispose()
    PYTEST_DATABASE_PATH.unlink(missing_ok=True)


class FixtureGeocoder:
    def geocode(self, address):
        address_id = crc32(address.encode("utf-8"))
        return {
            "status": "OK",
            "results": [{
                "formatted_address": address,
                "geometry": {"location": {
                    "lat": -27.8 - (address_id % 1000) / 100000,
                    "lng": -50.3 - (address_id // 1000 % 1000) / 100000,
                }},
                "place_id": f"fixture-{address_id}",
            }],
        }


@pytest.fixture()
def client(monkeypatch, request):
    if request.node.get_closest_marker("with_demo_routes") is None:
        monkeypatch.setattr(seed, "_ensure_demo_routes", lambda db: None)
    monkeypatch.setattr("app.deps.get_geocoding_service", FixtureGeocoder)
    monkeypatch.setattr("app.routers.rotas.get_geocoding_service", FixtureGeocoder)
    monkeypatch.setattr("app.services.route_optimization.get_geocoding_service", FixtureGeocoder)
    with TestClient(app) as test_client:
        yield test_client


def pytest_configure(config):
    config.addinivalue_line("markers", "with_demo_routes: seed the demonstration routes")


@pytest.fixture()
def admin_headers(client):
    response = client.post("/api/auth/login", json={
        "email": "admin@sistema.com", "senha": "123456",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f'Bearer {response.json()["token"]}'}
