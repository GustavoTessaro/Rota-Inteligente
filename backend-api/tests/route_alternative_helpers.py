import json

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import CriterioAlternativaRota, Rota, RotaAlternativa


def add_route_alternative(db: Session, route: Rota) -> int:
    db.flush()
    entries = sorted(route.entregas, key=lambda entry: entry.ordem_visita)
    alternative = RotaAlternativa(
        rota=route,
        criterio=CriterioAlternativaRota.MAIS_CURTA,
        distancia_prevista=10,
        duracao_prevista=1,
        sequencia_json=json.dumps([entry.id for entry in entries]),
    )
    db.add(alternative)
    db.flush()
    return alternative.id


def login_driver(client: TestClient, route: dict) -> dict:
    driver = route.get("motorista") or {}
    response = client.post(
        "/api/auth/login",
        json={"email": driver["email"], "senha": "123456"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def select_alternative(client: TestClient, route: dict, criterion: str = "MAIS_CURTA") -> dict:
    headers = login_driver(client, route)
    alternative = next(item for item in route["alternativas"] if item["criterio"] == criterion)
    response = client.post(
        f"/api/rotas/{route['id']}/selecionar-alternativa",
        headers=headers,
        json={"alternativa_id": alternative["id"]},
    )
    assert response.status_code == 200, response.text
    return response.json()
