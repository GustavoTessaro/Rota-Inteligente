import json
from unittest.mock import Mock, sentinel

import pytest

from app.config import Settings
from app.services import google_maps_service as maps
from app.services import google_route_optimization_service as routes


PROJECT = "fixture-project"
SCOPE = "https://www.googleapis.com/auth/cloud-platform"
SYNTHETIC_KEY = "synthetic-marker-never-log"
INFO = {
    "type": "service_account",
    "project_id": PROJECT,
    "client_email": "runtime@fixture-project.iam.gserviceaccount.com",
    "private_key": SYNTHETIC_KEY,
    "token_uri": "https://oauth2.googleapis.com/token",
}


@pytest.fixture
def auth(monkeypatch):
    library = Mock()
    load = library.Credentials.from_service_account_info
    load.return_value.token = "synthetic-token"
    load.return_value.expiry = None
    load_file = library.Credentials.from_service_account_file
    load_file.return_value.token = "synthetic-file-token"
    load_file.return_value.expiry = None
    monkeypatch.setattr(routes, "service_account", library)
    monkeypatch.setattr(routes, "GoogleAuthRequest", lambda: sentinel.transport)
    call = Mock(side_effect=AssertionError("External calls are disabled"))
    monkeypatch.setattr(routes.httpx, "post", call)
    yield library.Credentials
    call.assert_not_called()


def configure(monkeypatch, inline=None, file=None, project=PROJECT):
    monkeypatch.delenv("GOOGLE_ROUTE_OPTIMIZATION_PROJECT_ID", raising=False)
    settings = Settings(
        _env_file=None,
        google_route_optimization_service_account_json=inline,
        google_route_optimization_service_account_file=file,
        google_route_optimization_project_id=project,
        google_route_optimization_scope=SCOPE,
    )
    monkeypatch.setattr(routes, "get_settings", lambda: settings)
    return settings


def test_inline_credentials_take_precedence_and_keep_token_renewal(monkeypatch, auth):
    configure(monkeypatch, json.dumps(INFO), "unused.json")
    service = routes.GoogleRouteOptimizationService(service_account_file="also-unused.json")
    clock = [1000]
    monkeypatch.setattr(routes.time, "time", lambda: clock[0])

    assert service._get_access_token() == "synthetic-token"
    auth.from_service_account_info.assert_called_once_with(INFO, scopes=[SCOPE])
    auth.from_service_account_info.return_value.refresh.assert_called_once_with(sentinel.transport)
    auth.from_service_account_file.assert_not_called()
    clock[0] = 4539
    assert service._get_access_token() == "synthetic-token"
    assert auth.from_service_account_info.call_count == 1
    clock[0] = 4540
    assert service._get_access_token() == "synthetic-token"
    assert auth.from_service_account_info.call_count == 2


@pytest.mark.parametrize("inline", [
    "",
    "broken " + SYNTHETIC_KEY,
    "[]",
    json.dumps({key: value for key, value in INFO.items() if key != "private_key"}),
    json.dumps({**INFO, "type": "authorized_user"}),
    json.dumps({**INFO, "project_id": "another-project"}),
    json.dumps({**INFO, "token_uri": "https://example.invalid/token"}),
])
def test_invalid_inline_credentials_do_not_use_the_file(monkeypatch, auth, caplog, inline):
    configure(monkeypatch, inline, "unused.json")
    service = routes.GoogleRouteOptimizationService()

    with pytest.raises(RuntimeError, match="Invalid Route Optimization inline") as error:
        service._get_access_token()

    assert error.value.__context__ is None
    assert SYNTHETIC_KEY not in str(error.value) + caplog.text
    auth.from_service_account_info.assert_not_called()
    auth.from_service_account_file.assert_not_called()


def test_loader_failure_is_sanitized_and_leaves_alternative_to_fallback(monkeypatch, auth, caplog):
    configure(monkeypatch, json.dumps(INFO), "unused.json")
    monkeypatch.setattr(maps.settings, "use_google_route_optimization", True)
    auth.from_service_account_info.side_effect = ValueError(SYNTHETIC_KEY)
    service = routes.GoogleRouteOptimizationService(endpoint="https://example.invalid/route")
    monkeypatch.setattr(maps, "GoogleRouteOptimizationService", lambda: service)
    point = {"lat": 0.0, "lng": 0.0}

    result = maps.GoogleMapsService().optimize_route(point, point, [{"lat": 0.1, "lng": 0.1}])

    assert result["optimized"] is False
    assert result["procedencia"] == "FALLBACK"
    assert result["metricas_estimadas"] is True
    assert result["optimized_order"] == [0]
    assert "inline service account configuration is invalid" in caplog.text
    assert SYNTHETIC_KEY not in caplog.text + repr(result)
    auth.from_service_account_file.assert_not_called()


def test_file_credentials_remain_available_without_inline_configuration(monkeypatch, auth, tmp_path):
    filename = str(tmp_path / "fixture.json")
    configure(monkeypatch, file=filename)
    assert routes.GoogleRouteOptimizationService()._get_access_token() == "synthetic-file-token"
    auth.from_service_account_file.assert_called_once_with(filename, scopes=[SCOPE])
    auth.from_service_account_info.assert_not_called()


def test_missing_credentials_do_not_refresh(monkeypatch, auth):
    configure(monkeypatch)
    assert routes.GoogleRouteOptimizationService()._get_access_token() is None
    assert auth.mock_calls == []


def test_inline_secret_is_excluded_from_settings_output(monkeypatch):
    monkeypatch.setenv("GOOGLE_ROUTE_OPTIMIZATION_SERVICE_ACCOUNT_JSON", json.dumps(INFO))
    settings = Settings(_env_file=None)
    secret = settings.google_route_optimization_service_account_json
    assert json.loads(secret.get_secret_value()) == INFO
    assert SYNTHETIC_KEY not in repr(settings) + str(secret) + settings.model_dump_json()
    assert "google_route_optimization_service_account_json" not in settings.model_dump()
