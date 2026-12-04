from app.api_maps import maps_config
from app.config import settings


def test_maps_config_never_returns_server_key_when_client_key_is_missing(monkeypatch) -> None:
    monkeypatch.setattr(settings, "google_maps_api_key", "server-only-test-value")
    monkeypatch.setattr(settings, "google_maps_restricted_key", None)
    payload = maps_config()
    assert payload["google_maps_key"] is None
    assert payload["google_maps_key_source"] is None
    assert "server-only-test-value" not in str(payload)
