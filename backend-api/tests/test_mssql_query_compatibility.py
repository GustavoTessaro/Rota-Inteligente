import re

from sqlalchemy import event
from sqlalchemy.dialects import mssql
from sqlalchemy.orm import Session


def test_operational_queries_compile_without_unsupported_mssql_syntax(client, admin_headers):
    login = client.post("/api/auth/login", json={"email": "motorista1@sistema.com", "senha": "123456"})
    assert login.status_code == 200
    driver_headers = {"Authorization": f"Bearer {login.json()['token']}"}
    statements = []

    def capture(state):
        if state.is_select:
            statements.append(str(state.statement.compile(dialect=mssql.dialect())).upper())

    event.listen(Session, "do_orm_execute", capture)
    try:
        assert client.get("/api/relatorios/dashboard", headers=admin_headers).status_code == 200
        assert client.get("/api/rotas/motorista/atual", headers=driver_headers).status_code == 404
        assert client.get("/api/rotas/motorista/resumo-diario", headers=driver_headers).status_code == 200
        admin_id = client.get("/api/auth/me", headers=admin_headers).json()["id"]
        assert client.patch(
            f"/api/usuarios/{admin_id}/status", json={"ativo": False}, headers=admin_headers
        ).status_code == 409
    finally:
        event.remove(Session, "do_orm_execute", capture)

    assert any("UPDLOCK, HOLDLOCK" in sql for sql in statements)
    assert any("ORDER BY CASE" in sql and "ROTAS.DATA_INICIO DESC" in sql for sql in statements)
    assert not any(re.search(r"\b(?:NULLS LAST|IS [01])\b", sql) for sql in statements)
