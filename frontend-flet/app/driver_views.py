import math
from datetime import datetime
from urllib.parse import quote

import flet as ft
import flet_map as fmap

from .api_client import ApiError
from .map_view import MapView, maptiler_base_layers, tile_status_notice


TERMINAL_DELIVERY_STATUSES = {"ENTREGUE", "NAO_ENTREGUE", "CANCELADA"}


class DriverViews:
    """Driver dashboard, loading and route execution."""

    def driver_dashboard_view(self, context=None):
        """
        Dashboard exclusivo para motoristas.
        Exibe saudação, veículo, indicadores e próxima missão.

        Suporta estado vazio quando motorista não tem rota atribuída (404).
        """
        with self._dashboard_lock:
            context = self._dashboard_context if context is None else context
            if context is not self._dashboard_context:
                return
        try:
            daily_summary = self.api.request("GET", "/rotas/motorista/resumo-diario")
            current_route = None
            if daily_summary.get("rota_atual"):
                with self._dashboard_lock:
                    if context is not self._dashboard_context:
                        return
                current_route = self.api.request("GET", "/rotas/motorista/atual")
        except ApiError as exc:
            with self._dashboard_lock:
                if context is self._dashboard_context:
                    self.notify(str(exc), True)
            return

        with self._dashboard_lock:
            if context is not self._dashboard_context:
                return
            greeting_card = self._build_driver_greeting()
            vehicle_card = self._build_driver_vehicle_card(current_route, daily_summary)
            indicator_cards = self._build_driver_indicators(current_route, daily_summary)
            mission_card = self._build_driver_mission_card(current_route)

            # Atualizar view
            self.content.controls = [
                self.header_bar("Dashboard", "Sua operação de hoje"),
                greeting_card,
                vehicle_card,
                ft.Container(ft.ResponsiveRow(indicator_cards, spacing=12, run_spacing=12), padding=12),
                mission_card,
            ]
            self.page.update()

    def _get_greeting_time(self) -> tuple:
        """
        Retorna (saudação, período) baseado na hora atual.
        Ex: ("Bom dia", "⛅"), ("Boa tarde", "☀️"), ("Boa noite", "🌙")
        """
        hour = datetime.now().hour
        if hour < 12:
            return "Bom dia", "⛅"
        elif hour < 18:
            return "Boa tarde", "☀️"
        else:
            return "Boa noite", "🌙"

    def _build_driver_greeting(self) -> ft.Container:
        """
        Card de saudação com nome, data e emoticon de período.
        """
        greeting, emoji = self._get_greeting_time()
        today = datetime.now().strftime("%A, %d de %B de %Y")
        driver_name = self.user.get("nome", "Motorista")

        # Localizar nome do dia em português
        days_pt = {
            "Monday": "segunda-feira",
            "Tuesday": "terça-feira",
            "Wednesday": "quarta-feira",
            "Thursday": "quinta-feira",
            "Friday": "sexta-feira",
            "Saturday": "sábado",
            "Sunday": "domingo",
        }
        months_pt = {
            "January": "janeiro",
            "February": "fevereiro",
            "March": "março",
            "April": "abril",
            "May": "maio",
            "June": "junho",
            "July": "julho",
            "August": "agosto",
            "September": "setembro",
            "October": "outubro",
            "November": "novembro",
            "December": "dezembro",
        }
        now = datetime.now()
        day_name = days_pt.get(now.strftime("%A"), now.strftime("%A"))
        month_name = months_pt.get(now.strftime("%B"), now.strftime("%B"))
        today_pt = f"{day_name.capitalize()}, {now.day} de {month_name} de {now.year}"

        return ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Column([
                        ft.Text(f"{greeting}, {driver_name}!", size=24, weight=ft.FontWeight.BOLD),
                        ft.Text(today_pt, size=14, color=ft.Colors.GREY_700),
                    ], spacing=4),
                    ft.Text(emoji, size=32),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, vertical_alignment=ft.CrossAxisAlignment.START),
            ]),
            padding=20,
            border_radius=14,
            bgcolor=ft.Colors.INDIGO_50,
        )

    def _build_driver_vehicle_card(self, current_route, daily_summary=None) -> ft.Container:
        """
        Card com informações do veículo vinculado à rota ativa.
        Se não há rota ativa, mostra placeholder.
        """
        vehicle_info = "--"
        vehicle = current_route.get("veiculo") if current_route else None
        if not vehicle and daily_summary:
            vehicle = daily_summary.get("veiculo_atual")
        if vehicle:
            placa = vehicle.get("placa", "--")
            modelo = vehicle.get("modelo", "--")
            vehicle_info = f"{modelo} ({placa})"

        return ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.DIRECTIONS_CAR, size=28, color=ft.Colors.INDIGO),
                ft.Column([
                    ft.Text("Veículo", size=12, color=ft.Colors.GREY_700),
                    ft.Text(vehicle_info, size=14, weight=ft.FontWeight.BOLD),
                ], spacing=2),
            ], spacing=16, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=16,
            margin=ft.margin.symmetric(horizontal=20, vertical=10),
            border_radius=12,
            bgcolor=ft.Colors.WHITE,
            border=ft.border.all(1, ft.Colors.GREY_300),
        )

    @staticmethod
    def _format_dashboard_distance(value):
        if value is None or float(value) == 0:
            return "0 km"
        return f"{float(value):.1f}".replace(".", ",") + " km"

    @staticmethod
    def _format_dashboard_duration(value):
        total_minutes = int(value or 0)
        hours, minutes = divmod(total_minutes, 60)
        if hours:
            return f"{hours}h {minutes}min"
        return f"{minutes} min"

    def _build_driver_indicators(self, current_route, daily_summary=None) -> list:
        """
        Retorna lista com 4 cards de indicadores:
        1. Entregas concluídas hoje
        2. Entregas pendentes
        3. Distância prevista (da rota atual)
        4. Tempo previsto (da rota atual)

        Se dados não disponíveis, usa fallback "--".
        """
        indicators = [
            {"label": "Concluídas hoje", "value": "--", "icon": ft.Icons.CHECK_CIRCLE, "color": ft.Colors.GREEN},
            {"label": "Pendentes", "value": "--", "icon": ft.Icons.PENDING_ACTIONS, "color": ft.Colors.ORANGE},
            {"label": "Distância", "value": "--", "icon": ft.Icons.ROUTE, "color": ft.Colors.BLUE},
            {"label": "Tempo", "value": "--", "icon": ft.Icons.SCHEDULE, "color": ft.Colors.PURPLE},
        ]

        if daily_summary is not None:
            indicators[0]["value"] = str(daily_summary.get("entregas_concluidas_hoje", 0))
            indicators[1]["value"] = str(daily_summary.get("entregas_pendentes", 0))
            indicators[2]["value"] = self._format_dashboard_distance(daily_summary.get("distancia_hoje_km", 0))
            indicators[3]["value"] = self._format_dashboard_duration(daily_summary.get("tempo_em_rota_hoje_minutos", 0))
        elif current_route:
            # Distância e duração da rota atual
            distance = current_route.get("distancia_km")
            duration = current_route.get("duracao_minutos")

            if distance is not None:
                indicators[2]["value"] = f"{distance:.1f} km"
            if duration is not None:
                hours = duration // 60
                minutes = duration % 60
                if hours > 0:
                    indicators[3]["value"] = f"{hours}h {minutes}m"
                else:
                    indicators[3]["value"] = f"{minutes}m"

            # Contar entregas concluídas e pendentes
            entregas = current_route.get("entregas", [])
            if entregas:
                completed = sum(1 for e in entregas if e.get("status") == "ENTREGUE")
                pending = len(entregas) - completed
                indicators[0]["value"] = str(completed)
                indicators[1]["value"] = str(pending)

        # Montar cards
        cards = []
        for ind in indicators:
            card = ft.Container(
                content=ft.Column([
                    ft.Icon(ind["icon"], size=24, color=ind["color"]),
                    ft.Text(str(ind["value"]), size=20, weight=ft.FontWeight.BOLD),
                    ft.Text(ind["label"], size=12, color=ft.Colors.GREY_700),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=4),
                padding=16,
                col={"xs": 6, "md": 3},
                border_radius=12,
                bgcolor=ft.Colors.WHITE,
                border=ft.border.all(1, ft.Colors.GREY_300),
            )
            cards.append(card)

        return cards

    def _build_driver_mission_card(self, current_route) -> ft.Container:
        """
        Card principal "Próxima Missão" com dados da rota ativa.
        Contém botão "Iniciar Rota" com navegação placeholder para Phase 3.

        Estrutura pronta para receber em Phase 3:
        - Mapa da rota
        - Sequência de carregamento
        - Navegação turn-by-turn
        - Atualização de status
        """
        def handle_start_route(_):
            if not current_route:
                self.notify("Nenhuma rota ativa para iniciar.", True)
                return
            try:
                self._set_dashboard_navigation(False)
                self.driver_route_view(current_route.get("id"))
            except Exception as exc:
                self.notify("Não foi possível abrir a rota ativa.", True)

        if not current_route:
            # Rota não disponível - estado vazio
            mission_content = ft.Column([
                ft.Icon(ft.Icons.TRIP_ORIGIN, size=48, color=ft.Colors.GREY_400),
                ft.Text("Nenhuma rota atribuída no momento", size=16, weight=ft.FontWeight.BOLD),
                ft.Text("Sua rota será preparada em breve.", color=ft.Colors.GREY_700),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12)
        else:
            # Rota ativa disponível
            mission_label = "Iniciar Rota" if current_route.get("status") == "PRONTA" else "Continuar Rota"
            route_id = current_route.get("id", "--")
            route_name = current_route.get("nome", "--")
            status = current_route.get("status", "--").replace("_", " ")

            organization = current_route.get("organizacao") or current_route.get("origem") or {}
            org_name = organization.get("nome") if isinstance(organization, dict) else "Operação não informada"
            if not org_name:
                org_name = "Operação não informada"

            entregas = current_route.get("entregas", [])
            num_entregas = len(entregas)

            proxima_entrega_text = "Nenhuma entrega pendente"
            next_stop = None
            for entrega in entregas:
                if entrega.get("status") not in TERMINAL_DELIVERY_STATUSES:
                    next_stop = entrega
                    break

            if next_stop:
                destino = next_stop.get("destino") or {}
                next_address = (
                    destino.get("endereco_formatado")
                    or next_stop.get("endereco_destino_formatado")
                    or destino.get("logradouro")
                    or "Endereço não informado"
                )
                proxima_entrega_text = next_address

            # Distância e duração (previstos do backend)
            # Backend retorna: distancia_prevista (float em km), duracao_prevista (float em horas)
            distance = current_route.get("distancia_prevista", "--")
            duration = current_route.get("duracao_prevista", "--")
            if duration != "--":
                # Converter de horas (float) para formato "X h Y m"
                total_minutes = int(float(duration) * 60)
                hours = total_minutes // 60
                minutes = total_minutes % 60
                duration = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"
            else:
                duration = "--"

            # Formatar distância
            if distance != "--":
                distance = f"{float(distance):.2f}"
            else:
                distance = "--"

            mission_content = ft.Column([
                ft.Row([
                    ft.Column([
                        ft.Text("Operação", size=12, color=ft.Colors.GREY_700),
                        ft.Text(org_name, size=16, weight=ft.FontWeight.BOLD),
                    ]),
                    ft.Text(f"{num_entregas} entrega(s)", weight=ft.FontWeight.BOLD),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Divider(height=10),
                ft.Column([
                    ft.Text("Próxima parada", size=12, color=ft.Colors.GREY_700),
                    ft.Text(proxima_entrega_text, size=14, weight=ft.FontWeight.BOLD),
                ], spacing=2),
                ft.Row([
                    ft.Column([
                        ft.Text("Distância", size=12, color=ft.Colors.GREY_700),
                        ft.Text(f"{distance} km" if distance != "--" else "--", weight=ft.FontWeight.BOLD),
                    ]),
                    ft.Column([
                        ft.Text("Duração", size=12, color=ft.Colors.GREY_700),
                        ft.Text(duration, weight=ft.FontWeight.BOLD),
                    ]),
                    ft.Column([
                        ft.Text("Status", size=12, color=ft.Colors.GREY_700),
                        ft.Text(status, weight=ft.FontWeight.BOLD, color=ft.Colors.INDIGO),
                    ]),
                ], spacing=20),
                ft.Divider(height=10),
                ft.Row([
                    ft.FilledButton(
                        mission_label,
                        icon=ft.Icons.PLAY_ARROW,
                        on_click=handle_start_route,
                        expand=True,
                    ),
                ]),
            ], spacing=12)

        return ft.Container(
            content=mission_content,
            padding=20,
            margin=ft.margin.symmetric(horizontal=20, vertical=10),
            border_radius=14,
            bgcolor=ft.Colors.WHITE,
            shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
        )

    # ===================================================================
    # Phase 3: Driver Route View
    # ===================================================================

    def driver_route_view(self, route_id: int | None = None, loading_confirmed: bool = False):
        """
        Tela da rota ativa para o motorista.
        Exibe a rota, o mapa, próxima parada real e sequência de entregas com dados reais de cliente e endereço.
        """
        try:
            # Motorista deve sempre seguir o payload enriquecido da rota ativa do próprio motorista.
            # O endpoint /rotas/{id} não traz os dados completos da rota do motorista em forma de payload
            # compatível com a tela de Rota Ativa (route_geometry + entregas detalhadas + cliente/endereço).
            if self.user.get("perfil") == "MOTORISTA":
                route = self.api.request("GET", "/rotas/motorista/atual")
                route_id = route.get("id")
            elif route_id is None:
                route = self.api.request("GET", "/rotas/motorista/atual")
                route_id = route.get("id")
            else:
                route = self.api.request("GET", f"/rotas/{route_id}")

            if not route:
                self._stop_driver_tracking()
                self.notify("Nenhuma rota ativa encontrada.", True)
                return

            loading_confirmed = bool(route.get("carga_confirmada", False))

            # Obter dados reais de cliente e endereço para cada parada
            stops = self._driver_route_snapshot(route)
            next_stop = self._next_driver_stop(route)
            route_status = route.get("status", "PRONTA")
            self._sync_driver_tracking(route)

            cliente_nome = None
            endereco = None

            if next_stop:
                cliente = next_stop.get("cliente")
                if cliente:
                    cliente_nome = cliente.get("nome")

            if not cliente_nome and next_stop:
                cliente_nome = self._resolve_cliente_nome(next_stop)

            if not cliente_nome and next_stop:
                cliente_nome = f"Pedido #{next_stop.get('pedido_id')}"

            if not cliente_nome:
                cliente_nome = "Cliente não informado"

            if next_stop:
                endereco = next_stop.get("destino") or next_stop.get("address") or {}
            if not endereco:
                for stop in stops:
                    if stop.get("delivery", {}).get("status") not in TERMINAL_DELIVERY_STATUSES:
                        endereco = stop.get("address") or stop.get("destino") or {}
                        break

            # Mapa nativo com marcadores e geometria da rota.
            operation_name = (route.get("organizacao") or {}).get("nome") or "Operação não informada"
            route_map = self._render_driver_map_native(route, stops, next_stop)

            # Cards de paradas com dados reais de cliente e endereço
            stop_cards = []
            for index, stop in enumerate(stops, start=1):
                delivery = stop.get("delivery", {})
                cliente = stop.get("cliente", {})
                address = stop.get("address", {})
                is_next = next_stop and stop["delivery"]["id"] == next_stop["delivery"]["id"]
                delivery_status = delivery.get("status", "AGUARDANDO_COLETA")

                client_name = self._driver_stop_label(stop)
                formatted_address = self._driver_stop_address(stop)
                client_phone = str(cliente.get("telefone") or "Não informado").strip()
                client_notes = str(cliente.get("observacoes") or "").strip()

                stop_cards.append(
                    ft.Container(
                        content=ft.Row([
                            ft.Container(
                                content=ft.Text(str(index), size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                                width=38,
                                height=38,
                                alignment=ft.alignment.center,
                                border_radius=19,
                                bgcolor=ft.Colors.INDIGO if is_next else ft.Colors.GREY_400,
                            ),
                            ft.Column([
                                ft.Text(f"Parada {index}: {client_name}", size=12, weight=ft.FontWeight.BOLD),
                                ft.Text(formatted_address, size=12, color=ft.Colors.GREY_700),
                                ft.Text(f"Telefone: {client_phone}", size=12, color=ft.Colors.GREY_700),
                                *([ft.Text(f"Observações: {client_notes}", size=11, color=ft.Colors.GREY_700)] if client_notes else []),
                                ft.Text(f"Status: {delivery_status.replace('_', ' ')} • Pedido: #{delivery.get('pedido_id', '--')}", size=10, color=ft.Colors.GREY_600),
                            ], spacing=2, expand=True),
                        ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        padding=14,
                        border_radius=12,
                        bgcolor=ft.Colors.INDIGO_50 if is_next else ft.Colors.WHITE,
                        border=ft.border.all(1, ft.Colors.INDIGO if is_next else ft.Colors.GREY_300),
                        margin=ft.margin.only(bottom=8),
                    )
                )

            # Botões contextuais por status
            action_buttons = []
            if route_status in {"PRONTA", "PLANEJADA", "AGUARDANDO_MOTORISTA", "AGUARDANDO_VEICULO"}:
                def verify_load_click(_):
                    self.loading_order_dialog(route, stops)

                if not loading_confirmed:
                    action_buttons.append(
                        ft.FilledButton(
                            "Verificar carga",
                            icon=ft.Icons.CHECKLIST,
                            expand=True,
                            on_click=verify_load_click,
                        )
                    )

                start_button = ft.FilledButton(
                    "Iniciar viagem",
                    icon=ft.Icons.PLAY_ARROW,
                    expand=True,
                    disabled=not loading_confirmed or not route.get("pode_iniciar", False),
                    on_click=lambda _: self._start_route_execution(route),
                )
                action_buttons.append(start_button)

                if loading_confirmed:
                    action_buttons.append(
                        ft.OutlinedButton(
                            "Revisar carga",
                            icon=ft.Icons.EDIT,
                            expand=True,
                            on_click=lambda _: self.loading_order_dialog(route, stops, review_only=True),
                        )
                    )
            elif route_status == "EM_EXECUCAO":
                pause_button = ft.FilledButton(
                    "Pausar rota",
                    icon=ft.Icons.PAUSE,
                    expand=True,
                    on_click=lambda _: self.change_route_status(route, "PAUSADA", event="PAUSA", observation="Pausada pelo motorista", stay_in_view=True),
                )
                if self.user and self.user.get("perfil") == "MOTORISTA":
                    def open_current_delivery_navigation(_):
                        next_delivery = route.get("proxima_entrega")
                        if not isinstance(next_delivery, dict):
                            self.notify("Não há entrega pendente para navegar.", True)
                            return

                        address = next_delivery.get("destino")
                        if not isinstance(address, dict):
                            self.notify("A entrega atual não possui um endereço de destino válido.", True)
                            return

                        street = str(address.get("logradouro") or "").strip()
                        number = str(address.get("numero") or "").strip()
                        city = str(address.get("cidade") or "").strip()
                        state = str(address.get("estado") or "").strip()
                        if not all((street, number, city, state)):
                            self.notify("O endereço da entrega atual está incompleto. Verifique o cadastro do endereço.", True)
                            return

                        destination = str(address.get("endereco_formatado") or "").strip()
                        if not destination:
                            destination = ", ".join(filter(None, [
                                f"{street}, {number}",
                                str(address.get("complemento") or "").strip(),
                                str(address.get("bairro") or "").strip(),
                                f"{city}/{state}",
                                str(address.get("cep") or "").strip(),
                            ]))
                        maps_url = "https://www.google.com/maps/dir/?api=1&destination=" + quote(destination, safe="")
                        try:
                            self.page.launch_url(maps_url)
                        except Exception:
                            self.notify("Não foi possível abrir a navegação para a entrega atual.", True)

                    action_buttons.append(ft.Row([
                        pause_button,
                        ft.OutlinedButton(
                            "Navegador",
                            expand=True,
                            height=48,
                            on_click=open_current_delivery_navigation,
                        ),
                    ], spacing=12))
                else:
                    action_buttons.append(pause_button)
                if next_stop:
                    action_buttons.append(
                        ft.FilledButton(
                            "Entregue",
                            icon=ft.Icons.DONE,
                            height=48,
                            on_click=lambda _: self.receipt_dialog(next_stop.get("delivery", {}).get("id"), route.get("id")),
                        )
                    )
                    action_buttons.append(
                        ft.OutlinedButton(
                            "Não entregue",
                            icon=ft.Icons.CANCEL,
                            height=48,
                            on_click=lambda _: self._mark_delivery_as_not_delivered(route, next_stop),
                        )
                    )
                    action_buttons.append(
                        ft.OutlinedButton(
                            "Registrar ocorrência",
                            icon=ft.Icons.REPORT_PROBLEM,
                            height=48,
                            on_click=lambda _: self.incident_dialog({"id": next_stop.get("delivery", {}).get("id")}),
                        )
                    )
            elif route_status == "PAUSADA":
                action_buttons.append(
                    ft.FilledButton(
                        "Retomar rota",
                        icon=ft.Icons.PLAY_ARROW,
                        expand=True,
                        on_click=lambda _: self.change_route_status(route, "EM_EXECUCAO", event="RETOMADA", observation="Retomada pelo motorista", stay_in_view=True),
                    )
                )
            elif route_status not in {"FINALIZADA", "CANCELADA"}:
                action_buttons.append(
                    ft.OutlinedButton(
                        "Finalizar rota",
                        icon=ft.Icons.FLAG,
                        expand=True,
                        on_click=lambda _: self.change_route_status(route, "FINALIZADA", event="FINALIZADA", observation="Finalizada pelo motorista", stay_in_view=True),
                    )
                )

            # Próxima parada real
            next_stop_text = "Nenhuma entrega pendente"
            next_stop_address = "-"
            if next_stop:
                next_stop_text = cliente_nome or self._driver_stop_label(next_stop)
                next_stop_address = self._format_driver_address(endereco) if endereco else self._driver_stop_address(next_stop)

            origin = route.get("origem") or {}
            origin_text = self._format_driver_address(origin) if origin else "Origem não informada"
            if not origin_text or origin_text == "Endereço não informado":
                origin_text = "Origem não informada"

            current_destination = self._format_driver_address(endereco) if endereco else "Destino não informado"
            self.gps_status_text = ft.Text(
                self._gps_status_label(self.gps_tracking_state),
                size=12,
                color=ft.Colors.GREY_700,
            )
            progress = int(route.get("progresso_percentual") or 0)

            self.content.controls = [
                self.header_bar("Rota Ativa", f"#{route.get('id')} · {route.get('nome', 'Rota')}", actions=[
                    ft.TextButton("Voltar", icon=ft.Icons.ARROW_BACK, on_click=lambda _: self.dashboard_view()),
                ]),
                ft.Container(
                    content=ft.Column([
                        ft.ResponsiveRow([
                            ft.Column([
                                ft.Text("Operação", size=12, color=ft.Colors.GREY_700),
                                ft.Text(operation_name, size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.INDIGO),
                            ], col={"xs": 12, "sm": 7}, spacing=4),
                            ft.Column([
                                ft.Text("Status", size=12, color=ft.Colors.GREY_700),
                                ft.Text(route_status.replace("_", " "), size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.INDIGO),
                            ], col={"xs": 12, "sm": 5}, spacing=4),
                        ], run_spacing=8),
                        self.gps_status_text,
                        ft.Text(f"Progresso da rota: {progress}%", size=12, weight=ft.FontWeight.BOLD),
                        ft.ProgressBar(value=min(max(progress / 100, 0), 1), bar_height=8),
                        self._route_alternatives_panel(route, allow_selection=not route.get("pode_iniciar", False)),
                        ft.Text(f"Origem: {origin_text}", size=11, color=ft.Colors.GREY_700, selectable=True),
                        ft.Text(f"Destino atual: {current_destination}", size=11, color=ft.Colors.GREY_700, selectable=True),
                        ft.Divider(height=12),
                        ft.Row([
                            ft.Column([
                                ft.Text("Próxima parada", size=12, color=ft.Colors.GREY_700),
                                ft.Text(next_stop_text, size=14, weight=ft.FontWeight.BOLD),
                            ], expand=True),
                        ], spacing=24),
                        ft.Text(next_stop_address, size=11, color=ft.Colors.GREY_600, selectable=True),
                        ft.Divider(height=16),
                        *([ft.Divider(height=10)] if action_buttons else []),
                        *([ft.Column(action_buttons, spacing=8, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)] if action_buttons else []),
                        route_map,
                    ], spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    padding=14,
                    border_radius=14,
                    bgcolor=ft.Colors.WHITE,
                    shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
                ),
                ft.Container(
                    content=ft.Column([
                        ft.Text("Sequência de entregas", size=18, weight=ft.FontWeight.BOLD),
                        *(stop_cards if stop_cards else [ft.Text("Nenhuma entrega nesta rota.", color=ft.Colors.GREY_600)]),
                    ], tight=True),
                    padding=20,
                    margin=ft.margin.only(top=10),
                    border_radius=14,
                    bgcolor=ft.Colors.WHITE,
                    shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
                ),
            ]
            self.page.update()
        except ApiError as exc:
            if route_id is not None and self._is_expected_route_completion_error(str(exc)):
                try:
                    completed_route = self._load_completed_route(route_id)
                    if completed_route.get("status") in {"FINALIZADA", "CONCLUIDA"}:
                        self._render_completed_route_view(completed_route)
                        return
                except ApiError:
                    pass
            self.notify(str(exc), True)

    def minhas_rotas_view(self):
        """
        View exclusiva para MOTORISTA.
        Mostra rota atual (PRONTA, EM_EXECUCAO, PAUSADA) e histórico (FINALIZADA, CANCELADA).
        """
        try:
            routes = self.api.request("GET", "/rotas?limit=100&offset=0")
        except ApiError as exc:
            self.notify(str(exc), True)
            return

        # Separar rotas por categoria
        current_route_statuses = {"PRONTA", "EM_EXECUCAO", "PAUSADA"}
        current_routes = [r for r in routes if r["status"] in current_route_statuses]
        history_statuses = {"FINALIZADA", "CANCELADA"}
        history_routes = [r for r in routes if r["status"] in history_statuses]

        content_items = []

        # =====================================================================
        # SEÇÃO 1: ROTA ATUAL
        # =====================================================================
        if current_routes:
            # Usar primeira rota atual (motorista deve ter apenas uma)
            current_route = current_routes[0]

            def handle_open_route(_):
                self.driver_route_view(current_route.get("id"))

            def handle_change_status(new_status):
                def _handler(_):
                    self.change_route_status(current_route, new_status, stay_in_view=True)
                return _handler

            # Determinar botão principal conforme status
            primary_button = None
            if current_route["status"] in {"PRONTA", "PLANEJADA", "AGUARDANDO_MOTORISTA"}:
                primary_button = ft.FilledButton(
                    "Abrir rota",
                    icon=ft.Icons.PLAY_ARROW,
                    on_click=handle_open_route,
                )
            elif current_route["status"] in {"EM_EXECUCAO", "PAUSADA"}:
                primary_button = ft.FilledButton(
                    "Continuar rota",
                    icon=ft.Icons.PLAY_ARROW,
                    on_click=handle_open_route,
                )

            # Card de rota atual
            entregas_list = current_route.get("entregas", [])
            num_entregas = len(entregas_list)
            concluidas = sum(1 for e in entregas_list if e.get("status") == "ENTREGUE")
            progresso = int(current_route.get("progresso_percentual") or 0)
            distancia_fmt = self._route_distance_display(current_route)
            duracao_fmt = self._route_duration_display(current_route)

            current_section = ft.Container(
                content=ft.Column([
                    ft.Text("ROTA ATUAL", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.INDIGO),
                    ft.Divider(),
                    ft.Row([
                        ft.Column([
                            ft.Text("Nome", size=12, color=ft.Colors.GREY_700),
                            ft.Text(current_route.get("nome", "--"), size=14, weight=ft.FontWeight.BOLD),
                        ], spacing=2),
                        ft.Column([
                            ft.Text("Status", size=12, color=ft.Colors.GREY_700),
                            ft.Text(current_route.get("status", "--").replace("_", " ").title(), size=14, weight=ft.FontWeight.BOLD),
                        ], spacing=2),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, expand=True, spacing=20),
                    ft.Row([
                        ft.Column([
                            ft.Text("Veículo", size=12, color=ft.Colors.GREY_700),
                            ft.Text(str(current_route.get("veiculo_id") or "--"), size=14),
                        ], spacing=2),
                        ft.Column([
                            ft.Text("Entregas", size=12, color=ft.Colors.GREY_700),
                            ft.Text(f"{concluidas}/{num_entregas}", size=14),
                        ], spacing=2),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, expand=True, spacing=20),
                    ft.Row([
                        ft.Column([
                            ft.Text("Progresso", size=12, color=ft.Colors.GREY_700),
                            ft.Text(f"{progresso}%", size=14),
                        ], spacing=2),
                        ft.Column([
                            ft.Text("Distância", size=12, color=ft.Colors.GREY_700),
                            ft.Text(distancia_fmt, size=14),
                        ], spacing=2),
                        ft.Column([
                            ft.Text("Duração", size=12, color=ft.Colors.GREY_700),
                            ft.Text(duracao_fmt, size=14),
                        ], spacing=2),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, expand=True, spacing=20),
                    ft.ProgressBar(value=min(max(progresso / 100, 0), 1), bar_height=8),
                    ft.Row([
                        primary_button,
                        ft.IconButton(
                            ft.Icons.PAUSE,
                            tooltip="Pausar" if current_route["status"] == "EM_EXECUCAO" else "Retomar",
                            visible=current_route["status"] in {"EM_EXECUCAO", "PAUSADA"},
                            on_click=handle_change_status("PAUSADA" if current_route["status"] == "EM_EXECUCAO" else "EM_EXECUCAO"),
                        ),
                    ], spacing=12),
                ], spacing=12),
                padding=20,
                border_radius=16,
                bgcolor=ft.Colors.WHITE,
                border=ft.border.all(2, ft.Colors.INDIGO_200),
                shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
            )
            content_items.append(current_section)
        else:
            # Sem rota atual
            no_route_section = ft.Container(
                content=ft.Column([
                    ft.Icon(ft.Icons.TRIP_ORIGIN, size=48, color=ft.Colors.GREY_400),
                    ft.Text("Sem rota ativa no momento", size=16, weight=ft.FontWeight.BOLD),
                    ft.Text("Sua próxima rota será atribuída em breve.", color=ft.Colors.GREY_700),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12),
                padding=40,
                border_radius=16,
                bgcolor=ft.Colors.GREY_100,
            )
            content_items.append(no_route_section)

        # =====================================================================
        # SEÇÃO 2: HISTÓRICO
        # =====================================================================
        if history_routes:
            content_items.append(ft.Text("HISTÓRICO", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.INDIGO))
            content_items.append(ft.Divider())

            for route in history_routes:
                entregas = route.get("entregas", [])
                num_entregas = len(entregas)
                progresso = int(route.get("progresso_percentual") or 0)
                distancia = self._route_distance_display(route)
                duracao = self._route_duration_display(route)

                def handle_view_details(route_obj):
                    def _handler(_):
                        self.route_details_dialog(route_obj)
                    return _handler

                history_item = ft.ListTile(
                    leading=ft.Icon(
                        ft.Icons.DONE if route["status"] == "FINALIZADA" else ft.Icons.CANCEL,
                        color=ft.Colors.GREEN if route["status"] == "FINALIZADA" else ft.Colors.RED,
                    ),
                    title=ft.Text(f"{route.get('nome', '--')} · {route.get('status', '--').replace('_', ' ').title()}"),
                    subtitle=ft.Text(
                        f"Data: {self._format_iso_datetime(route.get('data_planejada'))} | "
                        f"Entregas: {num_entregas} | Progresso: {progresso}% | "
                        f"Distância: {distancia} | Duração: {duracao}"
                    ),
                    trailing=ft.IconButton(
                        ft.Icons.INFO,
                        tooltip="Ver detalhes",
                        on_click=handle_view_details(route),
                    ),
                )
                content_items.append(history_item)

        self.content.controls = [
            self.header_bar("Minhas Rotas", "Sua operação de entregas"),
        ] + content_items

        self.page.update()

    def _sorted_route_entries(self, route):
        entries = list(route.get("entregas") or [])
        return sorted(entries, key=lambda item: (
            int(item.get("sequencia_otimizada") or item.get("ordem_visita") or 0),
            int(item.get("entrega_id") or item.get("id") or 0),
        ))

    @staticmethod
    def _generic_pedido_name(value):
        if not isinstance(value, str):
            return False
        return value.startswith("Pedido #")

    @staticmethod
    def _driver_route_payload_snapshot(route):
        snapshot = []
        entries = list(route.get("entregas") or [])
        if not entries and route.get("proxima_entrega"):
            entries = [route.get("proxima_entrega")]

        for entry in sorted(entries, key=lambda item: (
            int(item.get("sequencia_otimizada") or item.get("ordem_visita") or 0),
            int(item.get("entrega_id") or item.get("id") or 0),
        )):
            delivery_id = entry.get("entrega_id") or entry.get("id")
            if delivery_id is None:
                continue

            delivery = {
                "id": delivery_id,
                "pedido_id": entry.get("pedido_id"),
                "status": entry.get("status") or "AGUARDANDO_COLETA",
            }
            address = entry.get("destino") or entry.get("address") or {}
            cliente = entry.get("cliente") or {}
            nome = cliente.get("nome") if isinstance(cliente, dict) else None
            if not cliente or DriverViews._generic_pedido_name(nome):
                pedido_id = entry.get("pedido_id")
                if pedido_id is not None:
                    cliente = {"nome": f"Pedido #{pedido_id}"}
                else:
                    cliente = {"nome": f"Entrega #{delivery_id}"}
            snapshot.append({
                "entry": entry,
                "delivery": delivery,
                "cliente": cliente,
                "address": address,
                "order": int(entry.get("sequencia_otimizada") or entry.get("ordem_visita") or 0),
            })
        return snapshot

    def _driver_route_snapshot(self, route):
        payload_snapshot = self._driver_route_payload_snapshot(route)
        if payload_snapshot or (
            isinstance(route.get("entregas"), list) and "proxima_entrega" in route
        ):
            return payload_snapshot

        snapshot = []
        entries = list(route.get("entregas") or [])
        if not entries:
            try:
                entries = self.api.request("GET", f"/rotas/{route['id']}/sequencia-carregamento")
            except ApiError:
                return []

        for entry in self._sorted_route_entries({"entregas": entries}):
            delivery_id = entry.get("entrega_id") or entry.get("id")
            if delivery_id is None:
                continue
            try:
                delivery = self.api.request("GET", f"/entregas/{delivery_id}")
                pedido = self.api.request("GET", f"/pedidos/{delivery['pedido_id']}")
                cliente = self.api.request("GET", f"/clientes/{pedido['cliente_id']}")
                addresses = self.api.request("GET", f"/clientes/{pedido['cliente_id']}/enderecos")
                address = None
                if delivery.get("endereco_destino_id") is not None:
                    address = next((item for item in addresses if item["id"] == delivery.get("endereco_destino_id")), None)
                if address is None and pedido.get("endereco_entrega_id") is not None:
                    address = next((item for item in addresses if item["id"] == pedido.get("endereco_entrega_id")), None)
                if address is None:
                    address = next(iter(addresses), None)
                snapshot.append({
                    "entry": entry,
                    "delivery": delivery,
                    "cliente": cliente,
                    "address": address,
                    "order": int(entry.get("sequencia_otimizada") or entry.get("ordem_visita") or 0),
                })
            except ApiError:
                continue
        return snapshot

    @staticmethod
    def _next_driver_stop_from_payload(route):
        if route.get("entregas"):
            for stop in DriverViews._driver_route_payload_snapshot(route):
                if stop["delivery"]["status"] not in TERMINAL_DELIVERY_STATUSES:
                    return stop
            return None

        payload = route.get("proxima_entrega")
        if payload and payload.get("status") not in TERMINAL_DELIVERY_STATUSES:
            delivery_id = payload.get("entrega_id") or payload.get("id")
            if delivery_id is not None:
                address = payload.get("destino") or payload.get("address") or {}
                delivery = {
                    "id": delivery_id,
                    "pedido_id": payload.get("pedido_id"),
                    "status": payload.get("status") or "AGUARDANDO_COLETA",
                }
                cliente = payload.get("cliente") or {}
                nome = cliente.get("nome") if isinstance(cliente, dict) else None
                if not cliente or DriverViews._generic_pedido_name(nome):
                    pedido_id = payload.get("pedido_id")
                    cliente = {"nome": f"Pedido #{pedido_id}" if pedido_id is not None else f"Entrega #{delivery_id}"}
                return {
                    "entry": payload,
                    "delivery": delivery,
                    "cliente": cliente,
                    "address": address,
                    "order": int(payload.get("sequencia_otimizada") or payload.get("ordem_visita") or 0),
                }

        for stop in DriverViews._driver_route_payload_snapshot(route):
            if stop["delivery"]["status"] not in TERMINAL_DELIVERY_STATUSES:
                return stop
        return None

    def _next_driver_stop(self, route):
        payload_next = self._next_driver_stop_from_payload(route)
        if payload_next is not None:
            return payload_next
        for stop in self._driver_route_snapshot(route):
            if stop["delivery"]["status"] not in TERMINAL_DELIVERY_STATUSES:
                return stop
        return None

    def _resolve_cliente_nome(self, next_stop):
        if not next_stop:
            return None
        cliente = next_stop.get("cliente") or {}
        nome = cliente.get("nome") or cliente.get("razao_social") or cliente.get("fantasia")
        if nome and not self._generic_pedido_name(str(nome)):
            return str(nome)
        pedido_id = next_stop.get("pedido_id") or next_stop.get("entrega_id")
        return f"Pedido #{pedido_id}" if pedido_id is not None else "Cliente não informado"

    @staticmethod
    def _driver_stop_label(stop: dict | None):
        if not stop:
            return "Cliente não informado"
        cliente = stop.get("cliente") or {}
        nome = cliente.get("nome") or cliente.get("razao_social") or cliente.get("fantasia")
        if nome:
            return str(nome)
        delivery = stop.get("delivery") or {}
        pedido_id = delivery.get("pedido_id")
        if pedido_id is not None:
            return f"Pedido #{pedido_id}"
        return "Cliente não informado"

    @staticmethod
    def _driver_stop_address(stop: dict | None):
        if not stop:
            return "Endereço não informado"
        address = stop.get("address") or {}
        if not address:
            base = stop.get("destino") or {}
            address = base
        return DriverViews._format_driver_address(address)

    @staticmethod
    def _format_driver_address(address: dict | None):
        if not address:
            return "Endereço não informado"
        parts = []
        logradouro = address.get("logradouro") or ""
        numero = address.get("numero") or ""
        if logradouro or numero:
            parts.append(f"{logradouro}, {numero}".strip(", "))
        complemento = address.get("complemento")
        if complemento:
            parts.append(complemento)
        bairro = address.get("bairro")
        cidade = address.get("cidade") or ""
        estado = address.get("estado") or ""
        if bairro or cidade or estado:
            bairro_city = f"{bairro} – {cidade}/{estado}" if bairro and cidade and estado else ", ".join(filter(None, [bairro, cidade, estado]))
            parts.append(bairro_city)
        return "\n".join(part for part in parts if part)

    def _resolve_driver_route_details(self, route, next_stop=None):
        operation_name = (route.get("organizacao") or {}).get("nome") or "Operação não informada"

        if next_stop is None:
            next_stop = route.get("proxima_entrega")

        endereco = None
        if next_stop:
            endereco = next_stop.get("destino") or next_stop.get("address") or {}
        if not endereco:
            for stop in route.get("entregas") or []:
                if stop.get("status") not in {"ENTREGUE", "CANCELADA"}:
                    endereco = stop.get("destino") or stop.get("address") or {}
                    break

        cliente_nome = None
        if next_stop:
            cliente_nome = ((next_stop.get("cliente") or {}).get("nome") or (next_stop.get("cliente") or {}).get("razao_social"))
        if not cliente_nome and next_stop:
            pedido_id = next_stop.get("pedido_id") or next_stop.get("entrega_id")
            if pedido_id is not None:
                cliente_nome = f"Pedido #{pedido_id}"

        if not cliente_nome:
            cliente_nome = "Cliente não informado"

        if not endereco and next_stop and next_stop.get("destino"):
            endereco = next_stop.get("destino")

        return {
            "operation_name": operation_name,
            "cliente_nome": cliente_nome,
            "endereco": endereco,
            "next_stop": next_stop,
        }

    @staticmethod
    def _map_current_delivery_id(next_stop):
        if not next_stop:
            return None
        return (next_stop.get("delivery") or {}).get("id")

    @staticmethod
    def _route_completion_summary(route):
        statuses = [item.get("status") for item in route.get("entregas") or []]
        return {
            "entregues": statuses.count("ENTREGUE"),
            "nao_entregues": statuses.count("NAO_ENTREGUE"),
            "canceladas": statuses.count("CANCELADA"),
            "total": len(statuses),
            "progresso": int(route.get("progresso_percentual") or 0),
        }

    @staticmethod
    def _is_expected_route_completion_error(message):
        return message == "Nenhuma rota ativa para este motorista"

    def _load_completed_route(self, route_id):
        return self.api.request("GET", f"/rotas/{route_id}")

    def _render_completed_route_view(self, route):
        summary = self._route_completion_summary(route)
        stops = self._driver_route_snapshot(route)
        route_map = self._render_driver_map_native(route, stops, None)
        self.content.controls = [
            self.header_bar("Rota concluída", f"#{route.get('id')} · {route.get('nome', 'Rota')}", actions=[
                ft.TextButton("Voltar ao Dashboard", icon=ft.Icons.ARROW_BACK, on_click=lambda _: self.dashboard_view()),
            ]),
            ft.Container(
                content=ft.Column([
                    ft.Text("Rota concluída", size=22, weight=ft.FontWeight.BOLD),
                    ft.Text("✓ Todas as paradas foram processadas", size=14),
                    ft.Text(f"Progresso: {summary['progresso']}%"),
                    ft.Text(f"Entregues: {summary['entregues']}"),
                    ft.Text(f"Não entregues: {summary['nao_entregues']}"),
                    ft.Text(f"Canceladas: {summary['canceladas']}"),
                    ft.Text(f"Total de paradas: {summary['total']}"),
                    ft.Text(f"Distância prevista: {route.get('distancia_prevista', 0)} km"),
                    ft.Text(f"Duração prevista: {route.get('duracao_prevista', 0)} h"),
                    route_map,
                    ft.FilledButton(
                        "Voltar ao Dashboard",
                        icon=ft.Icons.DASHBOARD,
                        on_click=lambda _: self.dashboard_view(),
                    ),
                ], spacing=10),
                padding=20,
            ),
        ]
        self.page.update()

    def _render_driver_map_native(self, route, stops, next_stop=None):
        def map_point(latitude, longitude):
            try:
                lat, lng = float(latitude), float(longitude)
            except (TypeError, ValueError):
                return None
            if -90 <= lat <= 90 and -180 <= lng <= 180:
                return fmap.MapLatitudeLongitude(lat, lng)
            return None

        origin = route.get("origem") or {}
        origin_point = map_point(origin.get("latitude"), origin.get("longitude"))

        route_points = [
            point
            for lat, lng in MapView._decode_polyline(
                route.get("route_geometry") or route.get("routeGeometry") or ""
            )
            if (point := map_point(lat, lng)) is not None
        ]
        marker_points = [
            (origin_point, "🏢", "Origem", self._format_driver_address(origin), "origin")
        ] if origin_point else []

        next_delivery_id = self._map_current_delivery_id(next_stop)
        for stop in stops:
            address = stop.get("address") or stop.get("destino") or {}
            coordinates = map_point(address.get("latitude"), address.get("longitude"))
            if coordinates is None:
                continue
            delivery_id = stop.get("delivery", {}).get("id")
            is_current = delivery_id == next_delivery_id
            customer = stop.get("cliente") or {}
            customer_name = customer.get("nome") or customer.get("razao_social") or "Cliente não informado"
            marker_points.append((
                coordinates,
                "📍" if is_current else str(stop.get("order") or len(marker_points)),
                customer_name,
                self._format_driver_address(address),
                "current" if is_current else "stop",
            ))

        all_points = [(point.latitude, point.longitude) for point in route_points]
        all_points.extend((point.latitude, point.longitude) for point, *_ in marker_points)
        if not all_points:
            return ft.Container(
                ft.Text("Mapa indisponível: esta rota não tem coordenadas válidas nem traçado para exibir."),
                padding=16, border_radius=12, bgcolor=ft.Colors.BLUE_GREY_50,
            )
        center_lat = sum(point[0] for point in all_points) / len(all_points)
        center_lng = sum(point[1] for point in all_points) / len(all_points)
        latitude_span = max(max(point[0] for point in all_points) - min(point[0] for point in all_points), 0.001)
        longitude_span = max(max(point[1] for point in all_points) - min(point[1] for point in all_points), 0.001)
        zoom = max(3, min(18, int(min(math.log2(360 / longitude_span), math.log2(170 / latitude_span)) - 1)))

        markers = []
        for coordinates, label, title, address, marker_kind in marker_points:
            color = ft.Colors.GREEN_700 if marker_kind == "origin" else ft.Colors.RED_600 if marker_kind == "current" else ft.Colors.INDIGO
            markers.append(
                fmap.Marker(
                    content=ft.Container(
                        content=ft.Text(label, size=18, color=ft.Colors.WHITE, text_align=ft.TextAlign.CENTER),
                        width=34 if marker_kind == "current" else 30,
                        height=34 if marker_kind == "current" else 30,
                        alignment=ft.alignment.center,
                        bgcolor=color,
                        border_radius=20,
                        tooltip=f"{title}\n{address}",
                    ),
                    coordinates=coordinates,
                )
            )

        tile_notice = tile_status_notice()
        layers = maptiler_base_layers(tile_notice)
        if len(route_points) >= 2:
            layers.append(
                fmap.PolylineLayer(
                    polylines=[fmap.PolylineMarker(
                        coordinates=route_points,
                        color=ft.Colors.BLUE_700,
                        stroke_width=5,
                    )]
                )
            )
        layers.append(fmap.MarkerLayer(markers=markers))

        native_map = fmap.Map(
            layers=layers,
            initial_center=fmap.MapLatitudeLongitude(center_lat, center_lng),
            initial_zoom=zoom,
            height=280,
        )
        return ft.Column([tile_notice, native_map], horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

    @staticmethod
    def _driver_loading_action_labels(route):
        if route.get("carga_confirmada"):
            return ["Revisar carga", "Iniciar viagem"]
        return ["Verificar carga", "Iniciar viagem"]

    @staticmethod
    def _loading_dialog_action_labels(review_only=False):
        return ["Fechar"] if review_only else ["Cancelar", "Confirmar carga"]

    def loading_order_dialog(self, route, stops, review_only=False):
        """
        Tela de ordem de carregamento.
        Mostra os pedidos em ordem inversa (último a ser entregue primeiro a ser carregado)
        e exige confirmação antes de permitir iniciar a viagem.
        """
        try:
            dlg = ft.AlertDialog(title=ft.Text("Ordem de carregamento"), scrollable=True)
            content_list = []

            content_list.append(
                ft.Container(
                    content=ft.Text(
                        "Confirme que os pedidos estão na ordem correta no veículo.\n"
                        "Último pedido (embaixo) primeiro a ser carregado.",
                        size=12,
                        color=ft.Colors.GREY_700,
                    ),
                    padding=16,
                    bgcolor=ft.Colors.AMBER_50,
                    border_radius=12,
                )
            )

            # Mostrar paradas em ordem inversa
            for stop in reversed(stops):
                delivery = stop.get("delivery", {})
                address = stop.get("address", {})
                order = stop.get("order", 0)

                client_name = self._driver_stop_label(stop)
                formatted_address = self._driver_stop_address(stop)

                content_list.append(
                    ft.Container(
                        content=ft.Column([
                            ft.Text(f"Parada {order}: {client_name}", size=12, weight=ft.FontWeight.BOLD),
                            ft.Text(formatted_address, size=10, color=ft.Colors.GREY_700),
                            ft.Text(f"Pedido #{delivery.get('pedido_id', '--')}", size=10, color=ft.Colors.GREY_600),
                        ], spacing=4),
                        padding=12,
                        margin=ft.margin.only(bottom=8),
                        border_radius=8,
                        bgcolor=ft.Colors.BLUE_50,
                        border=ft.border.all(1, ft.Colors.BLUE_200),
                    )
                )

            dlg.content = ft.Column(
                content_list,
                tight=True,
            )

            def confirm_and_close(_):
                try:
                    self.api.request("PATCH", f"/rotas/{route['id']}/confirmar-carga")
                    dlg.open = False
                    self.page.update()
                    self.driver_route_view(route.get("id"))
                except ApiError as exc:
                    self.notify(str(exc), True)

            if review_only:
                dlg.actions = [ft.TextButton("Fechar", on_click=lambda _: self.close_dialog(dlg))]
            else:
                dlg.actions = [
                    ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dlg)),
                    ft.FilledButton("Confirmar carga", on_click=confirm_and_close, height=48),
                ]
            self.open_dialog(dlg)
        except Exception:
            raise

    def _start_route_execution(self, route):
        """
        Inicia a execução da rota.
        """
        self.change_route_status(route, "EM_EXECUCAO", event="PARTIDA", observation="Viagem iniciada pelo motorista", progress=5, stay_in_view=True)

    @staticmethod
    def _driver_execution_action_labels(route):
        route_status = (route or {}).get("status")
        if route_status == "EM_EXECUCAO":
            return ["Entregue", "Não entregue", "Registrar ocorrência"]
        return []

    def _mark_delivery_as_not_delivered(self, route, next_stop):
        delivery = next_stop.get("delivery") if next_stop else {}
        delivery_id = delivery.get("id")
        if delivery_id is None:
            self.notify("Entrega não identificada.", True)
            return

        dialog = ft.AlertDialog(
            title=ft.Text("Não entregue"),
            content=ft.Column([
                ft.Text("Informe o motivo da não entrega."),
                ft.TextField(label="Motivo / observação", multiline=True, min_lines=3),
            ], tight=True, width=420),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Confirmar não entrega", on_click=lambda _: self._confirm_not_delivered(dialog, delivery_id)),
            ],
        )
        self.open_dialog(dialog)

    def _confirm_not_delivered(self, dialog, delivery_id):
        try:
            text_field = dialog.content.controls[1]
            observation = (text_field.value or "").strip()
            if not observation:
                self.notify("Informe o motivo da não entrega.", True)
                return
            self.api.request("PATCH", f"/entregas/{delivery_id}/status", json={"status": "NAO_ENTREGUE", "observacao": observation})
            self.close_dialog(dialog)
            self.notify("Entrega marcada como não entregue.")
            self.driver_route_view()
        except ApiError as exc:
            self.notify(str(exc), True)

    def _driver_route_panel(self, route):
        route_progress = int(route.get("progresso_percentual") or 0)
        next_stop = self._next_driver_stop(route)
        stops = self._driver_route_snapshot(route)
        has_pending = any(stop["delivery"]["status"] not in {"ENTREGUE", "CANCELADA"} for stop in stops)
        next_stop_text = "-"
        next_stop_address = "-"
        if next_stop:
            next_stop_text = next_stop['cliente'].get('nome') or "Cliente não informado"
            next_stop_address = self._format_driver_address(next_stop.get('address'))

        def start_execution(_):
            self.change_route_status(route, "EM_EXECUCAO", event="PARTIDA", observation="Execução iniciada pelo motorista", progress=max(route_progress, 5))

        def pause_execution(_):
            self.change_route_status(route, "PAUSADA", event="PAUSA", observation="Rota pausada pelo motorista", progress=route_progress)

        def resume_execution(_):
            self.change_route_status(route, "EM_EXECUCAO", event="RETOMADA", observation="Rota retomada pelo motorista", progress=route_progress)

        def finish_current_delivery(_):
            if not next_stop:
                self.notify("Nenhuma entrega pendente para concluir.", True)
                return
            delivery_id = next_stop["delivery"]["id"]
            try:
                self.api.request(
                    "POST",
                    f"/entregas/{delivery_id}/comprovante",
                    json={
                        "nome_recebedor": next_stop["cliente"].get("nome", "Recebedor"),
                        "documento_recebedor": f"DOC-{delivery_id}",
                        "observacao": "Entrega confirmada na execução da rota",
                    },
                )
                self.api.request(
                    "PATCH",
                    f"/entregas/{delivery_id}/status",
                    json={"status": "ENTREGUE", "observacao": "Entrega concluída pela execução da rota"},
                )
                completed = sum(1 for stop in stops if stop["delivery"]["status"] == "ENTREGUE") + 1
                total = len(stops) or 1
                new_progress = min(100, int((completed / total) * 100))
                if completed >= total:
                    self.change_route_status(route, "FINALIZADA", progress=100, event="FINALIZADA", observation="Todas as entregas concluídas")
                else:
                    self.change_route_status(route, "EM_EXECUCAO", progress=new_progress, event="ENTREGA_REALIZADA", observation=f"Entrega {delivery_id} concluída")
                self.notify("Entrega concluída e rota atualizada.")
            except ApiError as exc:
                self.notify(str(exc), True)

        action_buttons = []
        if self.user["perfil"] == "MOTORISTA":
            if route.get("status") in {"PLANEJADA", "PRONTA", "AGUARDANDO_MOTORISTA", "AGUARDANDO_VEICULO"}:
                action_buttons.append(ft.FilledButton("Iniciar execução", icon=ft.Icons.PLAY_ARROW, on_click=start_execution))
            elif route.get("status") == "EM_EXECUCAO":
                action_buttons.append(ft.FilledButton("Pausar rota", icon=ft.Icons.PAUSE, on_click=pause_execution))
            elif route.get("status") == "PAUSADA":
                action_buttons.append(ft.FilledButton("Retomar rota", icon=ft.Icons.PLAY_ARROW, on_click=resume_execution))
            if has_pending:
                action_buttons.append(ft.FilledButton("Concluir entrega atual", icon=ft.Icons.DONE, on_click=finish_current_delivery))
            if not has_pending and route.get("status") not in {"FINALIZADA", "CANCELADA"}:
                action_buttons.append(ft.FilledButton("Finalizar rota", icon=ft.Icons.FLAG, on_click=lambda _: self.change_route_status(route, "FINALIZADA", progress=100, event="FINALIZADA", observation="Rota finalizada pelo motorista")))

        stop_rows = []
        for stop in stops:
            delivery = stop["delivery"]
            stop_rows.append(
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.LOCATION_ON, color=ft.Colors.INDIGO if delivery["status"] != "ENTREGUE" else ft.Colors.GREEN),
                    title=ft.Text(f"{stop['order']}. {stop['cliente'].get('nome') or 'Cliente'}"),
                    subtitle=ft.Text(f"{self._format_driver_address(stop.get('address'))} · {delivery['status'].replace('_', ' ').title()}"),
                    trailing=ft.Text(f"#{delivery['id']}"),
                )
            )

        return ft.Container(
            content=ft.Column(
                [
                    ft.Text(f"Rota: {route['nome']}", size=22, weight=ft.FontWeight.BOLD),
                    ft.Row([
                        ft.Text(f"Veículo: {route.get('veiculo_id') or '-'}"),
                        ft.Text(f"Status: {route['status'].replace('_', ' ')}"),
                    ], wrap=True),
                    ft.Row([
                        ft.Text(f"Progresso: {route_progress}%"),
                        ft.Text(f"Entregas: {len(stops)}"),
                    ], wrap=True),
                    ft.ProgressBar(value=min(max(route_progress / 100, 0), 1), bar_height=10),
                    ft.Divider(),
                    ft.Text("Próxima parada", weight=ft.FontWeight.BOLD),
                    ft.Text(next_stop_text),
                    ft.Text(next_stop_address, color=ft.Colors.GREY_700, selectable=True),
                ],
                spacing=10,
            ),
            padding=20,
            border_radius=16,
            bgcolor=ft.Colors.WHITE,
            shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
        )
