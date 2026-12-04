from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from app.api_maps import get_google_maps_service
from app.config import get_settings, settings
from app.database import SessionLocal
from app.main import app
from app.models import Entrega, Organizacao, Perfil, Usuario
from app.tracking import manager


def _login(client, email):
    response = client.post("/api/auth/login", json={"email": email, "senha": "123456"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_order_delivery_and_address_access_follows_organization(client, admin_headers):
    north = _login(client, "gestor1@sistema.com")
    south = _login(client, "gestor2@sistema.com")
    driver = _login(client, "motorista3@sistema.com")
    other_driver = _login(client, "motorista1@sistema.com")
    with SessionLocal() as db:
        user = db.scalar(select(Usuario).where(Usuario.email == "motorista3@sistema.com"))
        org = db.get(Organizacao, user.organizacao_id)
        delivery = db.scalar(select(Entrega).where(Entrega.entregador_id == user.id))
        delivery.pedido.organizacao_id = org.id
        delivery_id, order_id, org_id = delivery.id, delivery.pedido_id, org.id
        principal = org.endereco_rel
        address_id, client_id = principal.id, principal.cliente_id
        db.commit()

    assert order_id not in {item["id"] for item in client.get("/api/pedidos", headers=north).json()}
    assert delivery_id not in {item["id"] for item in client.get("/api/entregas", headers=north).json()}
    assert address_id not in {
        item["id"] for item in client.get(f"/api/clientes/{client_id}/enderecos", headers=north).json()
    }
    address_delete = client.delete(f"/api/clientes/{client_id}/enderecos/{address_id}", headers=north)
    assert address_delete.status_code == 422
    for method, path in [
        ("GET", f"/api/organizacoes/{org_id}/enderecos"),
        ("GET", f"/api/pedidos/{order_id}/itens"),
        ("PATCH", f"/api/pedidos/{order_id}/cancelar"),
        ("DELETE", f"/api/pedidos/{order_id}"),
        ("GET", f"/api/entregas/{delivery_id}"),
        ("GET", f"/api/entregas/{delivery_id}/historico"),
        ("GET", f"/api/entregas/{delivery_id}/ocorrencias"),
        ("GET", f"/api/entregas/{delivery_id}/comprovante"),
        ("DELETE", f"/api/entregas/{delivery_id}"),
    ]:
        assert client.request(method, path, headers=north).status_code == 403, path
    assert client.get(f"/api/pedidos/{order_id}/itens", headers=south).status_code == 200
    assert client.get(f"/api/entregas/{delivery_id}", headers=admin_headers).status_code == 200
    assert client.get(f"/api/entregas/{delivery_id}/historico", headers=driver).status_code == 200
    assert client.get(f"/api/entregas/{delivery_id}/historico", headers=other_driver).status_code == 403


def test_manager_cannot_assign_driver_from_another_organization(client):
    headers = _login(client, "gestor1@sistema.com")
    with SessionLocal() as db:
        driver = db.scalar(select(Usuario).where(Usuario.email == "motorista1@sistema.com"))
        foreign_driver = db.scalar(select(Usuario).where(Usuario.email == "motorista3@sistema.com"))
        delivery = db.scalar(select(Entrega).where(Entrega.entregador_id == driver.id))
        delivery.pedido.organizacao_id = driver.organizacao_id
        delivery_id, driver_id, foreign_driver_id = delivery.id, driver.id, foreign_driver.id
        db.commit()

    url = f"/api/entregas/{delivery_id}"
    denied = client.patch(url + "/atribuir", headers=headers, json={"entregador_id": foreign_driver_id})
    assert denied.status_code == 422, denied.text
    assert client.get(url, headers=headers).json()["entregador_id"] == driver_id


def test_future_tracking_timestamp_is_rejected(client):
    headers = _login(client, "motorista1@sistema.com")
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    response = client.post("/api/rotas/1/posicoes", headers=headers, json={
        "timestamp": future.isoformat(), "latitude": 0, "longitude": 0,
    })
    assert response.status_code == 422, response.text
    assert any(error["loc"] == ["body", "timestamp"] for error in response.json()["detail"])


@pytest.mark.parametrize("path,payload", [
    ("/api/maps/geocode", {"address": "Synthetic address"}),
    ("/api/maps/directions", {"origin": {}, "destination": {}}),
    ("/api/maps/optimize", {}),
])
def test_billable_maps_endpoints_reject_anonymous_and_driver(client, monkeypatch, path, payload):
    def unexpected_provider():
        pytest.fail("Unauthorized request reached the provider")

    monkeypatch.setitem(app.dependency_overrides, get_google_maps_service, unexpected_provider)
    assert client.post(path, json=payload).status_code == 401
    driver = _login(client, "motorista1@sistema.com")
    assert client.post(path, json=payload, headers=driver).status_code == 403


def test_google_client_config_only_returns_separate_client_key(client, monkeypatch):
    monkeypatch.setattr(settings, "google_maps_api_key", "synthetic-server-key")
    for value, expected in [("synthetic-server-key", None), ("synthetic-client-key", "synthetic-client-key")]:
        monkeypatch.setattr(settings, "google_maps_restricted_key", value)
        response = client.get("/api/maps/config")
        assert response.status_code == 200
        assert response.json()["google_maps_key"] == expected
        assert "synthetic-server-key" not in response.text


def test_jwt_rejects_bad_signature_expired_missing_expiry_and_disabled_account(client):
    headers = _login(client, "gestor1@sistema.com")
    with SessionLocal() as db:
        user = db.scalar(select(Usuario).where(Usuario.email == "gestor1@sistema.com"))
        user_id = user.id
    now = datetime.now(timezone.utc)
    for claims, key in [
        ({"sub": str(user_id), "exp": now + timedelta(minutes=5)}, "different-test-signing-key-" * 2),
        ({"sub": str(user_id), "exp": now - timedelta(minutes=5)}, settings.jwt_secret),
        ({"sub": str(user_id)}, settings.jwt_secret),
    ]:
        token = jwt.encode(claims, key, algorithm="HS256")
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401

    with SessionLocal() as db:
        user = db.get(Usuario, user_id)
        user.perfil = Perfil.CLIENTE
        db.commit()
    assert client.get("/api/pedidos", headers=headers).status_code == 403
    with SessionLocal() as db:
        db.get(Usuario, user_id).ativo = False
        db.commit()
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_validation_does_not_echo_password(client):
    marker = "synthetic-password-value"
    response = client.post("/api/auth/login", json={"senha": marker})
    assert response.status_code == 422
    assert "detail" in response.json()
    assert marker not in response.text


def test_last_active_admin_cannot_be_demoted_or_disabled(client, admin_headers):
    current = client.get("/api/auth/me", headers=admin_headers).json()
    with SessionLocal() as db:
        admin = db.get(Usuario, current["id"])
        db.add(Usuario(nome="Inactive admin", email="inactive@example.com", senha_hash=admin.senha_hash,
                       perfil=Perfil.ADMIN, ativo=False))
        db.commit()
    url = f"/api/usuarios/{current['id']}"
    response = client.put(url, headers=admin_headers, json={
        "nome": current["nome"], "email": current["email"], "perfil": "GESTOR",
    })
    assert response.status_code == 409, response.text
    response = client.patch(url + "/status", headers=admin_headers, json={"ativo": False, "senha": "123456"})
    assert response.status_code == 409, response.text
    assert client.get("/api/auth/me", headers=admin_headers).json()["perfil"] == "ADMIN"


def test_tracking_stops_before_sending_to_disabled_subscriber(client):
    headers = _login(client, "gestor1@sistema.com")
    with client.websocket_connect("/ws/tracking", headers=headers) as ws:
        with SessionLocal() as db:
            user = db.scalar(select(Usuario).where(Usuario.email == "gestor1@sistema.com"))
            organization_id = user.organizacao_id
            user.ativo = False
            db.commit()
        client.portal.call(manager.broadcast, {"type": "rota_posicao", "payload": {}}, organization_id)
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 1008


def test_production_rejects_default_jwt_and_wildcard_cors(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "mssql+pyodbc://example.invalid/demo")
    monkeypatch.setenv("JWT_SECRET", "short")
    monkeypatch.setenv("CORS_ORIGINS", "*")
    with pytest.raises(ValueError, match="JWT_SECRET"):
        get_settings.__wrapped__()
    monkeypatch.setenv("JWT_SECRET", "synthetic-production-auth-test-value")
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        get_settings.__wrapped__()
    monkeypatch.setenv("CORS_ORIGINS", "")
    assert get_settings.__wrapped__().cors_origin_list == []
