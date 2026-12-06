import pytest
from sqlalchemy import event, select

from app.database import SessionLocal, engine
from app.models import Entrega, Rota, RotaEntrega, StatusRota


@pytest.mark.with_demo_routes
def test_route_and_report_reads_keep_query_counts_bounded(client, admin_headers):
    def login(email):
        response = client.post("/api/auth/login", json={"email": email, "senha": "123456"})
        assert response.status_code == 200
        return {"Authorization": f"Bearer {response.json()['token']}"}

    driver = login("motorista1@sistema.com")
    other_manager = login("gestor2@sistema.com")
    with SessionLocal() as db:
        routes = db.scalars(select(Rota).order_by(Rota.id)).all()
        route = routes[0]
        route.status = StatusRota.EM_EXECUCAO
        first_route_id = route.id
        existing = {entry.entrega_id for entry in route.entregas}
        for order, delivery in enumerate(db.scalars(select(Entrega).order_by(Entrega.id)), 10):
            delivery.pedido.organizacao_id = route.organizacao_id
            if delivery.id not in existing:
                db.add(RotaEntrega(rota=route, entrega_id=delivery.id, ordem_visita=order))
        db.add_all(Rota(nome=f"Rota de teste {i}", organizacao_id=route.organizacao_id) for i in range(8))
        db.commit()

    def measured_get(path, headers):
        statements = []

        def capture(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(engine, "before_cursor_execute", capture)
        try:
            response = client.get(path, headers=headers)
        finally:
            event.remove(engine, "before_cursor_execute", capture)
        assert response.status_code == 200, response.text
        print(f"{path}: {len(statements)} SQL statements")
        return response.json(), len(statements)

    routes, list_queries = measured_get("/api/rotas?limit=10&offset=0", admin_headers)
    detail, detail_queries = measured_get(f"/api/rotas/{first_route_id}", admin_headers)
    current, driver_queries = measured_get("/api/rotas/motorista/atual", driver)
    report, report_queries = measured_get("/api/relatorios/entregas", admin_headers)

    assert len(routes) == 10
    assert current["id"] == detail["id"] == first_route_id
    assert len(current["entregas"]) == len(detail["entregas"]) == 15
    assert all(stop["cliente"] and stop["destino"] for stop in current["entregas"])
    assert report["entregas_por_organizacao"][0]["quantidade_total_pedidos"] == 15
    assert list_queries <= 5
    assert detail_queries <= 6
    assert driver_queries <= 6
    assert report_queries <= 4
    assert client.get("/api/rotas", headers=other_manager).json() == []
    assert client.get(f"/api/rotas/{first_route_id}", headers=other_manager).status_code == 403
    assert client.get("/api/relatorios/entregas", headers=other_manager).json()["entregas_por_organizacao"] == []
