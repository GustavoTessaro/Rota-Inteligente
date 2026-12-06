from datetime import datetime
from urllib.parse import quote

import flet as ft

from .api_client import ApiError


STATUS_COLORS = {
    "AGUARDANDO_COLETA": ft.Colors.ORANGE,
    "COLETADA": ft.Colors.BLUE,
    "EM_ROTA": ft.Colors.PURPLE,
    "ENTREGUE": ft.Colors.GREEN,
    "NAO_ENTREGUE": ft.Colors.RED,
    "CANCELADA": ft.Colors.GREY,
}


class OperationsViews:
    """Orders, deliveries, route planning, fleet and reports."""

    @staticmethod
    def _generated_route_name():
        return f"Rota gerada {datetime.now().strftime('%d/%m/%Y %H:%M')}"

    def _toggle_delivery_order(self, order_id, checked, refresh=None):
        selected = self.delivery_management_selection.get("pedido_ids", [])
        if checked and order_id not in selected:
            selected.append(order_id)
        elif not checked and order_id in selected:
            selected = [item for item in selected if item != order_id]
        self.delivery_management_selection["pedido_ids"] = selected
        (refresh or self.delivery_management_view)()

    @staticmethod
    def _route_provenance_label(result):
        source = result.get("procedencia")
        if source == "GOOGLE":
            label = "Otimizada pelo Google"
        elif source == "FALLBACK":
            return "Roteirização alternativa · distância e duração estimadas"
        else:
            label = "Procedência não registrada"
        if result.get("metricas_estimadas") is True:
            label += " · métricas estimadas"
        return label

    def _route_alternatives_panel(self, route, allow_recommendation=False, allow_selection=False):
        alternatives = route.get("alternativas") or []
        if not alternatives:
            return ft.Column([
                ft.Text("Nenhuma alternativa de rota disponível.", color=ft.Colors.GREY_700),
                ft.Text(self._route_provenance_label(route), size=12, color=ft.Colors.GREY_700),
            ], spacing=4)

        controls = [ft.Text("Alternativas de rota", weight=ft.FontWeight.BOLD, size=16)]
        equivalent = route.get("alternativas_equivalentes") and len({
            (alternative.get("procedencia"), alternative.get("metricas_estimadas")) for alternative in alternatives
        }) == 1
        if equivalent:
            controls.append(ft.Text("As opções mais rápida e mais curta resultaram equivalentes.", color=ft.Colors.GREY_700))

        route_entries_by_id = {
            entry.get("id"): entry
            for entry in route.get("entregas") or []
            if entry.get("id") is not None
        }
        cards = []
        selected = next((alternative for alternative in alternatives if alternative.get("selecionada")), None)
        display = [selected or alternatives[0]] if equivalent else alternatives
        for alternative in display:
            criterion = alternative.get("criterio", "").replace("MAIS_", "Mais ").title()
            duration = float(alternative.get("duracao_prevista") or 0) * 60
            distance = float(alternative.get("distancia_prevista") or 0)
            sequence = alternative.get("sequencia") or []
            labels = []
            for position, route_entry_id in enumerate(sequence, start=1):
                route_entry = route_entries_by_id.get(route_entry_id) or {}
                cliente = route_entry.get("cliente") or {}
                cliente_nome = cliente.get("nome") if isinstance(cliente, dict) else None
                labels.append(f"{position}. {cliente_nome or f'Parada {position}'}")
            details = [
                ft.Text(criterion, weight=ft.FontWeight.BOLD),
                ft.Text(f"Previsão: {duration:.0f} min · {distance:.2f} km"),
                ft.Text(self._route_provenance_label(alternative), size=12, color=ft.Colors.GREY_700),
                ft.Text(f"Sequência: {' → '.join(labels) if labels else '-'}", size=12),
            ]
            if alternative.get("recomendada"):
                details.append(ft.Text("Recomendada pelo gestor", color=ft.Colors.INDIGO, weight=ft.FontWeight.BOLD))
            if alternative.get("selecionada"):
                details.append(ft.Text("Rota selecionada", color=ft.Colors.GREEN, weight=ft.FontWeight.BOLD))
            if allow_recommendation and not route.get("alternativa_escolhida_id") and not alternative.get("recomendada"):
                details.append(ft.OutlinedButton(
                    "Recomendar esta alternativa",
                    on_click=lambda _, criterion=alternative.get("criterio"): self._recommend_route_alternative(route, criterion),
                ))
            if allow_selection and not route.get("alternativa_escolhida_id"):
                details.append(ft.FilledButton(
                    "Escolher esta alternativa",
                    on_click=lambda _, alternative_id=alternative.get("id"): self._select_route_alternative(route, alternative_id),
                ))
            cards.append(ft.Container(
                ft.Column(details, spacing=8, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                padding=14,
                border_radius=12,
                bgcolor=ft.Colors.INDIGO_50 if alternative.get("selecionada") else ft.Colors.WHITE,
                border=ft.border.all(1, ft.Colors.INDIGO_200 if alternative.get("selecionada") else ft.Colors.GREY_300),
            ))
        controls.extend(cards)
        return ft.Column(controls, spacing=8, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

    def _recommend_route_alternative(self, route, criterion):
        try:
            self.api.recommend_route_alternative(route["id"], criterion)
            self.routes_view()
        except ApiError as exc:
            self.notify(str(exc), True)

    def _select_route_alternative(self, route, alternative_id):
        try:
            self.api.select_route_alternative(route["id"], alternative_id)
            self.driver_route_view(route["id"])
        except ApiError as exc:
            self.notify(str(exc), True)

    def deliveries_view(self, offset=0, status_filter=""):
        page_size = 10
        try:
            if self.user["perfil"] == "MOTORISTA":
                path = "/entregas/minhas"
            else:
                params = [f"limit={page_size}", f"offset={offset}"]
                if status_filter:
                    params.append(f"status={status_filter}")
                path = "/entregas?" + "&".join(params)
            deliveries = self.api.request("GET", path)
            if self.user["perfil"] == "MOTORISTA" and status_filter:
                deliveries = [item for item in deliveries if item["status"] == status_filter]
            status_dropdown = ft.Dropdown(
                label="Status",
                value=status_filter or None,
                options=[self.option(value) for value in [
                    "AGUARDANDO_COLETA", "COLETADA", "EM_ROTA",
                    "ENTREGUE", "NAO_ENTREGUE", "CANCELADA",
                ]],
            )
            rows = []
            for item in deliveries:
                status = item["status"]
                actions = []
                if self.user["perfil"] in ("ADMIN", "GESTOR", "MOTORISTA"):
                    actions.append(ft.PopupMenuButton(
                        icon=ft.Icons.EDIT,
                        tooltip="Atualizar status",
                        items=[
                            ft.PopupMenuItem(
                                content=ft.Text(value.replace("_", " ").title()),
                                on_click=lambda _, delivery_id=item["id"], new_status=value:
                                    self.update_status(delivery_id, new_status),
                            )
                            for value in ["AGUARDANDO_COLETA", "COLETADA", "EM_ROTA",
                                          "NAO_ENTREGUE", "CANCELADA"]
                        ],
                    ))
                    actions.append(ft.IconButton(
                        ft.Icons.EDIT_NOTE, tooltip="Editar entrega",
                        on_click=lambda _, delivery=item: self.delivery_dialog(delivery),
                    ))
                    if self.user["perfil"] != "MOTORISTA":
                        actions.append(ft.IconButton(
                            ft.Icons.DELETE, tooltip="Excluir entrega",
                            icon_color=ft.Colors.RED_700,
                            on_click=lambda _, delivery=item: self.confirm_delete_delivery(delivery),
                        ))
                    actions.append(ft.IconButton(
                        ft.Icons.DONE_ALL, tooltip="Comprovar e concluir",
                        on_click=lambda _, delivery_id=item["id"]: self.receipt_dialog(delivery_id),
                    ))
                    actions.append(ft.IconButton(
                        ft.Icons.REPORT_PROBLEM, tooltip="Ocorrências",
                        on_click=lambda _, delivery=item: self.incidents_dialog(delivery),
                    ))
                    actions.append(ft.IconButton(
                        ft.Icons.HISTORY, tooltip="Histórico",
                        on_click=lambda _, delivery=item: self.delivery_history_dialog(delivery),
                    ))
                rows.append(ft.ListTile(
                    leading=ft.Icon(ft.Icons.LOCAL_SHIPPING, color=STATUS_COLORS.get(status)),
                    title=ft.Text(f'Entrega #{item["id"]} · Pedido #{item["pedido_id"]}'),
                    subtitle=ft.Text(
                        f'{self.status_label(status)} · Previsão: {self._format_iso_datetime(item.get("previsao_entrega"))}'
                    ),
                    trailing=ft.Row(actions, tight=True),
                ))
            self.content.controls = [
                self.header_bar("Entregas", f"{len(deliveries)} registro(s)", [
                    ft.FilledButton("Nova entrega", icon=ft.Icons.ADD,
                                    visible=self.user["perfil"] != "MOTORISTA",
                                    on_click=lambda _: self.delivery_dialog()),
                    self.page_controls(
                        lambda _: self.deliveries_view(max(0, offset - page_size), status_filter),
                        lambda _: self.deliveries_view(offset + page_size, status_filter),
                        can_previous=offset > 0,
                        can_next=len(deliveries) == page_size and self.user["perfil"] != "MOTORISTA",
                    ),
                ]),
                self.filter_bar(
                    status_dropdown,
                    ft.IconButton(
                        ft.Icons.SEARCH,
                        tooltip="Filtrar",
                        on_click=lambda _: self.deliveries_view(0, status_dropdown.value or ""),
                    ),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.deliveries_view()),
                ),
                self.listing_panel(rows, "Nenhuma entrega encontrada."),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def routes_view(self, offset=0, status_filter=""):
        page_size = 10
        try:
            params = [f"limit={page_size}", f"offset={offset}"]
            if status_filter:
                params.append(f"status={status_filter}")
            routes = self.api.request("GET", "/rotas?" + "&".join(params))
            status_dropdown = ft.Dropdown(
                label="Status",
                value=status_filter or None,
                options=[self.option(value) for value in self.route_status_options()],
            )
            rows = []
            if self.user["perfil"] == "MOTORISTA":
                for item in routes:
                    rows.append(self._driver_route_panel(item))
            else:
                for item in routes:
                    status = item["status"]
                    actions = [
                        ft.IconButton(
                            ft.Icons.INFO,
                            tooltip="Detalhes da rota",
                            on_click=lambda _, rota=item: self.route_details_dialog(rota),
                        ),
                        ft.IconButton(
                            ft.Icons.PLAY_ARROW,
                            tooltip="Iniciar rota",
                            visible=self.user["perfil"] != "MOTORISTA",
                            disabled=status in {"EM_EXECUCAO", "FINALIZADA", "CANCELADA"},
                            on_click=lambda _, rota=item: self.change_route_status(rota, "EM_EXECUCAO"),
                        ),
                        ft.IconButton(
                            ft.Icons.PAUSE,
                            tooltip="Pausar rota",
                            visible=self.user["perfil"] != "MOTORISTA",
                            disabled=status != "EM_EXECUCAO",
                            on_click=lambda _, rota=item: self.change_route_status(rota, "PAUSADA", event="PAUSA", observation="Pausada pela interface"),
                        ),
                        ft.IconButton(
                            ft.Icons.PLAY_ARROW,
                            tooltip="Retomar rota",
                            visible=self.user["perfil"] != "MOTORISTA",
                            disabled=status != "PAUSADA",
                            on_click=lambda _, rota=item: self.change_route_status(rota, "EM_EXECUCAO", event="RETOMADA", observation="Retomada pela interface"),
                        ),
                        ft.IconButton(
                            ft.Icons.DONE,
                            tooltip="Concluir rota",
                            visible=self.user["perfil"] != "MOTORISTA",
                            disabled=status not in {"EM_EXECUCAO", "PAUSADA", "PRONTA"},
                            on_click=lambda _, rota=item: self.change_route_status(rota, "FINALIZADA"),
                        ),
                        ft.IconButton(
                            ft.Icons.CANCEL,
                            tooltip="Cancelar rota",
                            visible=self.user["perfil"] != "MOTORISTA",
                            disabled=status in {"FINALIZADA", "CANCELADA"},
                            on_click=lambda _, rota=item: self.change_route_status(rota, "CANCELADA"),
                        ),
                    ]
                    rows.append(ft.ListTile(
                        leading=ft.Icon(ft.Icons.TRIP_ORIGIN, color=ft.Colors.PURPLE),
                        title=ft.Text(f'{item["nome"]} · {status.replace("_", " ")}'),
                        subtitle=ft.Text(
                            f'Veículo: {item["veiculo_id"] or "-"} · Motorista: {item["motorista_id"] or "-"} '
                            f'· Entregas: {len(item.get("entregas") or [])} · Progresso: {item.get("progresso_percentual") or 0}%'
                        ),
                        trailing=ft.Row(actions, tight=True),
                    ))
            self.content.controls = [
                self.header_bar("Rotas", f"{len(routes)} rota(s)", [
                    self.page_controls(
                        lambda _: self.routes_view(max(0, offset - page_size), status_filter),
                        lambda _: self.routes_view(offset + page_size, status_filter),
                        can_previous=offset > 0,
                        can_next=len(routes) == page_size,
                    ),
                ]),
                self.filter_bar(
                    status_dropdown,
                    ft.IconButton(
                        ft.Icons.SEARCH,
                        tooltip="Filtrar",
                        on_click=lambda _: self.routes_view(0, status_dropdown.value or ""),
                    ),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.routes_view()),
                    ft.FilledButton("Mostrar todos", on_click=lambda _: self._clear_route_selection(), visible=bool(self.selected_marker_id or self.selected_route_id)),
                ),
                self.listing_panel(rows, "Nenhuma rota encontrada."),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def route_status_options(self):
        return [
            "PLANEJADA", "AGUARDANDO_MOTORISTA", "AGUARDANDO_VEICULO",
            "PRONTA", "EM_EXECUCAO", "PAUSADA", "FINALIZADA", "CANCELADA",
        ]

    def _load_client_lookup(self, orders):
        if not orders:
            return {}, {}
        clients = self.api.request("GET", "/clientes")
        clients_by_id = {client["id"]: client for client in clients}
        addresses_by_client = {}
        for order in orders:
            client_id = order.get("cliente_id")
            if client_id is None or client_id in addresses_by_client:
                continue
            addresses_by_client[client_id] = self.api.request("GET", f"/clientes/{client_id}/enderecos")
        return clients_by_id, addresses_by_client

    def change_route_status(self, route, new_status, progress=None, event=None, observation=None, stay_in_view=False):
        try:
            payload = {"status": new_status}
            if new_status == "EM_EXECUCAO":
                payload.update({"evento": event or "PARTIDA", "observacao": observation or "Iniciada pela interface"})
            elif new_status == "PAUSADA":
                payload.update({"evento": event or "PAUSA", "observacao": observation or "Pausada pela interface"})
            elif new_status == "FINALIZADA":
                payload.update({"evento": event or "FINALIZADA", "observacao": observation or "Concluída pela interface"})
            elif new_status == "CANCELADA":
                payload.update({"evento": event or "FINALIZADA", "observacao": observation or "Cancelada pela interface"})
            if progress is not None:
                payload["progresso_percentual"] = max(0, min(100, int(progress)))
            self.api.request("PATCH", f"/rotas/{route['id']}/status", json=payload)
            self.notify("Status da rota atualizado.")
            if self.user.get("perfil") == "MOTORISTA":
                if new_status == "EM_EXECUCAO":
                    self._sync_driver_tracking({**route, "status": new_status})
                else:
                    self._sync_driver_tracking({**route, "status": new_status})
            # Se called from driver_route_view, recarrega a tela; caso contrário, volta para rotas_view
            if stay_in_view:
                self.driver_route_view(route.get("id"), loading_confirmed=False)
            else:
                self.routes_view()
        except ApiError as exc:
            self.notify(str(exc), True)

    def delivery_management_view(self):
        try:
            orders = self.api.request("GET", "/pedidos?limit=100&offset=0")
            organizations = self.api.request("GET", "/organizacoes?limit=100&offset=0")
            vehicles = self.api.request("GET", "/veiculos?limit=100&offset=0")
            users = self.api.request("GET", "/usuarios?limit=100&offset=0")
        except ApiError as exc:
            self.notify(str(exc), True)
            return

        available_orders = [item for item in orders if item.get("status") not in {"CANCELADO", "FINALIZADO"}]

        clients_by_id, addresses_by_client = {}, {}
        try:
            clients_by_id, addresses_by_client = self._load_client_lookup(available_orders)
        except Exception:
            pass

        self._render_delivery_management(
            available_orders, organizations, vehicles, users, clients_by_id, addresses_by_client, {},
        )

    def _render_delivery_management(
        self, orders, organizations, vehicles, users, clients_by_id, addresses_by_client, pickup_addresses,
        *, driver_value=None, vehicle_value=None,
    ):
        available_orders = orders
        selected_order_ids = self.delivery_management_selection.get("pedido_ids", [])

        def refresh_selection():
            self._render_delivery_management(
                orders, organizations, vehicles, users, clients_by_id, addresses_by_client, pickup_addresses,
                driver_value=driver_dropdown.value, vehicle_value=vehicle_dropdown.value,
            )

        def principal_address_for(organization):
            org_id = organization["id"]
            if org_id not in pickup_addresses:
                addresses = self.api.request("GET", f"/organizacoes/{org_id}/enderecos")
                pickup_addresses[org_id] = next(
                    (item for item in addresses if item["id"] == organization.get("endereco_id")), None,
                )
            return pickup_addresses[org_id]

        order_checkboxes = []
        for order in available_orders:
            address_label = "Endereço não cadastrado"
            cliente_nome = "Cliente"
            client_id = order.get("cliente_id")
            if client_id is not None and client_id in clients_by_id:
                client = clients_by_id[client_id]
                cliente_nome = client.get("nome") or "Cliente"
                addresses = addresses_by_client.get(client_id, [])
                address = next((item for item in addresses if item["id"] == order.get("endereco_entrega_id")), None)
                if address:
                    address_label = f"{address.get('logradouro', '')}, {address.get('numero', '')} - {address.get('bairro', '')}, {address.get('cidade', '')}"
            priority = order.get("prioridade") or order.get("priority")
            order_checkboxes.append(
                ft.Container(
                    ft.Column([
                        ft.Checkbox(
                            label=f"Pedido #{order['id']} · {order.get('numero_pedido') or '-'}",
                            value=(order['id'] in selected_order_ids),
                            active_color=ft.Colors.BLUE_900,
                            on_change=lambda e, order_id=order["id"]: self._toggle_delivery_order(
                                order_id, e.control.value, refresh_selection,
                            ),
                        ),
                        ft.Text(cliente_nome, weight=ft.FontWeight.W_600),
                        ft.Text(address_label, color=ft.Colors.GREY_800),
                        ft.Text(
                            " · ".join(filter(None, (
                                self.status_label(order.get("status")),
                                f"Prioridade: {self.status_label(priority)}" if priority else None,
                            ))), size=12, color=ft.Colors.GREY_700,
                        ),
                    ], spacing=4, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    padding=ft.padding.only(left=8, right=8, bottom=8),
                    border=ft.border.only(bottom=ft.BorderSide(1, ft.Colors.BLUE_GREY_100)),
                )
            )

        selected_orders = [order for order in available_orders if order["id"] in selected_order_ids]
        selected_order_org_ids = {order.get("organizacao_id") for order in selected_orders if order.get("organizacao_id") is not None}
        detected_org_id = None
        detected_org = None
        if len(selected_order_org_ids) == 1:
            detected_org_id = next(iter(selected_order_org_ids))
            detected_org = next((org for org in organizations if org["id"] == detected_org_id), None)

        driver_options = [self.option(str(item["id"]), item["nome"]) for item in users if item.get("perfil") == "MOTORISTA" and item.get("ativo")]
        vehicle_options = [self.option(str(item["id"]), f"{item.get('placa')} · {item.get('modelo')}") for item in vehicles if item.get("ativo")]
        driver_dropdown = ft.Dropdown(label="Motorista", options=driver_options, value=driver_value)
        vehicle_dropdown = ft.Dropdown(label="Veículo", options=vehicle_options, value=vehicle_value)

        def generate_route():
            pedido_ids = self.delivery_management_selection.get("pedido_ids") or []
            if not pedido_ids:
                self.notify("Selecione ao menos um pedido para gerar a rota.", True)
                return

            org_ids = []
            for pedido_id in pedido_ids:
                order = next((item for item in orders if item["id"] == pedido_id), None)
                if not order:
                    self.notify(f"Pedido {pedido_id} não encontrado.", True)
                    return
                if order.get("organizacao_id") is None:
                    self.notify(f"Pedido #{pedido_id} está sem organização vinculada. Vincule o pedido antes de gerar a rota.", True)
                    return
                if order.get("endereco_entrega_id") is None:
                    self.notify(f"Pedido #{pedido_id} precisa de endereço de entrega válido antes de entrar em rota.", True)
                    return
                org_ids.append(order["organizacao_id"])

            unique_org_ids = set(org_ids)
            if len(unique_org_ids) != 1:
                self.notify("Os pedidos selecionados pertencem a pontos de coleta diferentes. Gere uma rota para cada organização.", True)
                return

            org_id = next(iter(unique_org_ids))
            organization = next((item for item in organizations if item["id"] == org_id), None)
            if organization is None:
                self.notify("Organização detectada não foi encontrada.", True)
                return
            if organization.get("endereco_id") is None:
                self.notify("A organização selecionada não possui um endereço principal geocodificado.", True)
                return
            # Recheck the collection point before submitting a write.
            pickup_addresses.pop(org_id, None)
            principal_address = principal_address_for(organization)
            if principal_address is None or principal_address.get("latitude") is None or principal_address.get("longitude") is None:
                self.notify("A organização selecionada não possui um endereço principal geocodificado.", True)
                return

            payload = {
                "nome": self._generated_route_name(),
                "descricao": "Rota gerada a partir da Gestão de Entregas",
                "organizacao_id": int(org_id),
                "pedido_ids": pedido_ids,
                "motorista_id": int(driver_dropdown.value) if driver_dropdown.value else None,
                "veiculo_id": int(vehicle_dropdown.value) if vehicle_dropdown.value else None,
                "status": "OTIMIZANDO",
            }
            self.generated_route = self.api.request("POST", "/rotas/gerar", json=payload)
            try:
                self.generated_route = self.api.request("GET", f"/rotas/{self.generated_route['id']}")
            except ApiError:
                self.notify("Rota criada. Os detalhes atualizados estarão na lista de rotas quando a API responder.")
            else:
                self.notify("Rota gerada com sucesso.")
            self.delivery_management_view()

        def generate(_):
            if generate_button.disabled:
                return
            generate_button.disabled = True
            generate_progress.visible = True
            self.page.update()
            try:
                generate_route()
            except ApiError as exc:
                self.notify(str(exc), True)
            finally:
                generate_button.disabled = False
                generate_progress.visible = False
                self.page.update()

        generate_button = ft.FilledButton(
            "Gerar rota", icon=ft.Icons.ROUTE, on_click=generate, disabled=not bool(selected_order_ids),
        )
        generate_progress = ft.Column([
            ft.ProgressBar(),
            ft.Text("Gerando rota. A primeira consulta ao servidor pode levar alguns segundos.", size=12),
        ], spacing=6, visible=False)

        route_details = []
        if self.generated_route:
            route = self.generated_route
            route_details = [
                ft.Text(route.get("nome") or "Rota gerada", weight=ft.FontWeight.BOLD, size=20),
                ft.Text(f"ID da rota: {route.get('id') or '-'}"),
                ft.Text(f"Status: {route.get('status', '-').replace('_', ' ')}"),
                ft.Text(f"Quantidade de entregas: {len(route.get('entregas') or [])}"),
                ft.Text(f"Distância prevista: {route.get('distancia_prevista') or '-'} km"),
                ft.Text(f"Duração prevista: {route.get('duracao_prevista') or '-'} h"),
                ft.Text(f"Progresso: {route.get('progresso_percentual') or 0}%"),
                ft.Text(f"Organização: {route.get('organizacao_id') or '-'}"),
                ft.Text(f"Origem: {route.get('origem_endereco_id') or '-'}"),
                ft.Text(f"Motorista: {route.get('motorista_id') or '-'}"),
                ft.Text(f"Veículo: {route.get('veiculo_id') or '-'}"),
                ft.Text(f"Observações: {route.get('observacoes') or '-'}"),
                self._route_alternatives_panel(route, allow_recommendation=True),
                ft.Divider(),
                ft.FilledButton("Ver rotas", on_click=lambda _: self.routes_view()),
            ]
        else:
            route_details = [
                ft.Text("Resumo da rota", weight=ft.FontWeight.BOLD, size=20),
                ft.Text("Nenhuma rota gerada ainda."),
            ]

        origin_summary = "-"
        if detected_org is not None:
            try:
                principal_address = principal_address_for(detected_org)
                if principal_address:
                    origin_summary = (
                        f"{principal_address.get('logradouro', '')}, {principal_address.get('numero', '')} - "
                        f"{principal_address.get('bairro', '')}, {principal_address.get('cidade', '')}/{principal_address.get('estado', '')}"
                    )
            except Exception:
                origin_summary = "-"

        summary_panel = ft.Column([
            ft.Text("Resumo da seleção", weight=ft.FontWeight.BOLD, size=20),
            ft.Text(f"Pedidos selecionados: {len(selected_orders)}"),
            *[ft.Text(f"• Pedido #{order['id']} — {order.get('numero_pedido') or '-'}") for order in selected_orders],
            ft.Divider(),
            ft.Text("Ponto de coleta detectado", weight=ft.FontWeight.BOLD),
            ft.Text(f"Organização: {detected_org.get('nome') if detected_org else 'Nenhuma organização detectada.'}"),
            ft.Text(f"Origem: {origin_summary}"),
            ft.Text(f"Pedidos: {len(selected_orders)}"),
        ], spacing=8, tight=True)

        self.content.controls = [
            self.header_bar("Gestão de Entregas", "Planeje rotas a partir dos pedidos disponíveis"),
            ft.Container(
                ft.ResponsiveRow([
                    ft.Column([
                        ft.Text("Pedidos disponíveis", weight=ft.FontWeight.BOLD, size=18),
                        ft.Container(
                            ft.Column(
                                order_checkboxes or [ft.Text("Nenhum pedido disponível.")],
                                spacing=6,
                                scroll=ft.ScrollMode.AUTO,
                                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                            ),
                            padding=12,
                            border_radius=14,
                            bgcolor=ft.Colors.WHITE,
                            shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
                            height=420,
                        ),
                        ft.Row([
                            ft.FilledButton("Selecionar todos", on_click=lambda _: self._select_all_orders(
                                available_orders, refresh_selection,
                            )),
                            ft.OutlinedButton("Limpar seleção", on_click=lambda _: self._clear_selected_orders(
                                refresh_selection,
                            )),
                        ], spacing=8, wrap=True),
                        ft.Divider(),
                        ft.Text("Atribuição opcional", weight=ft.FontWeight.BOLD, size=18),
                        ft.ResponsiveRow([
                            ft.Column([driver_dropdown], col={"xs": 12, "sm": 6},
                                      horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                            ft.Column([vehicle_dropdown], col={"xs": 12, "sm": 6},
                                      horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                        ], run_spacing=8),
                        ft.Divider(),
                        generate_button,
                        generate_progress,
                        ft.Text(
                            "Selecione ao menos um pedido para habilitar a geração de rota." if not selected_order_ids else "",
                            color=ft.Colors.ORANGE_700,
                        ),
                    ], spacing=12, col={"xs": 12, "md": 7},
                       horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    ft.Container(summary_panel, col={"xs": 12, "md": 5}, padding=16,
                                 border_radius=14, bgcolor=ft.Colors.INDIGO_50),
                ], spacing=20, run_spacing=16, vertical_alignment=ft.CrossAxisAlignment.START),
                padding=20,
            ),
            ft.Container(
                ft.Column(route_details, spacing=8),
                padding=20,
                border_radius=14,
                bgcolor=ft.Colors.WHITE,
                shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
            ),
        ]
        self.page.update()

    def _select_all_orders(self, available_orders, refresh=None):
        self.delivery_management_selection["pedido_ids"] = [order["id"] for order in available_orders]
        (refresh or self.delivery_management_view)()

    def _clear_selected_orders(self, refresh=None):
        self.delivery_management_selection["pedido_ids"] = []
        (refresh or self.delivery_management_view)()

    def route_details_dialog(self, route):
        progress = int(route.get("progresso_percentual") or 0)
        organization = route.get("organizacao") or {}
        driver = route.get("motorista") or {}
        vehicle = route.get("veiculo") or {}
        vehicle_label = "--"
        if vehicle:
            vehicle_label = " · ".join(filter(None, [
                f"{vehicle.get('marca', '')} {vehicle.get('modelo', '')}".strip(),
                vehicle.get("placa"),
            ])) or "--"
        content = ft.Column([
            ft.Text(f'Nome: {route["nome"]}'),
            ft.Text(f'Descrição: {route.get("descricao") or "-"}'),
            ft.Text(f'Status: {route["status"].replace("_", " ")}'),
            ft.Text(f'Veículo: {vehicle_label if vehicle else route.get("veiculo_id") or "--"}'),
            ft.Text(f'Motorista: {driver.get("nome") if driver else route.get("motorista_id") or "--"}'),
            ft.Text(f'Organização: {organization.get("nome") if organization else route.get("organizacao_id") or "--"}'),
            ft.Text(f'Entregas: {len(route.get("entregas") or [])}'),
            ft.Text(f'Data planejada: {self._format_iso_datetime(route.get("data_planejada"))}'),
            ft.Text(f'Data de início: {self._format_iso_datetime(route.get("data_inicio"))}'),
            ft.Text(f'Data de conclusão: {self._format_iso_datetime(route.get("data_conclusao"))}'),
            ft.Text(f'Progresso: {progress}%'),
            ft.ProgressBar(value=min(max(progress / 100, 0), 1), bar_height=8),
            self._route_alternatives_panel(route, allow_recommendation=True),
        ], tight=True)
        dialog = ft.AlertDialog(
            title=ft.Text(f'Rota #{route["id"]}'),
            content=content,
            actions=[
                ft.TextButton("Fechar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Iniciar", visible=self.user["perfil"] != "MOTORISTA" and route.get("status") not in {"EM_EXECUCAO", "FINALIZADA", "CANCELADA"}, disabled=not route.get("pode_iniciar", False), on_click=lambda _: (self.close_dialog(dialog), self.change_route_status(route, "EM_EXECUCAO"))),
                ft.FilledButton("Pausar", visible=self.user["perfil"] != "MOTORISTA" and route.get("status") == "EM_EXECUCAO", on_click=lambda _: (self.close_dialog(dialog), self.change_route_status(route, "PAUSADA", event="PAUSA", observation="Pausada pela interface"))),
                ft.FilledButton("Retomar", visible=self.user["perfil"] != "MOTORISTA" and route.get("status") == "PAUSADA", on_click=lambda _: (self.close_dialog(dialog), self.change_route_status(route, "EM_EXECUCAO", event="RETOMADA", observation="Retomada pela interface"))),
                ft.FilledButton("Concluir", visible=self.user["perfil"] != "MOTORISTA", on_click=lambda _: (self.close_dialog(dialog), self.change_route_status(route, "FINALIZADA"))),
                ft.FilledButton("Cancelar", visible=self.user["perfil"] != "MOTORISTA", on_click=lambda _: (self.close_dialog(dialog), self.change_route_status(route, "CANCELADA"))),
            ],
        )
        self.open_dialog(dialog)

    def vehicles_view(self, search="", offset=0):
        page_size = 10
        try:
            params = [f"limit={page_size}", f"offset={offset}"]
            if search.strip():
                params.append(f"busca={quote(search.strip())}")
            path = "/veiculos?" + "&".join(params)
            vehicles = self.api.request("GET", path)
            search_field = ft.TextField(
                label="Buscar veículo",
                value=search,
                prefix_icon=ft.Icons.SEARCH,
                on_submit=lambda event: self.vehicles_view(event.control.value),
            )
            rows = []
            for item in vehicles:
                actions = []
                if self.user["perfil"] in ("ADMIN", "GESTOR"):
                    actions.extend([
                        ft.IconButton(
                            ft.Icons.EDIT,
                            tooltip="Editar veículo",
                            on_click=lambda _, vehicle=item: self.vehicle_dialog(vehicle),
                        ),
                        ft.IconButton(
                            ft.Icons.DELETE,
                            tooltip="Excluir veículo",
                            icon_color=ft.Colors.RED_700,
                            on_click=lambda _, vehicle=item: self.confirm_delete_vehicle(vehicle),
                        ),
                    ])
                rows.append(ft.ListTile(
                    leading=ft.Icon(ft.Icons.DIRECTIONS_CAR, color=STATUS_COLORS.get(item["status"], ft.Colors.GREY)),
                    title=ft.Text(f'{item["placa"]} · {item["status"].replace("_", " ")}'),
                    subtitle=ft.Text(
                        f'{item["tipo"]} · {item["marca"]} {item["modelo"]} · {item["ano"]} · {item["cor"]} · '
                        f'{item["capacidade_carga"]} kg · {item["capacidade_volume"]} m³ · '
                        f'{"Ativo" if item["ativo"] else "Inativo"}'
                    ),
                    trailing=ft.Row(actions, tight=True),
                ))
            self.content.controls = [
                self.header_bar("Veículos", f"{len(vehicles)} veículo(s)", [
                    ft.FilledButton("Novo veículo", icon=ft.Icons.ADD,
                                    visible=self.user["perfil"] != "MOTORISTA",
                                    on_click=lambda _: self.vehicle_dialog()),
                    self.page_controls(
                        lambda _: self.vehicles_view(max(0, offset - page_size), search),
                        lambda _: self.vehicles_view(offset + page_size, search),
                        can_previous=offset > 0,
                        can_next=len(vehicles) == page_size,
                    ),
                ]),
                self.filter_bar(
                    search_field,
                    ft.IconButton(ft.Icons.SEARCH, tooltip="Buscar", on_click=lambda _: self.vehicles_view(search_field.value, 0)),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.vehicles_view()),
                ),
                self.listing_panel(rows, "Nenhum veículo encontrado."),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def vehicle_dialog(self, vehicle=None):
        try:
            users = self.api.request("GET", "/usuarios?limit=100&offset=0")
            organizations = self.api.request("GET", "/organizacoes?limit=100&offset=0") if self.user["perfil"] == "ADMIN" else []
        except ApiError as exc:
            self.notify(str(exc), True)
            return

        error_message = ft.Text("", color=ft.Colors.RED_700)
        license_plate = ft.TextField(label="Placa", value=(vehicle or {}).get("placa", ""))
        model = ft.TextField(label="Modelo", value=(vehicle or {}).get("modelo", ""))
        brand = ft.TextField(label="Marca", value=(vehicle or {}).get("marca", ""))
        year = ft.TextField(label="Ano", value=str((vehicle or {}).get("ano", "")))
        color = ft.TextField(label="Cor", value=(vehicle or {}).get("cor", ""))
        capacity_weight = ft.TextField(label="Capacidade de carga (kg)", value=str((vehicle or {}).get("capacidade_carga") or "0"))
        capacity_volume = ft.TextField(label="Capacidade de volume (m³)", value=str((vehicle or {}).get("capacidade_volume") or "0"))
        type_field = ft.Dropdown(
            label="Tipo",
            value=(vehicle or {}).get("tipo", "CARRO"),
            options=[self.option(value) for value in ["CARRO", "VAN", "UTILITARIO", "CAMINHAO", "CARRETA", "OUTRO"]],
        )
        status_field = ft.Dropdown(
            label="Status",
            value=(vehicle or {}).get("status", "DISPONIVEL"),
            options=[self.option(value) for value in ["DISPONIVEL", "EM_ROTTA", "MANUTENCAO"]],
        )
        mileage = ft.TextField(label="Quilometragem", value=str((vehicle or {}).get("quilometragem") or "0"))
        active = ft.Checkbox(label="Ativo", value=(vehicle or {}).get("ativo", True))
        driver = ft.Dropdown(
            label="Motorista",
            value=str((vehicle or {}).get("motorista_id")) if (vehicle or {}).get("motorista_id") else None,
            options=[self.option(item["id"], item["nome"]) for item in users if item["perfil"] == "MOTORISTA" and item["ativo"]],
        )
        organization = ft.Dropdown(
            label="Organização",
            value=str((vehicle or {}).get("organizacao_id")) if (vehicle or {}).get("organizacao_id") else None,
            options=[self.option(item["id"], item["nome"]) for item in organizations],
            visible=self.user["perfil"] == "ADMIN",
        )

        def save(_):
            fields_to_validate = [license_plate, model, brand, year, color, capacity_weight, capacity_volume, mileage]
            if self.user["perfil"] == "ADMIN":
                fields_to_validate.append(organization)
            self.clear_errors(*fields_to_validate, driver)
            errors = []
            valid = all([
                self.require_text(license_plate, "Informe a placa do veículo.", 5),
                self.require_text(model, "Informe o modelo.", 2),
                self.require_text(brand, "Informe a marca.", 2),
                self.require_text(year, "Informe o ano.", 4),
                self.require_text(color, "Informe a cor.", 2),
                self.validate_positive_number(capacity_weight, "Informe a carga maior ou igual a zero."),
                self.validate_positive_number(capacity_volume, "Informe o volume maior ou igual a zero."),
                self.validate_positive_number(mileage, "Informe uma quilometragem maior ou igual a zero.", allow_zero=True),
            ])
            if not self.require_text(license_plate, "Informe a placa do veículo.", 5):
                errors.append("Placa: informe a placa do veículo.")
            if not self.require_text(model, "Informe o modelo.", 2):
                errors.append("Modelo: informe o modelo.")
            if not self.require_text(brand, "Informe a marca.", 2):
                errors.append("Marca: informe a marca.")
            if not self.require_text(year, "Informe o ano.", 4):
                errors.append("Ano: informe o ano.")
            if not self.require_text(color, "Informe a cor.", 2):
                errors.append("Cor: informe a cor.")
            if not self.validate_positive_number(capacity_weight, "Informe a carga maior ou igual a zero."):
                errors.append("Capacidade de carga: informe um valor maior ou igual a zero.")
            if not self.validate_positive_number(capacity_volume, "Informe o volume maior ou igual a zero."):
                errors.append("Capacidade de volume: informe um valor maior ou igual a zero.")
            if not self.validate_positive_number(mileage, "Informe uma quilometragem maior ou igual a zero.", allow_zero=True):
                errors.append("Quilometragem: informe um valor maior ou igual a zero.")
            if self.user["perfil"] == "ADMIN" and organization.visible and not organization.value:
                self.set_error(organization, "Selecione a organização.")
                errors.append("Organização: selecione a organização.")
                valid = False
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            try:
                payload = {
                    "placa": license_plate.value.strip(),
                    "modelo": model.value.strip(),
                    "marca": brand.value.strip(),
                    "ano": int(year.value),
                    "cor": color.value.strip(),
                    "capacidade_carga": self.money(capacity_weight.value),
                    "capacidade_volume": self.money(capacity_volume.value),
                    "tipo": type_field.value,
                    "status": status_field.value,
                    "quilometragem": int(mileage.value),
                    "ativo": active.value,
                    "motorista_id": int(driver.value) if driver.value else None,
                }
                if self.user["perfil"] == "ADMIN":
                    payload["organizacao_id"] = int(organization.value) if organization.value else None
                if vehicle:
                    self.api.request("PUT", f'/veiculos/{vehicle["id"]}', json=payload)
                    message = "Veículo atualizado."
                else:
                    self.api.request("POST", "/veiculos", json=payload)
                    message = "Veículo cadastrado."
                self.close_dialog(dialog)
                self.notify(message)
                self.vehicles_view()
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return
            except ValueError:
                self.notify("Informe valores numéricos válidos para ano, carga, volume e quilometragem.", True)

        dialog = ft.AlertDialog(
            title=ft.Text("Editar veículo" if vehicle else "Novo veículo"),
            content=ft.Column([
                error_message,
                license_plate, model, brand, year, color,
                capacity_weight, capacity_volume, type_field, status_field, mileage,
                driver, organization if self.user["perfil"] == "ADMIN" else ft.Row(),
                active,
            ], tight=True, width=440, height=420, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                     ft.FilledButton("Salvar", on_click=save)],
        )
        self.open_dialog(dialog)

    def confirm_delete_vehicle(self, vehicle):
        def delete(_):
            try:
                self.api.request("DELETE", f'/veiculos/{vehicle["id"]}')
                self.close_dialog(dialog)
                self.notify("Veículo excluído.")
                self.vehicles_view()
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir veículo"),
            content=ft.Text(f'Deseja excluir o veículo {vehicle["placa"]} ({vehicle["modelo"]})?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)

    def update_status(self, delivery_id, status):
        try:
            self.api.request("PATCH", f"/entregas/{delivery_id}/status",
                             json={"status": status, "observacao": "Atualizado pelo aplicativo"})
            self.notify("Status atualizado.")
            self.deliveries_view()
        except ApiError as exc:
            self.notify(str(exc), True)

    def confirm_delete_delivery(self, delivery):
        def delete(_):
            try:
                self.api.request("DELETE", f'/entregas/{delivery["id"]}')
                self.close_dialog(dialog)
                self.notify("Entrega excluída.")
                self.deliveries_view()
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir entrega"),
            content=ft.Text(f'Deseja excluir a entrega #{delivery["id"]}?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)

    def delivery_dialog(self, delivery=None):
        try:
            orders = self.api.request("GET", "/pedidos")
            users = self.api.request("GET", "/usuarios")
            clients = self.api.request("GET", "/clientes")
            addresses = []
            for client in clients:
                for address in self.api.request("GET", f'/clientes/{client["id"]}/enderecos'):
                    label = f'{client["nome"]} - {address["logradouro"]}, {address["numero"]} ({address["tipo"]})'
                    addresses.append({"id": address["id"], "label": label})
        except ApiError as exc:
            self.notify(str(exc), True)
            return
        error_message = ft.Text("", color=ft.Colors.RED_700)

        order = ft.Dropdown(
            label="Pedido",
            value=str(delivery["pedido_id"]) if delivery else None,
            options=[self.option(item["id"], item["numero_pedido"]) for item in orders if item["status"] != "CANCELADO"],
        )
        driver = ft.Dropdown(
            label="Motorista",
            value=str(delivery["entregador_id"]) if delivery and delivery["entregador_id"] else None,
            options=[self.option(item["id"], item["nome"]) for item in users if item["perfil"] == "MOTORISTA" and item["ativo"]],
        )
        origin = ft.Dropdown(
            label="Endereço de origem",
            value=str(delivery["endereco_origem_id"]) if delivery else None,
            options=[self.option(item["id"], item["label"]) for item in addresses],
        )
        destination = ft.Dropdown(
            label="Endereço de destino",
            value=str(delivery["endereco_destino_id"]) if delivery else None,
            options=[self.option(item["id"], item["label"]) for item in addresses],
        )
        due = ft.TextField(
            label="Previsão de entrega",
            value=(delivery or {}).get("previsao_entrega") or "",
            hint_text="YYYY-MM-DDTHH:MM:SS",
        )
        notes = ft.TextField(label="Observações", value=(delivery or {}).get("observacoes") or "", multiline=True)

        def save(_):
            self.clear_errors(order, origin, destination, due)
            errors = []
            valid = True
            if not self.require_dropdown(order, "Selecione o pedido."):
                errors.append("Pedido: selecione um pedido.")
                valid = False
            if not self.require_dropdown(origin, "Selecione o endereço de origem."):
                errors.append("Origem: selecione um endereço de origem.")
                valid = False
            if not self.require_dropdown(destination, "Selecione o endereço de destino."):
                errors.append("Destino: selecione um endereço de destino.")
                valid = False
            if origin.value and destination.value and origin.value == destination.value:
                self.set_error(destination, "Origem e destino devem ser diferentes.")
                errors.append("Destino: origem e destino devem ser diferentes.")
                valid = False
            if due.value.strip():
                try:
                    datetime.fromisoformat(due.value.strip())
                except ValueError:
                    self.set_error(due, "Use o formato YYYY-MM-DDTHH:MM:SS.")
                    errors.append("Previsão: use o formato YYYY-MM-DDTHH:MM:SS.")
                    valid = False
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            payload = {
                "pedido_id": int(order.value),
                "entregador_id": int(driver.value) if driver.value else None,
                "endereco_origem_id": int(origin.value),
                "endereco_destino_id": int(destination.value),
                "previsao_entrega": due.value.strip() or None,
                "observacoes": notes.value.strip() or None,
            }
            try:
                if delivery:
                    self.api.request("PUT", f'/entregas/{delivery["id"]}', json=payload)
                    message = "Entrega atualizada."
                else:
                    self.api.request("POST", "/entregas", json=payload)
                    message = "Entrega cadastrada."
                self.close_dialog(dialog)
                self.notify(message)
                self.deliveries_view()
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Editar entrega" if delivery else "Nova entrega"),
            content=ft.Column([error_message, order, driver, origin, destination, due, notes], tight=True, width=460, height=420, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                     ft.FilledButton("Salvar", on_click=save)],
        )
        self.open_dialog(dialog)

    def receipt_dialog(self, delivery_id, return_route_id=None):
        receipt = None
        active_route_flow = return_route_id is not None
        if not active_route_flow:
            try:
                receipt = self.api.request("GET", f"/entregas/{delivery_id}/comprovante")
            except ApiError:
                receipt = None
        error_message = ft.Text("", color=ft.Colors.RED_700)
        name = ft.TextField(label="Nome do recebedor", value=(receipt or {}).get("nome_recebedor", ""))
        document = ft.TextField(label="Documento", value=(receipt or {}).get("documento_recebedor", ""))
        note = ft.TextField(label="Observação", value=(receipt or {}).get("observacao") or "", multiline=True)

        def save(_):
            self.clear_errors(name, document)
            errors = []
            valid = True
            if not self.require_text(name, "Informe pelo menos 2 caracteres.", 2):
                errors.append("Nome do recebedor: informe pelo menos 2 caracteres.")
                valid = False
            if document.value and not self.require_text(document, "Informe pelo menos 3 caracteres.", 3):
                errors.append("Documento: informe pelo menos 3 caracteres.")
                valid = False
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            try:
                payload = {
                    "nome_recebedor": name.value,
                    "documento_recebedor": (document.value or "").strip() or None,
                    "observacao": (note.value or "").strip() or None,
                }
                if active_route_flow:
                    self.api.request("POST", f"/entregas/{delivery_id}/concluir", json=payload)
                    message = "Entrega concluída com comprovante."
                elif receipt:
                    self.api.request("PUT", f"/entregas/{delivery_id}/comprovante", json=payload)
                    message = "Comprovante atualizado."
                else:
                    self.api.request("POST", f"/entregas/{delivery_id}/comprovante", json=payload)
                    self.api.request("PATCH", f"/entregas/{delivery_id}/status",
                                     json={"status": "ENTREGUE", "observacao": "Entrega confirmada"})
                    message = "Entrega concluída com comprovante."
                self.close_dialog(dialog)
                self.notify(message)
                self._refresh_after_delivery_action(return_route_id)
            except ApiError as exc:
                # mantém diálogo aberto com os valores e exibe feedback inline
                error_message.value = str(exc)
                self.page.update()
                return

        def delete(_):
            try:
                self.api.request("DELETE", f"/entregas/{delivery_id}/comprovante")
                self.close_dialog(dialog)
                self.notify("Comprovante excluído.")
                self._refresh_after_delivery_action(return_route_id)
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return

        actions = [ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog))]
        if receipt:
            actions.append(ft.TextButton("Excluir", on_click=delete))
        actions.append(ft.FilledButton("Salvar", on_click=save))
        dialog = ft.AlertDialog(
            title=ft.Text("Editar comprovante" if receipt else "Comprovante de entrega"),
            content=ft.Column([error_message, name, document, note], tight=True, width=360, height=360, scroll=ft.ScrollMode.AUTO),
            actions=actions,
        )
        self.open_dialog(dialog)

    def _refresh_after_delivery_action(self, return_route_id=None):
        if return_route_id is not None:
            self.driver_route_view(return_route_id)
        else:
            self.deliveries_view()

    def delivery_history_dialog(self, delivery):
        try:
            history = self.api.request("GET", f'/entregas/{delivery["id"]}/historico')
        except ApiError as exc:
            self.notify(str(exc), True)
            return
        rows = [
            ft.ListTile(
                leading=ft.Icon(ft.Icons.HISTORY),
                title=ft.Text(f'{item["status_anterior"] or "CRIADA"} -> {item["status_novo"]}'),
                subtitle=ft.Text(item.get("observacao") or "Sem observação"),
            )
            for item in history
        ]
        dialog = ft.AlertDialog(
            title=ft.Text(f'Histórico da entrega #{delivery["id"]}'),
            content=ft.Column(rows or [ft.Text("Nenhum histórico encontrado.")], tight=True, width=520),
            actions=[ft.TextButton("Fechar", on_click=lambda _: self.close_dialog(dialog))],
        )
        self.open_dialog(dialog)

    def incidents_dialog(self, delivery):
        try:
            incidents = self.api.request("GET", f'/entregas/{delivery["id"]}/ocorrencias')
        except ApiError as exc:
            self.notify(str(exc), True)
            return
        rows = [
            ft.ListTile(
                leading=ft.Icon(ft.Icons.REPORT_PROBLEM),
                title=ft.Text(item["tipo"]),
                subtitle=ft.Text(item["descricao"]),
                trailing=ft.Row([
                    ft.IconButton(
                        ft.Icons.EDIT,
                        tooltip="Editar ocorrência",
                        on_click=lambda _, incident=item: self.incident_dialog(delivery, incident, dialog),
                    ),
                    ft.IconButton(
                        ft.Icons.DELETE,
                        tooltip="Excluir ocorrência",
                        icon_color=ft.Colors.RED_700,
                        on_click=lambda _, incident=item: self.delete_incident(delivery, incident, dialog),
                    ),
                ], tight=True),
            )
            for item in incidents
        ]
        dialog = ft.AlertDialog(
            title=ft.Text(f'Ocorrências da entrega #{delivery["id"]}'),
            content=ft.Column(rows or [ft.Text("Nenhuma ocorrência registrada.")], tight=True, width=560),
            actions=[
                ft.TextButton("Fechar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Nova ocorrência", icon=ft.Icons.ADD,
                                on_click=lambda _: self.incident_dialog(delivery, parent_dialog=dialog)),
            ],
        )
        self.open_dialog(dialog)

    def incident_dialog(self, delivery, incident=None, parent_dialog=None):
        error_message = ft.Text("", color=ft.Colors.RED_700)
        kind = ft.TextField(label="Tipo", value=(incident or {}).get("tipo", ""))
        description = ft.TextField(label="Descrição", value=(incident or {}).get("descricao", ""), multiline=True)

        def save(_):
            self.clear_errors(kind, description)
            payload = {"tipo": kind.value.strip(), "descricao": description.value.strip()}
            errors = []
            valid = True
            if not self.require_text(kind, "Informe pelo menos 2 caracteres.", 2):
                errors.append("Tipo: informe pelo menos 2 caracteres.")
                valid = False
            if not self.require_text(description, "Informe pelo menos 5 caracteres.", 5):
                errors.append("Descrição: informe pelo menos 5 caracteres.")
                valid = False
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            try:
                if incident:
                    self.api.request(
                        "PUT",
                        f'/entregas/{delivery["id"]}/ocorrencias/{incident["id"]}',
                        json=payload,
                    )
                    message = "Ocorrência atualizada."
                else:
                    self.api.request("POST", f'/entregas/{delivery["id"]}/ocorrencias', json=payload)
                    message = "Ocorrência registrada."
                self.close_dialog(dialog)
                if parent_dialog:
                    parent_dialog.open = False
                self.notify(message)
                self.incidents_dialog(delivery)
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Editar ocorrência" if incident else "Nova ocorrência"),
            content=ft.Column([error_message, kind, description], tight=True, width=420),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                     ft.FilledButton("Salvar", on_click=save)],
        )
        self.open_dialog(dialog)

    def delete_incident(self, delivery, incident, parent_dialog):
        try:
            self.api.request("DELETE", f'/entregas/{delivery["id"]}/ocorrencias/{incident["id"]}')
            parent_dialog.open = False
            self.notify("Ocorrência excluída.")
            self.incidents_dialog(delivery)
        except ApiError as exc:
            # mantém diálogo pai aberto e notifica o erro
            self.page.update()
            self.notify(str(exc), True)
            return

    def reports_view(self, start="", end="", status=""):
        start_field = ft.TextField(label="Início", value=start, hint_text="DD/MM/AAAA HH:MM")
        end_field = ft.TextField(label="Fim", value=end, hint_text="DD/MM/AAAA HH:MM")
        status_field = ft.Dropdown(
            label="Status",
            value=status or None,
            options=[self.option(value, self.status_label(value)) for value in [
                "AGUARDANDO_COLETA", "COLETADA", "EM_ROTA",
                "ENTREGUE", "NAO_ENTREGUE", "CANCELADA",
            ]],
        )

        def load_report():
            self.clear_errors(start_field, end_field)
            params = []
            for name, field in (("inicio", start_field), ("fim", end_field)):
                value = field.value.strip()
                if not value:
                    continue
                try:
                    date_format = "%d/%m/%Y %H:%M" if " " in value else "%d/%m/%Y"
                    parsed = datetime.strptime(value, date_format) if "/" in value else datetime.fromisoformat(value)
                    params.append(f"{name}={quote(parsed.isoformat(), safe='')}")
                except ValueError:
                    self.set_error(field, "Use o formato DD/MM/AAAA HH:MM.")
            if start_field.error or end_field.error:
                self.page.update()
                messages = []
                if start_field.error:
                    messages.append(start_field.error)
                if end_field.error:
                    messages.append(end_field.error)
                self.notify("; ".join(messages), True)
                return None
            if status_field.value:
                params.append(f"status={status_field.value}")
            path = "/relatorios/entregas"
            if params:
                path += "?" + "&".join(params)
            return self.api.request("GET", path)

        try:
            report = load_report()
            if report is None:
                return

            total = int(report.get("total") or 0)
            atrasadas = int(report.get("entregas_atrasadas") or 0)
            em_dia = int(report.get("entregas_em_dia") or 0)
            tempo_medio_minutos = float(report.get("tempo_medio_minutos") or 0)
            status_items = report.get("entregas_por_status") or []
            driver_items = report.get("entregas_por_motorista") or []
            organization_items = report.get("entregas_por_organizacao") or []
            max_status = max((int(item.get("quantidade", 0) or 0) for item in status_items), default=1)
            max_driver = max((int(item.get("quantidade", 0) or 0) for item in driver_items), default=1)

            def format_duration_minutes(value):
                total_minutes = int(value or 0)
                if total_minutes <= 0:
                    return "0 min"
                hours, minutes = divmod(total_minutes, 60)
                if hours and minutes:
                    return f"{hours}h {minutes}min"
                if hours:
                    return f"{hours}h"
                return f"{minutes} min"

            def build_status_bar(item):
                label = self.status_label(item.get("status"))
                quantity = int(item.get("quantidade", 0) or 0)
                width = 440 if max_status > 0 else 50
                bar_width = int((quantity / max_status) * width) if max_status > 0 else 0
                return ft.Column([
                    ft.Row([
                        ft.Text(label, size=12),
                        ft.Text(str(quantity), size=12, weight=ft.FontWeight.BOLD),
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

            def build_driver_bar(item):
                label = str(item.get("motorista") or item.get("motorista_id") or "Motorista")
                quantity = int(item.get("quantidade", 0) or 0)
                width = 440 if max_driver > 0 else 50
                bar_width = int((quantity / max_driver) * width) if max_driver > 0 else 0
                return ft.Column([
                    ft.Row([
                        ft.Text(label, size=12),
                        ft.Text(str(quantity), size=12, weight=ft.FontWeight.BOLD),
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
                            bgcolor=ft.Colors.ORANGE,
                            border_radius=999,
                        ),
                    ),
                ], tight=True)

            cards = [
                ft.Container(
                    ft.Column([
                        ft.Row([
                            ft.Icon(ft.Icons.LOCAL_SHIPPING, size=18, color=ft.Colors.INDIGO),
                            ft.Text("Entregas Totais", color=ft.Colors.GREY_700),
                        ], spacing=8),
                        ft.Text(str(total), size=28, weight=ft.FontWeight.BOLD),
                    ], spacing=4),
                    padding=18,
                    width=220,
                    border_radius=14,
                    bgcolor=ft.Colors.INDIGO_50,
                ),
                ft.Container(
                    ft.Column([
                        ft.Row([
                            ft.Icon(ft.Icons.CHECK_CIRCLE, size=18, color=ft.Colors.GREEN),
                            ft.Text("Em Dia", color=ft.Colors.GREY_700),
                        ], spacing=8),
                        ft.Text(str(em_dia), size=28, weight=ft.FontWeight.BOLD),
                    ], spacing=4),
                    padding=18,
                    width=220,
                    border_radius=14,
                    bgcolor=ft.Colors.GREEN_50,
                ),
                ft.Container(
                    ft.Column([
                        ft.Row([
                            ft.Icon(ft.Icons.WARNING, size=18, color=ft.Colors.RED),
                            ft.Text("Com Atraso", color=ft.Colors.GREY_700),
                        ], spacing=8),
                        ft.Text(str(atrasadas), size=28, weight=ft.FontWeight.BOLD),
                    ], spacing=4),
                    padding=18,
                    width=220,
                    border_radius=14,
                    bgcolor=ft.Colors.RED_50,
                ),
                ft.Container(
                    ft.Column([
                        ft.Row([
                            ft.Icon(ft.Icons.SCHEDULE, size=18, color=ft.Colors.AMBER),
                            ft.Text("Tempo Médio", color=ft.Colors.GREY_700),
                        ], spacing=8),
                        ft.Text(format_duration_minutes(tempo_medio_minutos), size=28, weight=ft.FontWeight.BOLD),
                    ], spacing=4),
                    padding=18,
                    width=220,
                    border_radius=14,
                    bgcolor=ft.Colors.AMBER_50,
                ),
            ]

            status_chart = ft.Column(
                [ft.Text("Distribuição por status", weight=ft.FontWeight.BOLD)]
                + ([build_status_bar(item) for item in status_items] if status_items else [ft.Text("Nenhuma entrega encontrada.")]),
                spacing=10,
            )
            driver_chart = ft.Column(
                [ft.Text("Distribuição por motorista", weight=ft.FontWeight.BOLD)]
                + ([build_driver_bar(item) for item in driver_items] if driver_items else [ft.Text("Nenhum motorista encontrado.")]),
                spacing=10,
            )
            organization_chart = ft.Column([
                ft.Text("Entregas por organização", weight=ft.FontWeight.BOLD),
            ], spacing=8)
            if organization_items:
                for item in organization_items:
                    status_distribution = item.get("distribuicao_por_status") or []
                    status_rows = [
                        ft.Row([
                            ft.Text(self.status_label(entry.get("status")), size=11),
                            ft.Text(str(entry.get("quantidade", 0)), size=11, weight=ft.FontWeight.BOLD),
                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
                        for entry in status_distribution
                    ]
                    if not status_rows:
                        status_rows = [ft.Text("Nenhum status registrado.", size=11)]
                    organization_chart.controls.append(
                        ft.Column([
                            ft.Row([
                                ft.Text(str(item.get("organizacao") or f"Organização #{item.get('organizacao_id') or 'N/A'}"), size=12, weight=ft.FontWeight.BOLD),
                                ft.Text(f"Total: {item.get('quantidade_total_pedidos', 0)}", size=12, weight=ft.FontWeight.BOLD),
                            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                            ft.Divider(height=1),
                            *status_rows,
                        ], spacing=6)
                    )
            else:
                message = ("Os pedidos das entregas exibidas não estão vinculados a uma organização."
                           if report["total"] else "Nenhuma entrega encontrada para os filtros.")
                organization_chart.controls.append(ft.Text(message, size=12))

            rows = [
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.LOCAL_SHIPPING, color=STATUS_COLORS.get(item["status"])),
                    title=ft.Text(f'Entrega #{item["id"]} · Pedido #{item["pedido_id"]}'),
                    subtitle=ft.Text(
                        f'{self.status_label(item["status"])} · Previsto: {self._format_iso_datetime(item.get("previsao_entrega"))}'
                    ),
                )
                for item in report["entregas"]
            ]
            self.content.controls = [
                self.header_bar("Relatórios", f'{report["total"]} entrega(s)'),
                ft.Container(ft.ResponsiveRow([
                    ft.Column([start_field], col={"xs": 12, "md": 3}, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    ft.Column([end_field], col={"xs": 12, "md": 3}, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    ft.Column([status_field], col={"xs": 12, "md": 4}, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    ft.Row([ft.IconButton(
                        ft.Icons.SEARCH,
                        tooltip="Filtrar",
                        on_click=lambda _: self.reports_view(
                            start_field.value, end_field.value, status_field.value or "",
                        ),
                    ),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.reports_view()),
                    ], col={"xs": 12, "md": 2}),
                ], run_spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER), padding=16),
                ft.Container(ft.Row(cards, wrap=True, spacing=12), padding=ft.Padding(0, 0, 0, 20)),
                ft.ResponsiveRow([
                    ft.Container(
                        ft.Column(rows or [ft.Text("Nenhuma entrega encontrada.")]),
                        padding=10,
                        col={"xs": 12, "md": 7},
                        border_radius=14,
                        bgcolor=ft.Colors.WHITE,
                        shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
                    ),
                    ft.Column([
                        ft.Container(
                            chart,
                            padding=20,
                            border_radius=14,
                            bgcolor=ft.Colors.WHITE,
                            shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.BLACK12),
                        ) for chart in (status_chart, driver_chart, organization_chart)
                    ], spacing=16, col={"xs": 12, "md": 5},
                       horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                ], spacing=20, run_spacing=16, vertical_alignment=ft.CrossAxisAlignment.START),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def orders_view(self, search="", offset=0, status_filter=""):
        page_size = 10
        try:
            params = [f"limit={page_size}", f"offset={offset}"]
            if search.strip():
                params.append(f"busca={quote(search.strip())}")
            if status_filter:
                params.append(f"status={status_filter}")
            path = "/pedidos?" + "&".join(params)
            orders = self.api.request("GET", path)
            search_field = ft.TextField(
                label="Buscar pedido",
                value=search,
                prefix_icon=ft.Icons.SEARCH,
                on_submit=lambda event: self.orders_view(event.control.value),
            )
            status_dropdown = ft.Dropdown(
                label="Status",
                value=status_filter or None,
                options=[self.option(value) for value in ["ABERTO", "EM_PROCESSAMENTO", "FINALIZADO", "CANCELADO"]],
            )
            rows = [
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.RECEIPT_LONG),
                    title=ft.Text(item["numero_pedido"]),
                    subtitle=ft.Text(
                        f'Cliente #{item["cliente_id"]} · {item["status"]} · {item["prioridade"]}'
                    ),
                    trailing=ft.Row([
                        ft.Text(f'R$ {float(item["valor_total"]):.2f}'),
                        ft.IconButton(
                            ft.Icons.LIST,
                            tooltip="Itens do pedido",
                            on_click=lambda _, order=item: self.order_items_dialog(order),
                        ),
                        ft.IconButton(
                            ft.Icons.EDIT_NOTE,
                            tooltip="Editar pedido",
                            on_click=lambda _, order=item: self.order_dialog(order),
                        ),
                        ft.PopupMenuButton(
                            icon=ft.Icons.EDIT,
                            tooltip="Atualizar status",
                            items=[
                                ft.PopupMenuItem(
                                    content=ft.Text(value.replace("_", " ").title()),
                                    on_click=lambda _, order_id=item["id"], new_status=value:
                                        self.update_order_status(order_id, new_status),
                                )
                                for value in ["ABERTO", "EM_PROCESSAMENTO", "FINALIZADO", "CANCELADO"]
                            ],
                        ),
                        ft.IconButton(
                            ft.Icons.DELETE,
                            tooltip="Excluir pedido",
                            icon_color=ft.Colors.RED_700,
                            on_click=lambda _, order=item: self.confirm_delete_order(order),
                        ),
                    ], tight=True),
                ) for item in orders
            ]
            self.content.controls = [
                self.header_bar("Pedidos", f"{len(orders)} pedido(s)", [
                    ft.FilledButton("Novo pedido", icon=ft.Icons.ADD,
                                    on_click=lambda _: self.order_dialog()),
                ]),
                self.filter_bar(
                    search_field,
                    status_dropdown,
                    ft.IconButton(
                        ft.Icons.SEARCH,
                        tooltip="Buscar",
                        on_click=lambda _: self.orders_view(search_field.value, 0, status_dropdown.value or ""),
                    ),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.orders_view()),
                    self.page_controls(
                        lambda _: self.orders_view(search, max(0, offset - page_size), status_filter),
                        lambda _: self.orders_view(search, offset + page_size, status_filter),
                        can_previous=offset > 0,
                        can_next=len(orders) == page_size,
                    ),
                ),
                self.listing_panel(rows, "Nenhum pedido encontrado."),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def order_items_dialog(self, order):
        try:
            items = self.api.request("GET", f'/pedidos/{order["id"]}/itens')
            products = self.api.request("GET", "/produtos")
        except ApiError as exc:
            self.notify(str(exc), True)
            return
        product_names = {item["id"]: item["nome"] for item in products}
        rows = [
            ft.ListTile(
                leading=ft.Icon(ft.Icons.SHOPPING_CART),
                title=ft.Text(product_names.get(item["produto_id"], f'Produto #{item["produto_id"]}')),
                subtitle=ft.Text(f'{item["quantidade"]} x R$ {float(item["valor_unitario"]):.2f}'),
                trailing=ft.IconButton(
                    ft.Icons.DELETE,
                    tooltip="Remover item",
                    icon_color=ft.Colors.RED_700,
                    on_click=lambda _, order_item=item: self.delete_order_item(order, order_item, dialog),
                ),
            )
            for item in items
        ]
        dialog = ft.AlertDialog(
            title=ft.Text(f'Itens do pedido {order["numero_pedido"]}'),
            content=ft.Column(rows or [ft.Text("Nenhum item encontrado.")], tight=True, width=520),
            actions=[ft.TextButton("Fechar", on_click=lambda _: self.close_dialog(dialog))],
        )
        self.open_dialog(dialog)

    def delete_order_item(self, order, item, parent_dialog):
        try:
            self.api.request("DELETE", f'/pedidos/{order["id"]}/itens/{item["id"]}')
            self.close_dialog(parent_dialog, update=False)
            self.notify("Item removido.")
            self.order_items_dialog(order)
        except ApiError as exc:
            self.page.update()
            self.notify(str(exc), True)
            return

    def confirm_delete_order(self, order):
        def delete(_):
            try:
                self.api.request("DELETE", f'/pedidos/{order["id"]}')
                dialog.open = False
                self.notify("Pedido excluído.")
                self.orders_view()
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir pedido"),
            content=ft.Text(f'Deseja excluir o pedido {order["numero_pedido"]}?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)

    def update_order_status(self, order_id, status):
        try:
            self.api.request("PATCH", f"/pedidos/{order_id}/status", json={"status": status})
            self.notify("Status do pedido atualizado.")
            self.orders_view()
        except ApiError as exc:
            self.notify(str(exc), True)

    def order_dialog(self, order=None):
        try:
            clients = self.api.request("GET", "/clientes")
            organizations = self.api.request("GET", "/organizacoes?limit=100&offset=0")
            products = self.api.request("GET", "/produtos")
            existing_items = self.api.request("GET", f'/pedidos/{order["id"]}/itens') if order else []
        except ApiError as exc:
            self.notify(str(exc), True)
            return
        active_clients = [item for item in clients if item["ativo"]]
        active_organizations = [item for item in organizations if item.get("ativo", True)]
        active_products = [item for item in products if item["ativo"]]
        product_names = {item["id"]: item["nome"] for item in products}
        order_items = [
            {
                "produto_id": item["produto_id"],
                "nome": product_names.get(item["produto_id"], f'Produto #{item["produto_id"]}'),
                "quantidade": item["quantidade"],
                "valor_unitario": float(item["valor_unitario"]),
            }
            for item in existing_items
        ]
        addresses = []
        selected_endereco_id = str(order["endereco_entrega_id"]) if order and order.get("endereco_entrega_id") else None
        address_info = ft.Text("", color=ft.Colors.BLUE_700)

        def on_client_change():
            nonlocal selected_endereco_id
            selected_endereco_id = None
            if client.value:
                load_addresses(int(client.value))
            else:
                addresses.clear()
                refresh_address_options()
                address_info.value = ""

        def load_addresses(client_id):
            nonlocal addresses, selected_endereco_id
            try:
                addresses = self.api.request("GET", f"/clientes/{client_id}/enderecos")
            except ApiError as exc:
                self.notify(str(exc), True)
                addresses = []
            if selected_endereco_id and not any(str(item["id"]) == selected_endereco_id for item in addresses):
                selected_endereco_id = None
            refresh_address_options()
            if not addresses:
                address_info.value = "Este cliente não possui endereços cadastrados. Abra o cadastro de endereços para registrar um endereço e depois selecione-o aqui."
            else:
                address_info.value = ""
            self.page.update()

        def refresh_address_options():
            address.options = [
                self.option(item["id"], f'{item["logradouro"]}, {item["numero"]} - {item["bairro"]} ({item["cidade"]}/{item["estado"]})')
                for item in addresses
            ]
            address.value = selected_endereco_id if selected_endereco_id and any(str(item["id"]) == selected_endereco_id for item in addresses) else None
            address.disabled = len(address.options) == 0
            self.page.update()

        def open_client_addresses(_=None):
            selected_client = next((item for item in active_clients if str(item["id"]) == client.value), None)
            if not selected_client:
                self.notify("Selecione um cliente antes de gerenciar endereços.", True)
                return

            def on_return_from_addresses():
                """Recarrega endereços ao voltar do diálogo de endereços."""
                if client.value:
                    load_addresses(int(client.value))

            # Passar dialog do pedido como parent_dialog + callback de retorno
            self.addresses_dialog(selected_client, on_return=on_return_from_addresses)

        def select_product(_=None):
            selected = next((item for item in active_products if str(item["id"]) == product.value), None)
            if selected:
                price.value = str(selected["valor_declarado"])
                self.page.update()

        client = ft.Dropdown(
            label="Cliente",
            value=str(order["cliente_id"]) if order else None,
            options=[self.option(item["id"], item["nome"]) for item in active_clients],
            on_change=lambda _: on_client_change(),
        )
        organization = ft.Dropdown(
            label="Ponto de Coleta (Organização)",
            value=str(order["organizacao_id"]) if order and order.get("organizacao_id") else None,
            options=[self.option(item["id"], item["nome"]) for item in active_organizations],
        )
        address = ft.Dropdown(
            label="Endereço de entrega",
            value=selected_endereco_id,
            options=[],
            disabled=True,
        )
        open_addresses_button = ft.FilledButton(
            "Gerenciar endereços do cliente",
            on_click=open_client_addresses,
        )
        if order and client.value:
            load_addresses(int(client.value))
        product = ft.Dropdown(
            label="Produto",
            options=[self.option(item["id"], item["nome"]) for item in active_products],
            on_change=select_product,
        )
        quantity = ft.TextField(label="Quantidade", value="1", width=130)
        price = ft.TextField(label="Valor unitário", value="0", width=160)
        items_column = ft.Column(spacing=6)
        priority = ft.Dropdown(
            label="Prioridade",
            value=order["prioridade"] if order else "NORMAL",
            options=[self.option(value) for value in ["BAIXA", "NORMAL", "ALTA", "URGENTE"]],
        )
        payment = ft.TextField(label="Forma de pagamento", value=(order or {}).get("forma_pagamento") or "")
        notes = ft.TextField(label="Observações", value=(order or {}).get("observacoes") or "", multiline=True)

        def refresh_items():
            items_column.controls = [
                ft.Text("Itens adicionados", weight=ft.FontWeight.BOLD, size=12),
                *[
                    ft.ListTile(
                        dense=True,
                        leading=ft.Icon(ft.Icons.SHOPPING_CART),
                        title=ft.Text(item["nome"]),
                        subtitle=ft.Text(f'{item["quantidade"]} x R$ {item["valor_unitario"]:.2f}'),
                        trailing=ft.Row([
                            ft.TextButton("Remover", icon=ft.Icons.DELETE, on_click=lambda _, index=index: remove_item(index)),
                        ], tight=True),
                    )
                    for index, item in enumerate(order_items)
                ],
            ] if order_items else [ft.Text("Nenhum item adicionado.")]
            self.page.update()

        def remove_item(index):
            order_items.pop(index)
            refresh_items()

        def add_item(_):
            self.clear_errors(product, quantity, price)
            errors = []
            valid = True
            if not self.require_dropdown(product, "Selecione o produto."):
                errors.append("Produto: selecione um produto.")
                valid = False
            if not self.validate_positive_number(price, "Informe um valor unitário igual ou maior que zero."):
                errors.append("Valor unitário: informe um valor maior ou igual a zero.")
                valid = False
            try:
                qty = int(quantity.value or 0)
            except ValueError:
                qty = 0
            if qty < 1:
                self.set_error(quantity, "Informe uma quantidade maior que zero.")
                errors.append("Quantidade: informe uma quantidade maior que zero.")
                valid = False
            selected = next((item for item in active_products if str(item["id"]) == product.value), None)
            if not selected:
                self.set_error(product, "Selecione o produto.")
                valid = False
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            order_items.append({
                "produto_id": int(product.value),
                "nome": selected["nome"],
                "quantidade": qty,
                "valor_unitario": self.money(price.value),
            })
            product.value = None
            quantity.value = "1"
            price.value = "0"
            refresh_items()

        error_message = ft.Text("", color=ft.Colors.RED_700)

        def save(_):
            self.clear_errors(client, organization, address, priority)
            errors = []
            valid = True
            if not self.require_dropdown(client, "Selecione o cliente."):
                errors.append("Cliente: selecione um cliente.")
                valid = False
            if not self.require_dropdown(organization, "Selecione a organização."):
                errors.append("Organização: selecione a organização do ponto de coleta.")
                valid = False
            if not self.require_dropdown(address, "Selecione o endereço de entrega."):
                errors.append("Endereço de entrega: selecione um endereço.")
                valid = False
            if not self.require_dropdown(priority, "Selecione a prioridade."):
                errors.append("Prioridade: selecione a prioridade.")
                valid = False
            if not order_items:
                self.set_error(product, "Adicione pelo menos um item.")
                errors.append("Itens: adicione pelo menos um item ao pedido.")
                valid = False
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            payload = {
                "cliente_id": int(client.value),
                "organizacao_id": int(organization.value) if organization.value else None,
                "endereco_entrega_id": int(address.value),
                "prioridade": priority.value,
                "forma_pagamento": payment.value.strip() or None,
                "observacoes": notes.value.strip() or None,
                "itens": [
                    {
                        "produto_id": item["produto_id"],
                        "quantidade": item["quantidade"],
                        "valor_unitario": item["valor_unitario"],
                    }
                    for item in order_items
                ],
            }
            try:
                method = "PUT" if order else "POST"
                path = f'/pedidos/{order["id"]}' if order else "/pedidos"
                self.api.request(method, path, json=payload)
                self.close_dialog(dialog)
                self.notify("Pedido atualizado." if order else "Pedido cadastrado.")
                self.orders_view()
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return
            except ValueError as exc:
                self.notify(str(exc), True)

        dialog = ft.AlertDialog(
            title=ft.Text("Editar pedido" if order else "Novo pedido"),
            content=ft.Column([
                client,
                organization,
                ft.Row([address, open_addresses_button], spacing=10),
                ft.Row([
                    product,
                    quantity,
                    price,
                    ft.FilledButton("Adicionar item", icon=ft.Icons.ADD, on_click=add_item),
                ], wrap=True, spacing=10),
                address_info,
                items_column,
                priority,
                payment,
                notes,
            ], tight=True, width=520, height=580, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                     ft.FilledButton("Salvar", on_click=save)],
        )
        refresh_items()
        # inserir mensagem de erro no topo do diálogo
        dialog.content.controls.insert(0, error_message)
        self.open_dialog(dialog)
