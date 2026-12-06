from __future__ import annotations

import threading
from typing import Any, Callable


DASHBOARD_INDICATORS = [
    ("Total de entregas hoje", "entregas_hoje"),
    ("Entregas concluídas", "entregas_concluidas"),
    ("Entregas em andamento", "entregas_andamento"),
    ("Entregas atrasadas", "entregas_atrasadas"),
    ("Rotas em execução", "rotas_em_execucao"),
    ("Veículos disponíveis", "veiculos_disponiveis"),
    ("Motoristas ativos", "motoristas_ativos"),
]


def get_dashboard_indicator_values(data: dict[str, Any]) -> dict[str, Any]:
    values = {}
    for _, key in DASHBOARD_INDICATORS:
        values[key] = data.get(key, 0)
    return values


class DashboardRefreshController:
    def __init__(self, callback: Callable[[], None], interval: float = 5.0):
        self.callback = callback
        self.interval = interval
        self._stop_event: threading.Event | None = None
        self._lock = threading.Lock()
        self._callback_lock = threading.Lock()

    def start(self, *, callback: Callable[[], None] | None = None, delay_first: bool = False) -> None:
        with self._lock:
            if self._stop_event is not None:
                return
            stop_event = threading.Event()
            self._stop_event = stop_event
            threading.Thread(
                target=self._run, args=(stop_event, callback or self.callback, delay_first), daemon=True,
            ).start()

    def stop(self) -> None:
        with self._lock:
            if self._stop_event is not None:
                self._stop_event.set()
                self._stop_event = None

    def refresh_once(self) -> None:
        self._invoke(self.callback)

    def _invoke(self, callback, stop_event=None) -> None:
        with self._callback_lock:
            if stop_event is not None and stop_event.is_set():
                return
            try:
                callback()
            except Exception:
                pass

    def _run(self, stop_event, callback, delay_first) -> None:
        if delay_first and stop_event.wait(self.interval):
            return
        while not stop_event.is_set():
            self._invoke(callback, stop_event)
            if stop_event.wait(self.interval):
                break
