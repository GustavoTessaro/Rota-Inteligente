import importlib.util
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "app" / "dashboard_utils.py"
SPEC = importlib.util.spec_from_file_location("frontend_dashboard_utils", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)

get_dashboard_indicator_values = MODULE.get_dashboard_indicator_values
DashboardRefreshController = MODULE.DashboardRefreshController


def test_get_dashboard_indicator_values_uses_live_dashboard_payload():
    data = {
        "entregas_hoje": 12,
        "entregas_concluidas": 8,
        "entregas_andamento": 4,
        "entregas_atrasadas": 2,
        "rotas_em_execucao": 3,
        "veiculos_disponiveis": 6,
        "motoristas_ativos": 5,
    }

    values = get_dashboard_indicator_values(data)

    assert values["entregas_hoje"] == 12
    assert values["entregas_andamento"] == 4
    assert values["entregas_atrasadas"] == 2
    assert values["rotas_em_execucao"] == 3
    assert values["veiculos_disponiveis"] == 6
    assert values["motoristas_ativos"] == 5


def test_dashboard_refresh_controller_does_not_run_concurrently():
    counter = {"value": 0}
    active = {"value": 0}

    def callback():
        active["value"] += 1
        if active["value"] > 1:
            counter["value"] += 1
        else:
            time.sleep(0.05)
        active["value"] -= 1

    controller = DashboardRefreshController(callback=callback, interval=0.01)
    controller.start()
    controller.refresh_once()
    controller.refresh_once()
    controller.stop()

    assert counter["value"] == 0


def test_dashboard_refresh_controller_recovers_from_callback_errors():
    calls = {"value": 0}

    def callback():
        calls["value"] += 1
        if calls["value"] == 1:
            raise RuntimeError("boom")

    controller = DashboardRefreshController(callback=callback, interval=0.01)
    controller.start()
    time.sleep(0.06)
    controller.stop()

    assert calls["value"] >= 2


def test_stopping_poll_does_not_wait_for_pending_request():
    from threading import Event

    entered, release, finished = Event(), Event(), Event()

    def callback():
        entered.set()
        release.wait(2)
        finished.set()

    controller = DashboardRefreshController(callback=callback)
    controller.start()
    try:
        assert entered.wait(2)
        start = time.perf_counter()
        controller.stop()
        assert time.perf_counter() - start < 0.2
        assert not finished.is_set()
    finally:
        controller.stop()
        release.set()
        assert finished.wait(2)


def test_dashboard_opens_with_only_one_request_before_poll_interval():
    from unittest.mock import MagicMock
    from app.application import DeliveryApp

    app = DeliveryApp(MagicMock())
    app.user = {"perfil": "ADMIN"}
    app.api = MagicMock()
    app.api.request.return_value = {"entregas_hoje": 3}
    try:
        app._open_dashboard()
        app.api.request.assert_called_once_with("GET", "/relatorios/dashboard")
        assert app.dashboard_data["entregas_hoje"] == 3
    finally:
        app._set_dashboard_navigation(False)


def test_inflight_dashboard_poll_cannot_update_a_different_view_or_session():
    from threading import Event, Thread
    from unittest.mock import MagicMock
    from app.application import DeliveryApp

    for logout in (False, True):
        entered, release = Event(), Event()
        app = DeliveryApp(MagicMock())
        app.user = {"perfil": "ADMIN"}
        app.dashboard_data = {"entregas_hoje": 1}
        app.dashboard_initialized = True
        context = app._set_dashboard_navigation(True)
        app._update_dashboard_controls = MagicMock()

        def request(*_):
            entered.set()
            assert release.wait(2)
            return {"entregas_hoje": 2}

        app.api = MagicMock()
        app.api.request.side_effect = request
        worker = Thread(target=app._refresh_dashboard, args=(context,))
        worker.start()
        try:
            assert entered.wait(2)
            if logout:
                app.logout()
                assert app.api.token is None
                app.user = {"perfil": "GESTOR", "id": 7}
                app._set_dashboard_navigation(True)
                assert app.dashboard_data == {}
            else:
                app._set_dashboard_navigation(False)
        finally:
            release.set()
            worker.join(2)
        assert not worker.is_alive()
        app._update_dashboard_controls.assert_not_called()
        assert app.dashboard_data == ({} if logout else {"entregas_hoje": 1})
