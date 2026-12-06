#frontend-flet/app/application.py
from datetime import datetime, timezone
from pathlib import Path

import asyncio
import json
import threading
import time

import flet as ft

try:
    import websockets
except Exception:  # pragma: no cover - optional dependency during import
    websockets = None

from .administration_views import AdministrationViews
from .api_client import ApiClient, ApiError
from .config import API_BASE_URL, build_tracking_ws_url
from .dashboard_utils import DASHBOARD_INDICATORS, DashboardRefreshController, get_dashboard_indicator_values
from .driver_location_tracking import DriverLocationTracking
from .driver_views import DriverViews
from .geolocation_provider import GeolocationPermissionDenied, GeolocationProvider, GeolocationServiceUnavailable
from .map_view import MapTilesNotConfigured, MapView
from .operations_views import OperationsViews
from .tracking_client import build_marker, update_vehicle_state


TRACKING_STALE_AFTER_SECONDS = 45
APP_LOGO_PATH = Path(__file__).resolve().parent.parent / "imagens" / "Logo ROTA INTELIGENTE_transparente.png"


class DeliveryApp(DriverViews, OperationsViews, AdministrationViews):
    def __init__(self, page: ft.Page):
        self.page = page
        self.api = ApiClient()
        self.geolocation_provider = GeolocationProvider()
        self.driver_location_tracking = DriverLocationTracking(
            self.geolocation_provider.get_position,
            self.api.publish_route_position,
            interval=15.0,
            on_error=self._handle_driver_tracking_error,
        )
        self.gps_tracking_state = "inativo"
        self.user = None
        self.websocket_client = None
        self._tracking_thread = None
        self._tracking_loop = None
        self._tracking_stop_event = None
        self.websocket_state = "desconectado"
        self.vehicle_states = {}
        self.connection_indicator = None
        self.dashboard_data = {}
        self.dashboard_active = False
        self.delivery_management_selection = {
            "pedido_ids": [],
            "pontos_coleta_ids": [],
            "ponto_coleta_id": None,
        }
        self.generated_route = None
        self.selected_route_id = None
        self.selected_marker_id = None
        self.selected_route_status_filter = ""
        self.dashboard_map_view = None
        self.dashboard_initialized = False
        self.dashboard_screen_visible = False
        self.dashboard_metric_texts = []
        self._dashboard_lock = threading.Lock()
        self._dashboard_context = object()
        self.dashboard_refresh_controller = DashboardRefreshController(callback=self._refresh_dashboard, interval=5.0)
        self.content = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            alignment=ft.MainAxisAlignment.START,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )

    def start(self):
        self.page.title = "Rota Inteligente"
        self.page.theme_mode = ft.ThemeMode.LIGHT
        self.page.theme = ft.Theme(color_scheme_seed=ft.Colors.BLUE_900)
        self.page.bgcolor = ft.Colors.BLUE_GREY_50
        self.page.padding = 0
        self.show_login()

    def _refresh_dashboard(self, context=None):
        with self._dashboard_lock:
            context = self._dashboard_context if context is None else context
            if context is not self._dashboard_context or not self.dashboard_active or self.user is None:
                return
            if self._remove_stale_vehicle_states():
                self._refresh_map_markers()
            if self.user.get("perfil") == "MOTORISTA":
                return
        try:
            data = self.api.request("GET", "/relatorios/dashboard")
        except ApiError:
            return
        with self._dashboard_lock:
            if context is not self._dashboard_context:
                return
            self.dashboard_data = data
            if (
                self.content.controls
                and getattr(self, "dashboard_active", False)
                and getattr(self, "dashboard_screen_visible", False)
                and getattr(self, "dashboard_initialized", False)
            ):
                self._update_dashboard_controls(data)

    def _remove_stale_vehicle_states(self, now=None):
        current_time = now or datetime.now(timezone.utc)
        active_states = {}
        removed = False
        for vehicle_id, state in getattr(self, "vehicle_states", {}).items():
            timestamp = state.get("timestamp")
            try:
                parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                is_stale = (current_time - parsed).total_seconds() > TRACKING_STALE_AFTER_SECONDS
            except (AttributeError, TypeError, ValueError, OverflowError):
                is_stale = False
            if is_stale:
                removed = True
                continue
            active_states[vehicle_id] = state
        if removed:
            self.vehicle_states = active_states
        return removed

    def _set_dashboard_navigation(self, active, *, clear_cache=False):
        with self._dashboard_lock:
            self.dashboard_refresh_controller.stop()
            self._dashboard_context = object()
            self.dashboard_active = self.dashboard_screen_visible = active
            if clear_cache:
                self.dashboard_data = {}
                self.dashboard_initialized = False
            return self._dashboard_context

    def _open_dashboard(self):
        context = self._set_dashboard_navigation(True)
        self.dashboard_view(context)
        with self._dashboard_lock:
            if context is self._dashboard_context:
                self.dashboard_refresh_controller.start(
                    callback=lambda: self._refresh_dashboard(context), delay_first=True,
                )

    def _set_connection_state(self, state: str):
        self.websocket_state = state
        if getattr(self, "user", None) is not None and self.user.get("perfil") == "MOTORISTA":
            return
        if self.connection_indicator is not None:
            self.connection_indicator.content = ft.Text(
                {
                    "conectado": "● Conectado",
                    "reconectando": "● Reconectando",
                    "desconectado": "● Desconectado",
                }[state],
                color={
                    "conectado": ft.Colors.GREEN,
                    "reconectando": ft.Colors.ORANGE,
                    "desconectado": ft.Colors.RED,
                }[state],
            )
            try:
                self.page.update()
            except Exception:
                pass

    def _connection_indicator_text(self):
        if getattr(self, "user", None) is not None and self.user.get("perfil") == "MOTORISTA":
            return ft.Text(
                self._gps_status_label(self.gps_tracking_state),
                color=ft.Colors.GREEN if self.gps_tracking_state == "gps_ativo" else ft.Colors.RED,
            )
        return ft.Text("● Desconectado", color=ft.Colors.RED)

    def _refresh_map_markers(self):
        if not getattr(self, "map_control", None):
            return
        markers = [build_marker(state) for state in self.vehicle_states.values() if state.get("latitude") is not None and state.get("longitude") is not None]
        try:
            if hasattr(self.map_control, "set_markers"):
                self.map_control.set_markers(markers)
        except Exception:
            pass

    def _ensure_dashboard_map(self, markers):
        if self.dashboard_map_view is None:
            self.dashboard_map_view = MapView(
                markers=markers,
                height=320,
                width=None,
                on_marker_click=self._select_route_marker,
                selected_marker_id=getattr(self, "selected_marker_id", None),
                title="Motoristas em atividade",
            )
            try:
                self.map_control = self.dashboard_map_view.build()
            except MapTilesNotConfigured:
                self.map_control = self.dashboard_map_view.tile_notice
        else:
            self.dashboard_map_view.set_markers(markers)
        return self.map_control

    def _select_route_marker(self, marker):
        self._set_dashboard_navigation(False)
        self.selected_marker_id = str(marker.get("id"))
        self.selected_route_id = str(marker.get("route_id")) if marker.get("route_id") is not None else None
        self.selected_route_status_filter = ""
        self.routes_view(status_filter="")

    def _clear_route_selection(self):
        self._set_dashboard_navigation(False)
        self.selected_marker_id = None
        self.selected_route_id = None
        self.selected_route_status_filter = ""
        self.routes_view(status_filter="")

    def _connect_tracking_socket(self):
        tracking_available = self._tracking_connection_available()
        websockets_available = websockets is not None
        user_present = bool(self.user)
        profile = self.user.get("perfil") if self.user else None
        token_present = bool(self.api.token)
        print(
            f"[ADMIN_WS] PRECHECK tracking_available={tracking_available} "
            f"websockets_available={websockets_available} user_present={user_present} "
            f"perfil={profile} token_present={token_present}"
        )
        ws_url = build_tracking_ws_url()
        print(
            f"[ADMIN_WS] CONNECT_REQUESTED perfil={profile} "
            f"API_BASE_URL={API_BASE_URL} URL={ws_url} token_present={token_present}"
        )
        if (
            not tracking_available
            or websockets is None
            or not self.user
            or profile == "MOTORISTA"
            or not token_present
        ):
            return

        def runner():
            print("[ADMIN_WS] THREAD_STARTED")
            self._set_connection_state("reconectando")
            while self.user is not None:
                try:
                    print(f"[ADMIN_WS] CONNECT_ATTEMPT URL={ws_url}")
                    async def _listen():
                        try:
                            async with websockets.connect(
                                ws_url,
                                additional_headers={"Authorization": f"Bearer {self.api.token}"},
                            ) as ws:
                                self.websocket_client = ws
                                self._tracking_loop = asyncio.get_running_loop()
                                self._tracking_stop_event = asyncio.Event()
                                print("[ADMIN_WS] CONNECTED")
                                self._set_connection_state("conectado")
                                async def consume_messages():
                                    async for raw_message in ws:
                                        if not raw_message:
                                            break
                                        try:
                                            data = json.loads(raw_message)
                                        except Exception:
                                            print("[TRACKING_ADMIN] mensagem ignorada motivo=json inválido")
                                            continue
                                        message_type = data.get("type") if isinstance(data, dict) else None
                                        print(
                                            f"[ADMIN_WS] MESSAGE_RECEIVED tamanho={len(raw_message)} "
                                            f"type={message_type}"
                                        )
                                        print("[ADMIN_WS] DISPATCH_TO_TRACKING_CLIENT")
                                        self.vehicle_states = update_vehicle_state(self.vehicle_states, data)
                                        self._refresh_map_markers()

                                consume_task = asyncio.create_task(consume_messages())
                                stop_task = asyncio.create_task(self._tracking_stop_event.wait())
                                done, pending = await asyncio.wait(
                                    {consume_task, stop_task},
                                    return_when=asyncio.FIRST_COMPLETED,
                                )
                                for task in pending:
                                    task.cancel()
                                await asyncio.gather(*pending, return_exceptions=True)
                                for task in done:
                                    if task is consume_task:
                                        task.result()
                                self._tracking_stop_event = None
                                self._tracking_loop = None
                                self.websocket_client = None
                        finally:
                            print("[ADMIN_WS] CONNECTION_CLOSED")

                    asyncio.run(_listen())
                except Exception as exc:
                    print(
                        f"[ADMIN_WS] CONNECT_FAILED exception_type={type(exc).__name__} "
                        f"exception_message={exc}"
                    )
                    self.websocket_client = None
                    self._tracking_loop = None
                    self._tracking_stop_event = None
                    if self.user is not None:
                        self._set_connection_state("reconectando")
                        print("[ADMIN_WS] RETRY delay=3")
                        time.sleep(3)
                    else:
                        break
            self.websocket_client = None
            if self.user is None:
                self._set_connection_state("desconectado")

        thread = threading.Thread(target=runner, daemon=True)
        self._tracking_thread = thread
        thread.start()

    def _tracking_connection_available(self):
        return self._tracking_thread is None or not self._tracking_thread.is_alive()

    def _disconnect_tracking_socket(self):
        self.user = None
        if self._tracking_stop_event is not None and self._tracking_loop is not None:
            self._tracking_loop.call_soon_threadsafe(self._tracking_stop_event.set)
        self._set_connection_state("desconectado")

    def _sync_driver_tracking(self, route):
        if not self.user or self.user.get("perfil") != "MOTORISTA":
            return
        if not route or route.get("status") != "EM_EXECUCAO":
            self.driver_location_tracking.stop()
            self._set_gps_tracking_state("inativo")
            return
        vehicle = route.get("veiculo") or {}
        vehicle_id = route.get("veiculo_id") or vehicle.get("id")
        try:
            self.driver_location_tracking.start(route.get("id"), route.get("status"), vehicle_id)
            self._set_gps_tracking_state("gps_ativo")
        except GeolocationPermissionDenied:
            self._set_gps_tracking_state("aguardando_permissao")
        except GeolocationServiceUnavailable:
            self._set_gps_tracking_state("localizacao_indisponivel")
        except ValueError:
            self._set_gps_tracking_state("inativo")

    def _stop_driver_tracking(self):
        if getattr(self, "driver_location_tracking", None) is not None:
            self.driver_location_tracking.stop()
        self._set_gps_tracking_state("inativo")

    def _handle_driver_tracking_error(self, error):
        if isinstance(error, GeolocationPermissionDenied):
            self._set_gps_tracking_state("aguardando_permissao")
        elif isinstance(error, GeolocationServiceUnavailable):
            self._set_gps_tracking_state("localizacao_indisponivel")
        else:
            self._set_gps_tracking_state("erro_temporario")

    def _set_gps_tracking_state(self, state):
        self.gps_tracking_state = state
        if (
            getattr(self, "user", None) is not None
            and self.user.get("perfil") == "MOTORISTA"
            and getattr(self, "connection_indicator", None) is not None
        ):
            self.connection_indicator.content = self._connection_indicator_text()
        status_text = getattr(self, "gps_status_text", None)
        if status_text is not None:
            status_text.value = self._gps_status_label(state)
            try:
                status_text.update()
            except AssertionError:
                pass

    @staticmethod
    def _gps_status_label(state):
        return {
            "gps_ativo": "GPS ativo",
            "aguardando_permissao": "Aguardando permissão de localização",
            "localizacao_indisponivel": "Localização indisponível",
            "erro_temporario": "Erro temporário no envio da localização",
            "inativo": "GPS inativo",
        }.get(state, "GPS inativo")

    def notify(self, message: str, error=False):
        color = ft.Colors.RED_700 if error else ft.Colors.GREEN_700

        if error:
            def _close(_):
                try:
                    self.page.close(dialog)
                    self.page.update()
                except Exception:
                    try:
                        dialog.open = False
                        self.page.update()
                    except Exception:
                        pass

            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Erro"),
                content=ft.Text(message),
                actions=[ft.TextButton("OK", on_click=_close)],
                actions_alignment=ft.MainAxisAlignment.END,
            )
            try:
                self.page.dialog = dialog
                self.page.open(dialog)
                self.page.update()
            except Exception:
                try:
                    self.page.dialog = dialog
                    dialog.open = True
                    self.page.update()
                except Exception:
                    pass
            return

        def _close(_):
            try:
                snack.open = False
                self.page.update()
            except Exception:
                pass

        # duração maior para testes e visibilidade
        snack = ft.SnackBar(content=ft.Text(message), bgcolor=color,
                             action=ft.TextButton("Fechar", on_click=_close), duration=5000)

        # Compatibilidade com diferentes versões do Flet
        try:
            if hasattr(self.page, "show_snack_bar"):
                # API mais nova
                self.page.show_snack_bar(snack)
                try:
                    self.page.update()
                except Exception:
                    pass
            else:
                # fallback: atribui à propriedade e abre
                self.page.snack_bar = snack
                snack.open = True
                self.page.update()
        except Exception:
            # última tentativa silenciosa
            try:
                self.page.snack_bar = snack
                snack.open = True
                self.page.update()
            except Exception:
                pass

    def show_login(self):
        email = ft.TextField(
            label="E-mail",
            prefix_icon=ft.Icons.EMAIL,
            keyboard_type=ft.KeyboardType.EMAIL,
            on_submit=lambda _: password.focus(),
        )
        password = ft.TextField(
            label="Senha", password=True, can_reveal_password=True,
            prefix_icon=ft.Icons.LOCK,
            on_submit=lambda event: submit(event),
        )

        def submit(_):
            if submit_button.disabled:
                return
            submit_button.disabled = True
            progress.visible = True
            self.page.update()
            try:
                self.user = self.api.login((email.value or "").strip(), password.value or "")
            except ApiError as exc:
                submit_button.disabled = False
                progress.visible = False
                self.page.update()
                self.notify(str(exc), True)
            else:
                self.show_shell()

        submit_button = ft.FilledButton("Entrar", icon=ft.Icons.LOGIN, on_click=submit, height=48)
        progress = ft.Column([
            ft.ProgressBar(),
            ft.Text("Conectando ao servidor… A primeira conexão pode levar alguns segundos.", size=12),
        ], spacing=6, visible=False)

        logo_control = (
            ft.Image(
                src=str(APP_LOGO_PATH),
                width=110,
                height=110,
                fit=ft.ImageFit.CONTAIN,
            )
            if APP_LOGO_PATH.exists()
            else ft.Icon(ft.Icons.LOCAL_SHIPPING, size=70, color=ft.Colors.INDIGO)
        )

        self.page.clean()
        self.page.add(
            ft.Container(
                ft.Column(
                    [
                        ft.Container(
                            ft.Column(
                                [
                                    logo_control,
                                    ft.Text("Acesse sua operação", size=20, weight=ft.FontWeight.BOLD,
                                            text_align=ft.TextAlign.CENTER),
                                    email, password,
                                    submit_button, progress,
                                ],
                                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                                spacing=18,
                            ),
                            width=420,
                            margin=12,
                            padding=24,
                            border_radius=20,
                            bgcolor=ft.Colors.WHITE,
                            shadow=ft.BoxShadow(blur_radius=25, color=ft.Colors.BLACK12),
                        ),
                    ],
                    tight=True, scroll=ft.ScrollMode.AUTO,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                expand=True,
                alignment=ft.alignment.center,
            )
        )
        self.page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.page.vertical_alignment = ft.MainAxisAlignment.CENTER
        self.page.update()

    def _toggle_navigation_rail(self):
        self.navigation_rail.visible = not self.navigation_rail.visible
        self.navigation_rail_divider.visible = self.navigation_rail.visible
        self.page.update()

    def show_shell(self):
        driver = self.user["perfil"] == "MOTORISTA"
        admin_user = self.user["perfil"] == "ADMIN"
        
        # Sidebar diferenciada por perfil
        if driver:
            # MOTORISTA: Dashboard, Minhas Rotas, Perfil
            destinations = [
                ft.NavigationRailDestination(icon=ft.Icons.DASHBOARD, label="Dashboard"),
                ft.NavigationRailDestination(icon=ft.Icons.TRIP_ORIGIN, label="Minhas Rotas"),
                ft.NavigationRailDestination(icon=ft.Icons.PERSON, label="Perfil"),
            ]
        else:
            # ADMIN/GESTOR: Dashboard, Gestão de Entregas, Rotas, Pedidos, Clientes, etc
            destinations = [
                ft.NavigationRailDestination(icon=ft.Icons.DASHBOARD, label="Dashboard"),
                ft.NavigationRailDestination(icon=ft.Icons.LOCAL_SHIPPING, label="Gestão de Entregas"),
                ft.NavigationRailDestination(icon=ft.Icons.TRIP_ORIGIN, label="Rotas"),
            ]
            destinations += [
                ft.NavigationRailDestination(icon=ft.Icons.RECEIPT_LONG, label="Pedidos"),
                ft.NavigationRailDestination(icon=ft.Icons.PEOPLE, label="Clientes"),
                ft.NavigationRailDestination(icon=ft.Icons.INVENTORY_2, label="Produtos"),
                ft.NavigationRailDestination(icon=ft.Icons.DIRECTIONS_CAR, label="Veículos"),
            ]
            if admin_user:
                destinations += [
                    ft.NavigationRailDestination(icon=ft.Icons.DOMAIN, label="Organizações"),
                ]
            destinations += [
                ft.NavigationRailDestination(icon=ft.Icons.BAR_CHART, label="Relatórios"),
                ft.NavigationRailDestination(icon=ft.Icons.MANAGE_ACCOUNTS, label="Usuários"),
            ]

        def navigate(event):
            selected_index = event.control.selected_index

            # Ações diferenciadas por perfil
            if driver:
                # MOTORISTA: Dashboard, Minhas Rotas, Perfil
                actions = [self._open_dashboard, self.minhas_rotas_view, self.profile_view]
            else:
                # ADMIN/GESTOR
                actions = [self._open_dashboard, self.delivery_management_view, self.routes_view]
                actions += [
                    self.orders_view,
                    self.clients_view,
                    self.products_view,
                    self.vehicles_view,
                ]
                if admin_user:
                    actions += [self.organizations_view]
                actions += [
                    self.reports_view,
                    self.users_view,
                ]
            
            if selected_index < len(actions):
                if selected_index != 0:
                    self._set_dashboard_navigation(False)
                actions[selected_index]()
            else:
                self.notify("Tela não disponível na navegação atual.", True)

        viewport_width = getattr(self.page, "width", None)
        expanded_menu = not driver and isinstance(viewport_width, (int, float)) and viewport_width >= 1100
        rail = ft.NavigationRail(
            selected_index=0,
            extended=expanded_menu,
            label_type=ft.NavigationRailLabelType.NONE if expanded_menu else ft.NavigationRailLabelType.SELECTED,
            destinations=destinations,
            on_change=navigate,
            visible=not driver,
        )
        self.navigation_rail = rail
        self.navigation_rail_divider = ft.VerticalDivider(width=1, visible=not driver)
        self.page.clean()
        self.page.navigation_bar = ft.NavigationBar(
            selected_index=0,
            destinations=[
                ft.NavigationBarDestination(icon=item.icon, label=item.label)
                for item in destinations
            ],
            on_change=navigate,
        ) if driver else None
        self.page.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        self.page.vertical_alignment = ft.MainAxisAlignment.START
        self.connection_indicator = ft.Container(
            content=self._connection_indicator_text(),
            padding=12,
        )
        self.page.appbar = ft.AppBar(
            leading=None if driver else ft.IconButton(
                ft.Icons.MENU, tooltip="Mostrar ou ocultar menu", on_click=lambda _: self._toggle_navigation_rail()
            ),
            title=ft.Image(
                    src=str(APP_LOGO_PATH),
                    width=100,
                    height=30,
                    fit=ft.ImageFit.CONTAIN,
            ),
            actions=[
                *([] if driver else [
                    self.connection_indicator,
                    ft.Container(ft.Text(
                        f'{self.user["nome"]} · {self.user["perfil"]}', max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                    ), padding=12, width=220),
                ]),
                ft.IconButton(ft.Icons.LOGOUT, tooltip="Sair", on_click=lambda _: self.logout()),
            ],
        )
        self._connect_tracking_socket()
        if driver and self.geolocation_provider.control not in self.page.overlay:
            self.page.overlay.append(self.geolocation_provider.control)
        self.page.on_disconnect = lambda _: self._stop_driver_tracking()
        self.page.add(ft.Row(
            [rail, self.navigation_rail_divider, self.content],
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
        ))
        self._open_dashboard()

    def logout(self):
        self._set_dashboard_navigation(False, clear_cache=True)
        self._stop_driver_tracking()
        self.api.token = None
        self.user = None
        self.delivery_management_selection["pedido_ids"] = []
        self.generated_route = None
        self._disconnect_tracking_socket()
        self.page.appbar = None
        self.page.navigation_bar = None
        self.show_login()

    def heading(self, title, subtitle=""):
        return ft.Column([
            ft.Text(title, size=26, weight=ft.FontWeight.BOLD),
            *([ft.Text(subtitle, color=ft.Colors.GREY_700)] if subtitle else []),
        ], spacing=4)

    def header_bar(self, title, subtitle="", actions=None):
        heading = self.heading(title, subtitle)
        if not actions:
            return ft.Container(heading, padding=16)
        heading.col = {"xs": 12, "md": 7}
        return ft.Container(ft.ResponsiveRow([
            heading,
            ft.Row(actions, col={"xs": 12, "md": 5}, wrap=True),
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER, run_spacing=8), padding=16)

    def filter_bar(self, *controls):
        return ft.Container(ft.Row(list(controls), wrap=True, spacing=8, run_spacing=8),
                            padding=ft.padding.symmetric(horizontal=16, vertical=8))

    def listing_panel(self, rows, empty_message):
        entries = []
        for row in rows:
            if entries:
                entries.append(ft.Divider(height=1, color=ft.Colors.BLUE_GREY_100))
            entries.append(row)
        return ft.Container(
            ft.Column(entries or [ft.Text(empty_message)], spacing=0),
            margin=ft.margin.symmetric(horizontal=16, vertical=8),
            padding=12, border_radius=12, bgcolor=ft.Colors.WHITE,
        )

    @staticmethod
    def status_label(value):
        labels = {
            "NAO_ENTREGUE": "Não entregue",
            "EM_EXECUCAO": "Em execução",
            "EM_MANUTENCAO": "Em manutenção",
            "MANUTENCAO": "Manutenção",
            "DISPONIVEL": "Disponível",
            "OTIMIZANDO": "Em planejamento",
            "BAIXA": "Baixa",
            "MEDIA": "Média",
        }
        return labels.get(value, value.replace("_", " ").capitalize()) if value else "—"

    def _update_dashboard_controls(self, data):
        values = get_dashboard_indicator_values(data)
        for key, control in getattr(self, "dashboard_metric_texts", []):
            control.value = str(values.get(key, 0))
        self._refresh_map_markers()
        self.page.update()

    def _dashboard_monitor(self):
        dashboard_markers = []
        for state in self.vehicle_states.values():
            lat = state.get("latitude")
            lng = state.get("longitude")
            if lat is None or lng is None:
                continue
            label = state.get("title") or f"Motorista {state.get('vehicle_id')}"
            route_id = state.get("route_id")
            dashboard_markers.append({
                "id": state.get("id"),
                "lat": lat,
                "lng": lng,
                "title": label,
                "label": f"Rota #{route_id}" if route_id else label,
                "route_id": route_id,
            })
        map_control = self._ensure_dashboard_map(dashboard_markers)
        return ft.Container(
            ft.Column([
                ft.Text("Monitoramento de motoristas", weight=ft.FontWeight.BOLD),
                ft.Text("Clique em um marcador para abrir a tela de Rotas e selecionar o motorista."),
                ft.Divider(height=10),
                *([self.dashboard_map_view.tile_notice]
                  if map_control is not self.dashboard_map_view.tile_notice else []),
                map_control,
            ], horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            padding=20,
            border_radius=14,
            bgcolor=ft.Colors.WHITE,
            shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
        )

    def dashboard_view(self, context=None):
        with self._dashboard_lock:
            context = self._dashboard_context if context is None else context
            if context is not self._dashboard_context or self.user is None:
                return
            is_driver = self.user["perfil"] == "MOTORISTA"
            data = self.dashboard_data
        if is_driver:
            self.driver_dashboard_view(context)
            return
        error = None
        try:
            if not data:
                data = self.api.request("GET", "/relatorios/dashboard")
        except ApiError as exc:
            error = exc
        with self._dashboard_lock:
            if context is self._dashboard_context:
                self._render_dashboard(data, error, context)

    def _render_dashboard(self, data, error, context):
        try:
            if error is not None:
                raise error
            self.dashboard_data = data
            indicator_values = get_dashboard_indicator_values(data)
            cards = []
            self.dashboard_metric_texts = []
            for (label, key), icon in zip(DASHBOARD_INDICATORS, [
                ft.Icons.CALENDAR_TODAY,
                ft.Icons.CHECK_CIRCLE,
                ft.Icons.ROUTE,
                ft.Icons.WARNING,
                ft.Icons.DIRECTIONS_RUN,
                ft.Icons.DIRECTIONS_CAR,
                ft.Icons.PERSON,
            ]):
                metric_text = ft.Text(str(indicator_values.get(key, 0)), size=28, weight=ft.FontWeight.BOLD)
                self.dashboard_metric_texts.append((key, metric_text))
                cards.append(ft.Container(
                    ft.Column([
                        ft.Icon(icon, color=ft.Colors.INDIGO),
                        metric_text,
                        ft.Text(label),
                    ]),
                    padding=18, width=220, border_radius=14, bgcolor=ft.Colors.INDIGO_50,
                ))

            def build_bar_item(label, value, max_value):
                width = 240 if max_value > 0 else 50
                bar_width = int((value / max_value) * width) if max_value > 0 else 0
                return ft.Column([
                    ft.Row([
                        ft.Text(label, size=12),
                        ft.Text(str(value), size=12, weight=ft.FontWeight.BOLD),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Container(
                        width=width,
                        height=2,
                        bgcolor=ft.Colors.GREY_200,
                        border_radius=999,
                        alignment=ft.alignment.center_left,
                        content=ft.Container(
                            width=bar_width,
                            height=2,
                            bgcolor=ft.Colors.INDIGO,
                            border_radius=999,
                        ),
                    ),
                ], tight=True)

            status_items = data.get("entregas_por_status", [])
            max_status = max((item["quantidade"] for item in status_items), default=1)
            status_chart = ft.Column(
                [ft.Text("Entregas por status", weight=ft.FontWeight.BOLD)] +
                [build_bar_item(item["status"].replace("_", " ").title(), item["quantidade"], max_status)
                 for item in status_items],
                spacing=10,
            )

            driver_items = data.get("entregas_por_motorista", [])[:5]
            max_driver = max((item["quantidade"] for item in driver_items), default=1)
            driver_chart = ft.Column(
                [ft.Text("Entregas por motorista", weight=ft.FontWeight.BOLD)] +
                [build_bar_item(item["nome"], item["quantidade"], max_driver) for item in driver_items],
                spacing=10,
            )

            vehicle_items = data.get("entregas_por_veiculo", [])[:5]
            max_vehicle = max((item["quantidade"] for item in vehicle_items), default=1)
            vehicle_chart = ft.Column(
                [ft.Text("Entregas por veículo", weight=ft.FontWeight.BOLD)] +
                [build_bar_item(item["nome"], item["quantidade"], max_vehicle) for item in vehicle_items],
                spacing=10,
            )

            evolution_items = data.get("evolucao_diaria_entregas", [])
            max_evolution = max((item["quantidade"] for item in evolution_items), default=1)
            evolution_chart = ft.Column(
                [ft.Text("Evolução diária das entregas", weight=ft.FontWeight.BOLD)] +
                [build_bar_item(item["data"], item["quantidade"], max_evolution) for item in evolution_items],
                spacing=10,
            )

            latest_deliveries = [
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.LOCAL_SHIPPING),
                    title=ft.Text(f'Entrega #{item["id"]} · Pedido #{item["pedido_id"]}'),
                    subtitle=ft.Text(f'{item["status"].replace("_", " ")} · {item.get("data_entrega") or item.get("previsao_entrega") or "-"}'),
                )
                for item in data.get("ultimas_entregas", [])
            ]

            next_routes = [
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.TRIP_ORIGIN),
                    title=ft.Text(f'Rota #{item["id"]} · {item["nome"]}'),
                    subtitle=ft.Text(f'{item["status"].replace("_", " ")} · {item.get("data_planejada") or "-"}'),
                )
                for item in data.get("proximas_rotas", [])
            ]

            def graph_panel(chart):
                return ft.Container(
                    ft.Column([chart], scroll=ft.ScrollMode.AUTO, spacing=8),
                    width=360,
                    height=180,
                    padding=12,
                    border_radius=14,
                    bgcolor=ft.Colors.WHITE,
                    shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
                )

            self.content.controls = [
                self.header_bar("Dashboard", "Indicadores e monitoramento operacional"),
                ft.Container(ft.Row(cards, wrap=True, spacing=12), padding=20),
                ft.Container(ft.Row([
                    graph_panel(status_chart),
                    graph_panel(driver_chart),
                ], wrap=True, spacing=12), padding=20),
                ft.Container(ft.Row([
                    graph_panel(vehicle_chart),
                    graph_panel(evolution_chart),
                ], wrap=True, spacing=12), padding=20),
                self._dashboard_monitor(),
                ft.Container(ft.Row([
                    ft.Container(ft.Column([ft.Text("Últimas entregas", weight=ft.FontWeight.BOLD)] + (latest_deliveries or [ft.Text("Nenhuma entrega encontrada.")]), tight=True), width=360, height=180, padding=12, border_radius=14, bgcolor=ft.Colors.WHITE, shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12)),
                    ft.Container(ft.Column([ft.Text("Próximas rotas", weight=ft.FontWeight.BOLD)] + (next_routes or [ft.Text("Nenhuma rota agendada.")]), tight=True), width=360, height=180, padding=12, border_radius=14, bgcolor=ft.Colors.WHITE, shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12)),
                ], wrap=True, spacing=12), padding=20),
            ]
            self.dashboard_initialized = True
            self.page.update()
            self.dashboard_screen_visible = True
        except ApiError as exc:
            self.dashboard_initialized = False
            self.dashboard_metric_texts = []
            self.content.controls = [
                self.header_bar("Dashboard", "Indicadores e monitoramento operacional"),
                ft.Container(ft.Column([
                    ft.Text("Indicadores indisponíveis", weight=ft.FontWeight.BOLD),
                    ft.Text(str(exc)),
                    ft.OutlinedButton("Tentar novamente", icon=ft.Icons.REFRESH,
                                      on_click=lambda _: self.dashboard_view(context)),
                ]), padding=16, border_radius=14, bgcolor=ft.Colors.WHITE),
                self._dashboard_monitor(),
            ]
            self.dashboard_screen_visible = True
            self.page.update()

    # ===================================================================
    # Phase 2: Driver Dashboard
    # ===================================================================

    @staticmethod
    def _format_iso_datetime(value):
        if value is None or value == "":
            return "--"
        if not isinstance(value, str):
            return str(value)
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%d/%m/%Y %H:%M")
        except (TypeError, ValueError):
            return value

    @staticmethod
    def _route_distance_display(route):
        value = route.get("distancia_real")
        if value is None or float(value or 0) <= 0:
            value = route.get("distancia_prevista")
        if value is None or float(value or 0) <= 0:
            return "--"
        return f"{float(value):.2f}".replace(".", ",") + " km"

    @staticmethod
    def _route_duration_display(route):
        value = route.get("duracao_real")
        if value is None or float(value or 0) <= 0:
            value = route.get("duracao_prevista")
        if value is None or float(value or 0) <= 0:
            return "--"
        total_minutes = round(float(value) * 60)
        hours, minutes = divmod(total_minutes, 60)
        if hours:
            return f"{hours} h {minutes} min"
        return f"{minutes} min"

    def profile_view(self):
        """
        View exclusiva para MOTORISTA.
        Mostra dados pessoais do usuário logado.
        """
        user = self.user or {}
        
        profile_fields = [
            ("Nome", user.get("nome", "--")),
            ("Email", user.get("email", "--")),
            ("Telefone", user.get("telefone") or "--"),
            ("Perfil", user.get("perfil", "--")),
            ("Organização", (user.get("organizacao") or {}).get("nome") or "--"),
            ("Ativo", "Sim" if user.get("ativo") else "Não"),
        ]

        profile_items = []
        for label, value in profile_fields:
            profile_items.append(
                ft.Container(
                    content=ft.Column([
                        ft.Text(label, size=12, color=ft.Colors.GREY_700, weight=ft.FontWeight.BOLD),
                        ft.Text(value, size=14, selectable=True),
                    ], spacing=4),
                    padding=16,
                    border_radius=12,
                    bgcolor=ft.Colors.GREY_100,
                )
            )

        self.content.controls = [
            self.header_bar("Perfil", "Informações pessoais"),
            ft.Container(
                content=ft.Column(
                    [
                        ft.Container(
                            content=ft.Column([
                                ft.Icon(ft.Icons.PERSON, size=48, color=ft.Colors.INDIGO),
                                ft.Text(user.get("nome", "Motorista"), size=24, weight=ft.FontWeight.BOLD),
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
                            padding=20,
                            border_radius=16,
                            bgcolor=ft.Colors.INDIGO_50,
                        ),
                        ft.Text("Dados Pessoais", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.INDIGO),
                        ft.Column(profile_items, spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                        ft.Divider(),
                        ft.FilledButton(
                            "Sair",
                            icon=ft.Icons.LOGOUT,
                            on_click=lambda _: self.logout(),
                            bgcolor=ft.Colors.RED_700,
                        ),
                    ],
                    spacing=16,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
                padding=20,
            ),
        ]
        self.page.update()

    def close_dialog(self, dialog, update=True):
        self.page.close(dialog)
        if update:
            self.page.update()

    def open_dialog(self, dialog):
        if isinstance(dialog, ft.AlertDialog):
            dialog.inset_padding = ft.padding.symmetric(horizontal=16, vertical=16)
            dialog.actions_overflow_button_spacing = 8
            viewport_height = getattr(self.page, "height", None)
            if (
                isinstance(viewport_height, (int, float)) and viewport_height > 0
                and isinstance(dialog.content, ft.Column)
                and dialog.content.scroll is not None and dialog.content.height is not None
            ):
                dialog.content.height = min(dialog.content.height, max(100, viewport_height - 160))
        self.page.open(dialog)
        self.page.update()

    def show_error_dialog(self, message, title="Atenção"):
        dialog = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Text(message),
            actions=[ft.TextButton("Fechar", on_click=lambda _: self.close_dialog(dialog))],
        )
        self.open_dialog(dialog)

    def option(self, value, text=None):
        return ft.DropdownOption(key=str(value), text=text or str(value))

    def money(self, value):
        try:
            return float(str(value).replace(",", "."))
        except (TypeError, ValueError):
            return 0

    def only_digits(self, value):
        return "".join(char for char in str(value or "") if char.isdigit())

    def format_document(self, value):
        digits = self.only_digits(value)
        if len(digits) == 11:
            return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
        if len(digits) == 14:
            return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
        return value or ""

    def format_phone(self, value):
        digits = self.only_digits(value)
        if len(digits) == 10:
            return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
        if len(digits) == 11:
            return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
        return value or ""

    def format_zip_code(self, value):
        digits = self.only_digits(value)
        if len(digits) == 8:
            return f"{digits[:5]}-{digits[5:]}"
        return value or ""

    def page_controls(self, previous_action, next_action, can_previous=True, can_next=True):
        return ft.Row([
            ft.IconButton(ft.Icons.CHEVRON_LEFT, tooltip="Anterior", disabled=not can_previous, on_click=previous_action),
            ft.IconButton(ft.Icons.CHEVRON_RIGHT, tooltip="Próxima", disabled=not can_next, on_click=next_action),
        ], tight=True)

    def clear_errors(self, *fields):
        for field in fields:
            if hasattr(field, "error"):
                field.error = None
            if hasattr(field, "error_text"):
                field.error_text = None

    def set_error(self, field, message):
        if hasattr(field, "error"):
            field.error = message
        elif hasattr(field, "error_text"):
            field.error_text = message

    def require_text(self, field, message, min_length=1):
        if len((field.value or "").strip()) < min_length:
            self.set_error(field, message)
            return False
        return True

    def require_dropdown(self, field, message):
        if not field.value:
            self.set_error(field, message)
            return False
        return True

    def validate_email_field(self, field, required=True):
        value = (field.value or "").strip()
        if not value and not required:
            return True
        if "@" not in value or "." not in value.split("@")[-1]:
            self.set_error(field, "Informe um e-mail válido.")
            return False
        return True

    def validate_positive_number(self, field, message, allow_zero=True):
        try:
            value = float(str(field.value or "").replace(",", "."))
        except ValueError:
            self.set_error(field, message)
            return False
        if value < 0 or (not allow_zero and value == 0):
            self.set_error(field, message)
            return False
        return True
