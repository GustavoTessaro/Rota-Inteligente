from urllib.parse import quote

import flet as ft

from .api_client import ApiError


class AdministrationViews:
    """Administration and management records."""

    def clients_view(self, search="", offset=0):
        page_size = 10
        try:
            params = [f"limit={page_size}", f"offset={offset}"]
            if search.strip():
                params.append(f"busca={quote(search.strip())}")
            path = "/clientes?" + "&".join(params)
            clients = self.api.request("GET", path)
            search_field = ft.TextField(
                label="Buscar cliente",
                value=search,
                prefix_icon=ft.Icons.SEARCH,
                on_submit=lambda event: self.clients_view(event.control.value),
            )
            rows = []
            for item in clients:
                status = "Ativo" if item["ativo"] else "Inativo"
                contact = self.format_phone(item.get("telefone")) or item.get("email") or "Sem contato"
                document = self.format_document(item.get("cpf_cnpj"))
                subtitle = f"{contact} · {status}"
                if document:
                    subtitle = f"{document} · {subtitle}"
                actions = [
                    ft.IconButton(
                        ft.Icons.EDIT,
                        tooltip="Editar cliente",
                        on_click=lambda _, client=item: self.client_dialog(client),
                    ),
                    ft.IconButton(
                        ft.Icons.HOME,
                        tooltip="Endereços",
                        on_click=lambda _, client=item: self.addresses_dialog(client),
                    ),
                ]
                if self.user["perfil"] == "ADMIN":
                    actions += [
                        ft.IconButton(
                            ft.Icons.TOGGLE_ON if item["ativo"] else ft.Icons.TOGGLE_OFF,
                            icon_color=ft.Colors.GREEN if item["ativo"] else ft.Colors.RED,
                            tooltip="Desativar cliente" if item["ativo"] else "Ativar cliente",
                            on_click=lambda _, client=item: self.set_client_status(
                                client["id"], not client["ativo"]
                            ),
                        ),
                        ft.IconButton(
                            ft.Icons.DELETE,
                            tooltip="Excluir cliente",
                            icon_color=ft.Colors.RED_700,
                            on_click=lambda _, client=item: self.confirm_delete_client(client),
                        ),
                    ]
                rows.append(ft.ListTile(
                    leading=ft.CircleAvatar(content=ft.Text(item["nome"][0].upper())),
                    title=ft.Text(item["nome"]),
                    subtitle=ft.Text(subtitle),
                    trailing=ft.Row(actions, tight=True),
                ))
            self.content.controls = [
                self.header_bar("Clientes", f"{len(clients)} cliente(s)", [
                    ft.FilledButton("Novo cliente", icon=ft.Icons.ADD,
                                    on_click=lambda _: self.client_dialog()),
                ]),
                ft.Container(ft.Row([
                    search_field,
                    ft.IconButton(ft.Icons.SEARCH, tooltip="Buscar", on_click=lambda _: self.clients_view(search_field.value, 0)),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.clients_view()),
                    self.page_controls(
                        lambda _: self.clients_view(search, max(0, offset - page_size)),
                        lambda _: self.clients_view(search, offset + page_size),
                        can_previous=offset > 0,
                        can_next=len(clients) == page_size,
                    ),
                ]), padding=20),
                ft.Container(ft.Column(rows or [ft.Text("Nenhum cliente encontrado.")]), padding=10),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def organizations_view(self, search="", offset=0):
        page_size = 10
        try:
            params = [f"limit={page_size}", f"offset={offset}"]
            if search.strip():
                params.append(f"busca={quote(search.strip())}")
            path = "/organizacoes?" + "&".join(params)
            organizations = self.api.request("GET", path)
            search_field = ft.TextField(
                label="Buscar organização",
                value=search,
                prefix_icon=ft.Icons.SEARCH,
                on_submit=lambda event: self.organizations_view(event.control.value),
            )
            rows = []
            for item in organizations:
                status = "Ativa" if item["ativo"] else "Inativa"
                subtitle = f'{item["cnpj"]} · {item["email"]} · {status}'
                actions = [
                    ft.IconButton(
                        ft.Icons.HOME,
                        tooltip="Endereços",
                        on_click=lambda _, org=item: self.organization_addresses_dialog(org),
                    ),
                    ft.IconButton(
                        ft.Icons.EDIT,
                        tooltip="Editar organização",
                        on_click=lambda _, org=item: self.organization_dialog(org),
                    ),
                    ft.IconButton(
                        ft.Icons.DELETE,
                        tooltip="Excluir organização",
                        icon_color=ft.Colors.RED_700,
                        on_click=lambda _, org=item: self.confirm_delete_organization(org),
                    ),
                ]
                rows.append(ft.ListTile(
                    leading=ft.Icon(ft.Icons.DOMAIN),
                    title=ft.Text(item["nome"]),
                    subtitle=ft.Text(subtitle),
                    trailing=ft.Row(actions, tight=True),
                ))
            self.content.controls = [
                self.header_bar("Organizações", f"{len(organizations)} organização(ões)", [
                    ft.FilledButton("Nova organização", icon=ft.Icons.ADD,
                                    on_click=lambda _: self.organization_dialog()),
                ]),
                ft.Container(ft.Row([
                    search_field,
                    ft.IconButton(ft.Icons.SEARCH, tooltip="Buscar", on_click=lambda _: self.organizations_view(search_field.value, 0)),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.organizations_view()),
                    self.page_controls(
                        lambda _: self.organizations_view(search, max(0, offset - page_size)),
                        lambda _: self.organizations_view(search, offset + page_size),
                        can_previous=offset > 0,
                        can_next=len(organizations) == page_size,
                    ),
                ]), padding=20),
                ft.Container(ft.Column(rows or [ft.Text("Nenhuma organização encontrada.")]), padding=10),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def organization_dialog(self, organization=None):
        error_message = ft.Text("", color=ft.Colors.RED_700)
        name = ft.TextField(label="Nome", value=(organization or {}).get("nome", ""))
        cnpj = ft.TextField(label="CNPJ", value=(organization or {}).get("cnpj") or "")
        email = ft.TextField(label="E-mail", value=(organization or {}).get("email") or "")
        phone = ft.TextField(label="Telefone", value=(organization or {}).get("telefone") or "")
        active = ft.Checkbox(label="Ativo", value=(organization or {}).get("ativo", True))

        def validate():
            errors = []
            valid = True
            self.clear_errors(name, cnpj, email)
            if not self.require_text(name, "Informe pelo menos 2 caracteres.", 2):
                errors.append("Nome: informe pelo menos 2 caracteres.")
                valid = False
            cnpj_digits = self.only_digits(cnpj.value)
            if len(cnpj_digits) != 14:
                self.set_error(cnpj, "CNPJ deve ter 14 dígitos.")
                errors.append("CNPJ: informe 14 dígitos.")
                valid = False
            if not self.validate_email_field(email):
                errors.append("E-mail: informe um e-mail válido.")
                valid = False
            self.page.update()
            return valid, errors

        def save(_):
            valid, errors = validate()
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            payload = {
                "nome": name.value.strip(),
                "cnpj": self.only_digits(cnpj.value),
                "email": email.value.strip(),
                "telefone": self.only_digits(phone.value) or None,
                "endereco": (organization or {}).get("endereco") or "",
                "ativo": active.value,
            }
            try:
                if organization:
                    self.api.request("PUT", f'/organizacoes/{organization["id"]}', json=payload)
                    message = "Organização atualizada."
                else:
                    self.api.request("POST", "/organizacoes", json=payload)
                    message = "Organização cadastrada."
                self.close_dialog(dialog)
                self.notify(message)
                self.organizations_view()
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Editar organização" if organization else "Nova organização"),
            content=ft.Column([error_message, name, cnpj, email, phone, active], tight=True, width=420, height=360, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                     ft.FilledButton("Salvar", on_click=save)],
        )
        self.open_dialog(dialog)

    def confirm_delete_organization(self, organization):
        def delete(_):
            try:
                self.api.request("DELETE", f'/organizacoes/{organization["id"]}')
                dialog.open = False
                self.notify("Organização excluída.")
                self.organizations_view()
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir organização"),
            content=ft.Text(f'Deseja excluir "{organization["nome"]}"?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)

    def client_dialog(self, client=None):
        error_message = ft.Text("", color=ft.Colors.RED_700)
        name = ft.TextField(label="Nome", value=(client or {}).get("nome", ""))
        document = ft.TextField(label="CPF/CNPJ", value=(client or {}).get("cpf_cnpj") or "")
        email = ft.TextField(label="E-mail", value=(client or {}).get("email") or "")
        phone = ft.TextField(label="Telefone", value=(client or {}).get("telefone") or "")
        notes = ft.TextField(
            label="Observações",
            value=(client or {}).get("observacoes") or "",
            multiline=True,
        )

        def validate():
            errors = []
            valid = True
            self.clear_errors(name, document, email, phone)

            if not self.require_text(name, "Informe pelo menos 2 caracteres.", 2):
                errors.append("Nome: informe pelo menos 2 caracteres.")
                valid = False

            document_digits = self.only_digits(document.value)
            if document.value.strip() and len(document_digits) not in (11, 14):
                self.set_error(document, "Use 11 dígitos para CPF ou 14 para CNPJ.")
                errors.append("CPF/CNPJ: use 11 dígitos para CPF ou 14 para CNPJ.")
                valid = False

            if not self.validate_email_field(email, required=False):
                errors.append("E-mail: informe um e-mail válido.")
                valid = False

            phone_digits = self.only_digits(phone.value)
            if phone.value.strip() and not 10 <= len(phone_digits) <= 11:
                self.set_error(phone, "Use DDD + número, com 10 ou 11 dígitos.")
                errors.append("Telefone: use DDD + número, com 10 ou 11 dígitos.")
                valid = False

            self.page.update()
            return valid, errors

        def save(_):
            valid, errors = validate()
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            payload = {
                "nome": name.value.strip(),
                "cpf_cnpj": self.only_digits(document.value) or None,
                "email": email.value.strip() or None,
                "telefone": self.only_digits(phone.value) or None,
                "observacoes": notes.value.strip() or None,
            }
            try:
                if client:
                    self.api.request("PUT", f'/clientes/{client["id"]}', json=payload)
                    message = "Cliente atualizado."
                else:
                    self.api.request("POST", "/clientes", json=payload)
                    message = "Cliente cadastrado."
                dialog.open = False
                self.notify(message)
                self.clients_view()
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Editar cliente" if client else "Novo cliente"),
            content=ft.Column([error_message, name, document, email, phone, notes], tight=True, width=360, height=420, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                     ft.FilledButton("Salvar", on_click=save)],
        )
        self.open_dialog(dialog)

    def addresses_dialog(self, client, on_return=None):
        """
        Diálogo de gerenciamento de endereços do cliente.

        Args:
            client: Dicionário do cliente
            on_return: Callback chamado ao fechar (não fecha pedido/pai)
        """
        try:
            addresses = self.api.request("GET", f'/clientes/{client["id"]}/enderecos')
        except ApiError as exc:
            self.notify(str(exc), True)
            return

        rows = []
        for item in addresses:
            # Mostrar endereço formatado sem o campo tipo
            rows.append(ft.ListTile(
                leading=ft.Icon(ft.Icons.HOME),
                title=ft.Text(f'{item["logradouro"]}, {item["numero"]}'),
                subtitle=ft.Text(f'{item["bairro"]} · {item["cidade"]}/{item["estado"]}'),
                trailing=ft.Row([
                    ft.IconButton(
                        ft.Icons.EDIT,
                        tooltip="Editar endereço",
                        on_click=lambda _, address=item: self.address_dialog(client, dialog, on_return, address),
                    ),
                    ft.IconButton(
                        ft.Icons.DELETE,
                        tooltip="Excluir endereço",
                        icon_color=ft.Colors.RED_700,
                        on_click=lambda _, address=item: self.confirm_delete_address(client, address, dialog, on_return),
                    ),
                ], tight=True),
            ))

        def on_close(_):
            self.close_dialog(dialog)
            if on_return:
                on_return()

        dialog = ft.AlertDialog(
            title=ft.Text(f'Endereços - {client["nome"]}'),
            content=ft.Column(rows or [ft.Text("Nenhum endereço cadastrado.")], tight=True, width=520),
            actions=[
                ft.TextButton("Fechar", on_click=on_close),
                ft.FilledButton("Novo endereço", icon=ft.Icons.ADD,
                                on_click=lambda _: self.address_dialog(client, dialog, on_return)),
            ],
        )
        self.open_dialog(dialog)

    def organization_addresses_dialog(self, organization, on_return=None):
        try:
            addresses = self.api.request("GET", f'/organizacoes/{organization["id"]}/enderecos')
        except ApiError as exc:
            self.notify(str(exc), True)
            return

        rows = []
        for item in addresses:
            principal_badge = " ★ Principal" if item.get("principal") else ""
            rows.append(ft.ListTile(
                leading=ft.Icon(ft.Icons.STAR if item.get("principal") else ft.Icons.HOME),
                title=ft.Text(f'{item["logradouro"]}, {item["numero"]}{principal_badge}', weight=ft.FontWeight.BOLD if item.get("principal") else None),
                subtitle=ft.Text(f'{item["bairro"]} · {item["cidade"]}/{item["estado"]}'),
                trailing=ft.Row([
                    ft.IconButton(
                        ft.Icons.EDIT,
                        tooltip="Editar endereço",
                        on_click=lambda _, address=item: self.organization_address_dialog(organization, dialog, on_return, address),
                    ),
                    ft.IconButton(
                        ft.Icons.DELETE,
                        tooltip="Excluir endereço",
                        icon_color=ft.Colors.RED_700,
                        on_click=lambda _, address=item: self.confirm_delete_organization_address(organization, address, dialog, on_return),
                    ),
                ], tight=True),
            ))

        def on_close(_):
            self.close_dialog(dialog)
            if on_return:
                on_return()

        dialog = ft.AlertDialog(
            title=ft.Text(f'Endereços - {organization["nome"]}'),
            content=ft.Column(rows or [ft.Text("Nenhum endereço cadastrado.")], tight=True, width=520),
            actions=[
                ft.TextButton("Fechar", on_click=on_close),
                ft.FilledButton("Novo endereço", icon=ft.Icons.ADD,
                                on_click=lambda _: self.organization_address_dialog(organization, dialog, on_return)),
            ],
        )
        self.open_dialog(dialog)

    def organization_address_dialog(self, organization, parent_dialog=None, on_return=None, address=None):
        error_message = ft.Text("", color=ft.Colors.RED_700)
        info_message = ft.Text("", color=ft.Colors.BLUE_700)

        try:
            existing_addresses = self.api.request("GET", f'/organizacoes/{organization["id"]}/enderecos') if address is None else []
        except ApiError:
            existing_addresses = []

        zip_code = ft.TextField(
            label="CEP",
            value=(address or {}).get("cep", ""),
            helper_text="Informe para auto-preenchimento",
            on_change=lambda _: self.clear_errors(zip_code),
        )
        street = ft.TextField(label="Logradouro", value=(address or {}).get("logradouro", ""), read_only=(address is not None))
        number = ft.TextField(label="Número", value=(address or {}).get("numero", ""))
        complement = ft.TextField(label="Complemento", value=(address or {}).get("complemento") or "")
        district = ft.TextField(label="Bairro", value=(address or {}).get("bairro", ""), read_only=(address is not None))
        city = ft.TextField(label="Cidade", value=(address or {}).get("cidade", ""), read_only=(address is not None))
        state = ft.TextField(label="UF", value=(address or {}).get("estado", "SC"), read_only=(address is not None))
        default_principal = (address or {}).get("principal", False) or (address is None and not existing_addresses)
        principal_checkbox = ft.Checkbox(
            label="Marcar como endereço principal",
            value=default_principal,
        )
        geocoded_address_text = ft.Text("", color=ft.Colors.GREEN_700, size=12)
        geocoded_coords = ft.Text("", color=ft.Colors.GREEN_700, size=10)

        def lookup_cep_auto(_=None):
            cep_value = self.only_digits(zip_code.value)
            if len(cep_value) != 8:
                return
            if address is not None:
                return
            self.clear_errors(zip_code, street, district, city, state)
            info_message.value = "Consultando CEP..."
            self.page.update()
            try:
                result = self.api.request("GET", f'/organizacoes/{organization["id"]}/enderecos/lookup-cep/{cep_value}')
                if result.get("success"):
                    street.value = result.get("logradouro", "")
                    district.value = result.get("bairro", "")
                    city.value = result.get("cidade", "")
                    state.value = result.get("estado", "").upper()
                    info_message.value = "CEP preenchido com sucesso!"
                else:
                    self.set_error(zip_code, result.get("error", "CEP não encontrado"))
                    info_message.value = ""
            except ApiError as exc:
                self.set_error(zip_code, str(exc))
                info_message.value = ""
            self.page.update()

        def geocodify(_=None):
            self.clear_errors(number, street, district, city, state, zip_code)
            errors = []
            valid = True
            if not self.require_text(street, "Informe o logradouro.", 2):
                errors.append("Logradouro: informe pelo menos 2 caracteres.")
                valid = False
            if not self.require_text(number, "Informe o número.", 1):
                errors.append("Número: informe o número.")
                valid = False
            if not self.require_text(district, "Informe o bairro.", 2):
                errors.append("Bairro: informe pelo menos 2 caracteres.")
                valid = False
            if not self.require_text(city, "Informe a cidade.", 2):
                errors.append("Cidade: informe pelo menos 2 caracteres.")
                valid = False
            if not self.require_text(state, "Informe a UF.", 2):
                errors.append("UF: informe a UF com 2 letras.")
                valid = False
            if len((state.value or "").strip()) != 2:
                self.set_error(state, "Informe com 2 letras.")
                valid = False
            if len(self.only_digits(zip_code.value)) != 8:
                self.set_error(zip_code, "Informe 8 dígitos.")
                errors.append("CEP: informe 8 dígitos.")
                valid = False
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                geocoded_address_text.value = ""
                geocoded_coords.value = ""
                self.page.update()
                return
            error_message.value = ""
            info_message.value = "Localizando endereço..."
            geocoded_address_text.value = ""
            geocoded_coords.value = ""
            self.page.update()
            try:
                payload = {
                    "logradouro": street.value.strip(),
                    "numero": number.value.strip(),
                    "complemento": complement.value.strip() or None,
                    "bairro": district.value.strip(),
                    "cidade": city.value.strip(),
                    "estado": state.value.strip().upper(),
                    "cep": self.only_digits(zip_code.value),
                }
                result = self.api.request("POST", f'/organizacoes/{organization["id"]}/enderecos/geocodificar', json=payload)
                if result.get("success"):
                    geocoded_address_text.value = result.get("endereco_formatado") or "Endereço não formatado"
                    lat = result.get("latitude")
                    lng = result.get("longitude")
                    if lat and lng:
                        geocoded_coords.value = f"Coordenadas: {lat:.4f}, {lng:.4f}"
                    info_message.value = "✓ Endereço localizado! Clique em Salvar para confirmar."
                else:
                    error_message.value = result.get("error", "Não foi possível localizar o endereço")
                    geocoded_address_text.value = ""
                    geocoded_coords.value = ""
                    info_message.value = ""
            except ApiError as exc:
                error_message.value = str(exc)
                geocoded_address_text.value = ""
                geocoded_coords.value = ""
                info_message.value = ""
            self.page.update()

        def save(_):
            if not geocoded_address_text.value:
                error_message.value = "Você deve geocodificar o endereço primeiro. Clique em 'Localizar endereço'."
                self.page.update()
                return
            payload = {
                "logradouro": street.value.strip(),
                "numero": number.value.strip(),
                "complemento": complement.value.strip() or None,
                "bairro": district.value.strip(),
                "cidade": city.value.strip(),
                "estado": state.value.strip().upper(),
                "cep": self.only_digits(zip_code.value),
                "tipo": "OUTRO",
                "principal": principal_checkbox.value,
            }
            try:
                if address:
                    self.api.request("PUT", f'/organizacoes/{organization["id"]}/enderecos/{address["id"]}', json=payload)
                    message = "Endereço atualizado."
                else:
                    self.api.request("POST", f'/organizacoes/{organization["id"]}/enderecos', json=payload)
                    message = "Endereço cadastrado."
                self.close_dialog(dialog)
                self.notify(message)
                if on_return:
                    on_return()
                    self.page.update()
                elif parent_dialog:
                    self.organization_addresses_dialog(organization, on_return)
                else:
                    self.organization_addresses_dialog(organization)
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return

        if address is not None:
            geocoded_address_text.value = address.get("endereco_formatado") or f"{address.get('logradouro')}, {address.get('numero')}"
            if address.get("latitude") and address.get("longitude"):
                geocoded_coords.value = f"Coordenadas: {float(address['latitude']):.4f}, {float(address['longitude']):.4f}"

        # Build actions list conditionally
        actions_list = [
            ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
        ]
        if not address:
            actions_list.append(ft.TextButton("Localizar endereço", on_click=geocodify, icon=ft.Icons.LOCATION_ON))
        actions_list.append(ft.FilledButton("Salvar", on_click=save))

        dialog = ft.AlertDialog(
            title=ft.Text("Editar endereço" if address else "Novo endereço"),
            content=ft.Column([
                error_message,
                info_message,
                ft.Divider(height=10),
                zip_code,
                street,
                number,
                complement,
                district,
                city,
                state,
                principal_checkbox,
                ft.Divider(height=10),
                ft.Text("Endereço encontrado:", weight=ft.FontWeight.BOLD, size=12),
                geocoded_address_text,
                geocoded_coords,
            ], tight=True, width=480, height=600, scroll=ft.ScrollMode.AUTO),
            actions=actions_list,
        )
        if address is None:
            zip_code.on_blur = lookup_cep_auto
        self.open_dialog(dialog)

    def confirm_delete_organization_address(self, organization, address, parent_dialog, on_return=None):
        def delete(_):
            try:
                self.api.request("DELETE", f'/organizacoes/{organization["id"]}/enderecos/{address["id"]}')
                dialog.open = False
                parent_dialog.open = False
                self.notify("Endereço excluído.")
                if on_return:
                    on_return()
                else:
                    self.organization_addresses_dialog(organization)
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir endereço"),
            content=ft.Text(f'Deseja excluir "{address["logradouro"]}, {address["numero"]}"?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)

    def address_dialog(self, client, parent_dialog=None, on_return=None, address=None):
        """Novo diálogo de endereço com CEP → geocodificação → confirmação.

        Fluxo:
        1. CEP informado
        2. Consulta viaCEP para auto-preenchimento
        3. Usuário informa número/complemento
        4. Sistema geocodifica com Google Maps
        5. Usuário confirma endereço encontrado
        6. Salva com latitude/longitude
        """
        error_message = ft.Text("", color=ft.Colors.RED_700)
        info_message = ft.Text("", color=ft.Colors.BLUE_700)

        # Campos em ordem: CEP, logradouro, número, complemento, bairro, cidade, UF
        zip_code = ft.TextField(
            label="CEP",
            value=(address or {}).get("cep", ""),
            helper_text="Informe para auto-preenchimento",
            on_change=lambda _: self.clear_errors(zip_code),
        )
        street = ft.TextField(
            label="Logradouro",
            value=(address or {}).get("logradouro", ""),
            read_only=(address is not None),  # Apenas leitura se editando
        )
        number = ft.TextField(
            label="Número",
            value=(address or {}).get("numero", ""),
        )
        complement = ft.TextField(
            label="Complemento",
            value=(address or {}).get("complemento") or "",
        )
        district = ft.TextField(
            label="Bairro",
            value=(address or {}).get("bairro", ""),
            read_only=(address is not None),
        )
        city = ft.TextField(
            label="Cidade",
            value=(address or {}).get("cidade", ""),
            read_only=(address is not None),
        )
        state = ft.TextField(
            label="UF",
            value=(address or {}).get("estado", "SC"),
            read_only=(address is not None),
        )

        # Campo de confirmação do endereço geocodificado
        geocoded_address_text = ft.Text("", color=ft.Colors.GREEN_700, size=12)
        geocoded_coords = ft.Text("", color=ft.Colors.GREEN_700, size=10)

        def lookup_cep_auto(_=None):
            """Consulta CEP ao perder foco."""
            cep_value = self.only_digits(zip_code.value)
            if len(cep_value) != 8:
                return

            if address is not None:  # Se editando, não faz lookup
                return

            self.clear_errors(zip_code, street, district, city, state)
            info_message.value = "Consultando CEP..."
            self.page.update()

            try:
                result = self.api.request("GET", f'/clientes/{client["id"]}/enderecos/lookup-cep/{cep_value}')
                if result.get("success"):
                    street.value = result.get("logradouro", "")
                    district.value = result.get("bairro", "")
                    city.value = result.get("cidade", "")
                    state.value = result.get("estado", "").upper()
                    # Não preencher automaticamente o campo 'complemento' vindo do ViaCEP
                    info_message.value = "CEP preenchido com sucesso!"
                else:
                    self.set_error(zip_code, result.get("error", "CEP não encontrado"))
                    info_message.value = ""
            except ApiError as exc:
                self.set_error(zip_code, str(exc))
                info_message.value = ""

            self.page.update()

        def geocodify(_=None):
            """Geocodifica o endereço completo."""
            self.clear_errors(number, street, district, city, state, zip_code)
            errors = []
            valid = True

            if not self.require_text(street, "Informe o logradouro.", 2):
                errors.append("Logradouro: informe pelo menos 2 caracteres.")
                valid = False
            if not self.require_text(number, "Informe o número.", 1):
                errors.append("Número: informe o número.")
                valid = False
            if not self.require_text(district, "Informe o bairro.", 2):
                errors.append("Bairro: informe pelo menos 2 caracteres.")
                valid = False
            if not self.require_text(city, "Informe a cidade.", 2):
                errors.append("Cidade: informe pelo menos 2 caracteres.")
                valid = False
            if not self.require_text(state, "Informe a UF.", 2):
                errors.append("UF: informe a UF com 2 letras.")
                valid = False
            if len((state.value or "").strip()) != 2:
                self.set_error(state, "Informe com 2 letras.")
                valid = False
            if len(self.only_digits(zip_code.value)) != 8:
                self.set_error(zip_code, "Informe 8 dígitos.")
                errors.append("CEP: informe 8 dígitos.")
                valid = False

            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                geocoded_address_text.value = ""
                geocoded_coords.value = ""
                self.page.update()
                return

            error_message.value = ""
            info_message.value = "Localizando endereço..."
            geocoded_address_text.value = ""
            geocoded_coords.value = ""
            self.page.update()

            try:
                payload = {
                    "logradouro": street.value.strip(),
                    "numero": number.value.strip(),
                    "complemento": complement.value.strip() or None,
                    "bairro": district.value.strip(),
                    "cidade": city.value.strip(),
                    "estado": state.value.strip().upper(),
                    "cep": self.only_digits(zip_code.value),
                }
                result = self.api.request(
                    "POST",
                    f'/clientes/{client["id"]}/enderecos/geocodificar',
                    json=payload
                )

                if result.get("success"):
                    # Mostrar endereço geocodificado
                    geocoded_address_text.value = result.get("endereco_formatado") or "Endereço não formatado"
                    lat = result.get("latitude")
                    lng = result.get("longitude")
                    if lat and lng:
                        geocoded_coords.value = f"Coordenadas: {lat:.4f}, {lng:.4f}"
                    info_message.value = "✓ Endereço localizado! Clique em Salvar para confirmar."
                else:
                    error_message.value = result.get("error", "Não foi possível localizar o endereço")
                    geocoded_address_text.value = ""
                    geocoded_coords.value = ""
                    info_message.value = ""
            except ApiError as exc:
                error_message.value = str(exc)
                geocoded_address_text.value = ""
                geocoded_coords.value = ""
                info_message.value = ""

            self.page.update()

        def save(_):
            """Salva o endereço após confirmação."""
            if not geocoded_address_text.value:
                error_message.value = "Você deve geocodificar o endereço primeiro. Clique em 'Localizar endereço'."
                self.page.update()
                return

            payload = {
                "logradouro": street.value.strip(),
                "numero": number.value.strip(),
                "complemento": complement.value.strip() or None,
                "bairro": district.value.strip(),
                "cidade": city.value.strip(),
                "estado": state.value.strip().upper(),
                "cep": self.only_digits(zip_code.value),
                "tipo": "OUTRO",  # Campo tipo não mais editável, sempre "OUTRO"
            }

            try:
                if address:
                    self.api.request(
                        "PUT",
                        f'/clientes/{client["id"]}/enderecos/{address["id"]}',
                        json=payload,
                    )
                    message = "Endereço atualizado."
                else:
                    self.api.request("POST", f'/clientes/{client["id"]}/enderecos', json=payload)
                    message = "Endereço cadastrado."

                self.close_dialog(dialog)
                self.notify(message)

                # Callback para retornar ao pedido/pai sem fechar
                if on_return:
                    on_return()
                    self.page.update()
                # Se não há callback, atualiza apenas addresses_dialog
                elif parent_dialog:
                    self.addresses_dialog(client, on_return)
                else:
                    self.addresses_dialog(client)

            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return

        # Observação: se editando endereço existente, não geocodifica novamente
        if address is not None:
            geocoded_address_text.value = address.get("endereco_formatado") or f"{address.get('logradouro')}, {address.get('numero')}"
            if address.get("latitude") and address.get("longitude"):
                geocoded_coords.value = f"Coordenadas: {float(address['latitude']):.4f}, {float(address['longitude']):.4f}"

        actions_list = [
            ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
        ]
        if not address:
            actions_list.append(ft.TextButton("Localizar endereço", on_click=geocodify, icon=ft.Icons.LOCATION_ON))
        actions_list.append(ft.FilledButton("Salvar", on_click=save))

        dialog = ft.AlertDialog(
            title=ft.Text("Editar endereço" if address else "Novo endereço"),
            content=ft.Column([
                error_message,
                info_message,
                ft.Divider(height=10),
                zip_code,
                street,
                number,
                complement,
                district,
                city,
                state,
                ft.Divider(height=10),
                ft.Text("Endereço encontrado:", weight=ft.FontWeight.BOLD, size=12),
                geocoded_address_text,
                geocoded_coords,
            ], tight=True, width=480, height=600, scroll=ft.ScrollMode.AUTO),
            actions=actions_list,
        )

        # Se não estiver editando, configurar on_blur no CEP
        if address is None:
            zip_code.on_blur = lookup_cep_auto

        self.open_dialog(dialog)

    def confirm_delete_address(self, client, address, parent_dialog, on_return=None):
        def delete(_):
            try:
                self.api.request("DELETE", f'/clientes/{client["id"]}/enderecos/{address["id"]}')
                dialog.open = False
                parent_dialog.open = False
                self.notify("Endereço excluído.")
                if on_return:
                    on_return()
                else:
                    self.addresses_dialog(client)
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir endereço"),
            content=ft.Text(f'Deseja excluir "{address["logradouro"]}, {address["numero"]}"?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)

    def set_client_status(self, client_id, active):
        try:
            self.api.request("PATCH", f"/clientes/{client_id}/status", json={"ativo": active})
            self.notify("Cliente ativado." if active else "Cliente desativado.")
            self.clients_view()
        except ApiError as exc:
            self.notify(str(exc), True)

    def confirm_delete_client(self, client):
        def delete(_):
            try:
                self.api.request("DELETE", f'/clientes/{client["id"]}')
                dialog.open = False
                self.notify("Cliente excluído.")
                self.clients_view()
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir cliente"),
            content=ft.Text(f'Deseja excluir "{client["nome"]}"?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)

    def products_view(self, search="", offset=0):
        page_size = 10
        try:
            products = self.api.request("GET", f"/produtos?limit={page_size}&offset={offset}")
            if search.strip():
                term = search.strip().lower()
                products = [
                    item for item in products
                    if term in item["nome"].lower() or term in (item.get("descricao") or "").lower()
                ]
            search_field = ft.TextField(
                label="Buscar produto",
                value=search,
                prefix_icon=ft.Icons.SEARCH,
                on_submit=lambda event: self.products_view(event.control.value),
            )
            rows = []
            for item in products:
                status = "Ativo" if item["ativo"] else "Inativo"
                rows.append(ft.ListTile(
                    leading=ft.Icon(ft.Icons.INVENTORY_2),
                    title=ft.Text(item["nome"]),
                    subtitle=ft.Text(
                        f'R$ {float(item["valor_declarado"]):.2f} · {item["peso"]} kg · {status}'
                    ),
                    trailing=ft.Row([
                        ft.IconButton(ft.Icons.EDIT, tooltip="Editar produto",
                                      on_click=lambda _, product=item: self.product_dialog(product)),
                        ft.IconButton(
                            ft.Icons.TOGGLE_ON if item["ativo"] else ft.Icons.TOGGLE_OFF,
                            icon_color=ft.Colors.GREEN if item["ativo"] else ft.Colors.RED,
                            tooltip="Desativar produto" if item["ativo"] else "Ativar produto",
                            on_click=lambda _, product=item: self.set_product_status(
                                product["id"], not product["ativo"]
                            ),
                        ),
                        ft.IconButton(ft.Icons.DELETE, tooltip="Excluir produto",
                                      icon_color=ft.Colors.RED_700,
                                      on_click=lambda _, product=item: self.confirm_delete_product(product)),
                    ], tight=True),
                ))
            self.content.controls = [
                self.header_bar("Produtos", f"{len(products)} produto(s)", [
                    ft.FilledButton("Novo produto", icon=ft.Icons.ADD,
                                    on_click=lambda _: self.product_dialog()),
                ]),
                ft.Container(ft.Row([
                    search_field,
                    ft.IconButton(ft.Icons.SEARCH, tooltip="Buscar", on_click=lambda _: self.products_view(search_field.value, 0)),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.products_view()),
                    self.page_controls(
                        lambda _: self.products_view(search, max(0, offset - page_size)),
                        lambda _: self.products_view(search, offset + page_size),
                        can_previous=offset > 0,
                        can_next=len(products) == page_size and not search.strip(),
                    ),
                ]), padding=20),
                ft.Container(ft.Column(rows or [ft.Text("Nenhum produto encontrado.")]), padding=10),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def product_dialog(self, product=None):
        error_message = ft.Text("", color=ft.Colors.RED_700)
        name = ft.TextField(label="Nome", value=(product or {}).get("nome", ""))
        description = ft.TextField(label="Descrição", value=(product or {}).get("descricao") or "", multiline=True)
        weight = ft.TextField(label="Peso", value=str((product or {}).get("peso") or "0"))
        volume = ft.TextField(label="Volume", value=str((product or {}).get("volume") or "0"))
        declared = ft.TextField(label="Valor declarado", value=str((product or {}).get("valor_declarado") or "0"))

        def save(_):
            self.clear_errors(name, weight, volume, declared)
            errors = []
            valid = True
            if not self.require_text(name, "Informe pelo menos 2 caracteres.", 2):
                errors.append("Nome: informe pelo menos 2 caracteres.")
                valid = False
            if not self.validate_positive_number(weight, "Informe um peso igual ou maior que zero."):
                errors.append("Peso: informe um valor maior ou igual a zero.")
                valid = False
            if not self.validate_positive_number(volume, "Informe um volume igual ou maior que zero."):
                errors.append("Volume: informe um valor maior ou igual a zero.")
                valid = False
            if not self.validate_positive_number(declared, "Informe um valor igual ou maior que zero."):
                errors.append("Valor declarado: informe um valor maior ou igual a zero.")
                valid = False
            if not valid:
                error_message.value = "; ".join(errors) if errors else "Corrija os campos destacados."
                self.page.update()
                return
            payload = {
                "nome": name.value.strip(),
                "descricao": description.value.strip() or None,
                "peso": self.money(weight.value),
                "volume": self.money(volume.value),
                "valor_declarado": self.money(declared.value),
            }
            try:
                if product:
                    self.api.request("PUT", f'/produtos/{product["id"]}', json=payload)
                    message = "Produto atualizado."
                else:
                    self.api.request("POST", "/produtos", json=payload)
                    message = "Produto cadastrado."
                self.close_dialog(dialog)
                self.notify(message)
                self.products_view()
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Editar produto" if product else "Novo produto"),
            content=ft.Column([error_message, name, description, weight, volume, declared], tight=True, width=380, height=420, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                     ft.FilledButton("Salvar", on_click=save)],
        )
        self.open_dialog(dialog)

    def set_product_status(self, product_id, active):
        try:
            self.api.request("PATCH", f"/produtos/{product_id}/status", json={"ativo": active})
            self.notify("Produto ativado." if active else "Produto desativado.")
            self.products_view()
        except ApiError as exc:
            self.notify(str(exc), True)

    def confirm_delete_product(self, product):
        def delete(_):
            try:
                self.api.request("DELETE", f'/produtos/{product["id"]}')
                dialog.open = False
                self.notify("Produto excluído.")
                self.products_view()
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir produto"),
            content=ft.Text(f'Deseja excluir "{product["nome"]}"?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)

    def users_view(self, search="", offset=0):
        if self.user["perfil"] not in {"ADMIN", "GESTOR"}:
            self.content.controls = [
                ft.Container(self.heading("Usuários", "Acesso restrito a administradores e gestores."), padding=20),
            ]
            self.page.update()
            return
        page_size = 10
        try:
            users = self.api.request("GET", f"/usuarios?limit={page_size}&offset={offset}")
            if self.user["perfil"] == "GESTOR":
                users = [item for item in users if item.get("perfil") == "MOTORISTA"]
            if search.strip():
                term = search.strip().lower()
                users = [
                    item for item in users
                    if term in item["nome"].lower() or term in item["email"].lower() or term in item["perfil"].lower()
                ]
            search_field = ft.TextField(
                label="Buscar usuário",
                value=search,
                prefix_icon=ft.Icons.SEARCH,
                on_submit=lambda event: self.users_view(event.control.value),
            )
            rows = []
            for item in users:
                status = "Ativo" if item["ativo"] else "Inativo"
                rows.append(ft.ListTile(
                    leading=ft.Icon(ft.Icons.PERSON),
                    title=ft.Text(item["nome"]),
                    subtitle=ft.Text(f'{item["email"]} · {item["perfil"]} · {status}'),
                    trailing=ft.Row([
                        ft.IconButton(ft.Icons.EDIT, tooltip="Editar usuário",
                                      on_click=lambda _, user=item: self.user_dialog(user)),
                        ft.IconButton(
                            ft.Icons.TOGGLE_ON if item["ativo"] else ft.Icons.TOGGLE_OFF,
                            icon_color=ft.Colors.GREEN if item["ativo"] else ft.Colors.RED,
                            tooltip="Desativar usuário" if item["ativo"] else "Ativar usuário",
                            on_click=lambda _, user=item: self.set_user_status(
                                user["id"], not user["ativo"], user=user
                            ),
                        ),
                        ft.IconButton(ft.Icons.DELETE, tooltip="Excluir usuário",
                                      icon_color=ft.Colors.RED_700,
                                      on_click=lambda _, user=item: self.confirm_delete_user(user)),
                    ], tight=True),
                ))
            self.content.controls = [
                self.header_bar("Usuários", f"{len(users)} usuário(s)", [
                    ft.FilledButton("Novo usuário", icon=ft.Icons.ADD,
                                    on_click=lambda _: self.user_dialog()),
                ]),
                ft.Container(ft.Row([
                    search_field,
                    ft.IconButton(ft.Icons.SEARCH, tooltip="Buscar", on_click=lambda _: self.users_view(search_field.value, 0)),
                    ft.IconButton(ft.Icons.CLEAR, tooltip="Limpar", on_click=lambda _: self.users_view()),
                    self.page_controls(
                        lambda _: self.users_view(search, max(0, offset - page_size)),
                        lambda _: self.users_view(search, offset + page_size),
                        can_previous=offset > 0,
                        can_next=len(users) == page_size and not search.strip(),
                    ),
                ]), padding=20),
                ft.Container(ft.Column(rows or [ft.Text("Nenhum usuário encontrado.")]), padding=10),
            ]
            self.page.update()
        except ApiError as exc:
            self.notify(str(exc), True)

    def user_dialog(self, user=None):
        is_manager = self.user["perfil"] == "GESTOR"
        name = ft.TextField(label="Nome", value=(user or {}).get("nome", ""))
        email = ft.TextField(label="E-mail", value=(user or {}).get("email", ""))
        password = ft.TextField(
            label="Senha",
            value="" if user else "123456",
            password=True,
            can_reveal_password=True,
            helper="Deixe em branco para manter a senha atual." if user else None,
        )
        phone = ft.TextField(label="Telefone", value=(user or {}).get("telefone") or "")
        profile = ft.Dropdown(
            label="Perfil",
            value="MOTORISTA" if is_manager else (user or {}).get("perfil", "GESTOR"),
            options=[self.option(value) for value in (["MOTORISTA"] if is_manager else ["ADMIN", "GESTOR", "MOTORISTA"])],
            disabled=is_manager,
        )
        manager_organization = self.user.get("organizacao") or {}
        manager_organization_id = self.user.get("organizacao_id")
        organization = ft.Dropdown(
            label="Organização",
            value=str(manager_organization_id) if is_manager and manager_organization_id else (
                str((user or {}).get("organizacao_id")) if (user or {}).get("organizacao_id") else None
            ),
            options=(
                [self.option(manager_organization_id, manager_organization.get("nome") or f"Organização #{manager_organization_id}")]
                if is_manager and manager_organization_id
                else []
            ),
            disabled=is_manager,
        )
        error_message = ft.Text("", color=ft.Colors.RED_700)

        def load_organizations():
            if is_manager:
                return
            try:
                orgs = self.api.request("GET", "/organizacoes?limit=100&offset=0")
                organization.options = [self.option(item["id"], item["nome"]) for item in orgs]
                if user and user.get("organizacao_id"):
                    organization.value = str(user["organizacao_id"])
                self.page.update()
            except ApiError as exc:
                self.notify(str(exc), True)

        load_organizations()

        def save(_):
            self.clear_errors(name, email, password, profile, organization)
            # validações e coleta de mensagens para feedback
            errors = []
            if not self.require_text(name, "Informe pelo menos 2 caracteres.", 2):
                errors.append("Nome: informe pelo menos 2 caracteres.")
            if not self.validate_email_field(email):
                errors.append("E-mail: informe um e-mail válido.")
            if not self.require_dropdown(profile, "Selecione o perfil."):
                errors.append("Perfil: selecione o perfil.")
            if not user:
                if len((password.value or "").strip()) < 6:
                    self.set_error(password, "Informe uma senha com pelo menos 6 caracteres.")
                    errors.append("Senha: informe pelo menos 6 caracteres.")
            else:
                if (password.value or "").strip() and len(password.value.strip()) < 6:
                    self.set_error(password, "A nova senha deve ter pelo menos 6 caracteres.")
                    errors.append("Senha: a nova senha deve ter pelo menos 6 caracteres.")
            if errors:
                # mostra mensagens específicas dentro do diálogo e mantém os campos
                error_message.value = "; ".join(errors)
                self.page.update()
                return
            payload = {
                "nome": name.value.strip(),
                "email": email.value.strip(),
                "senha": password.value.strip() or None,
                "telefone": phone.value.strip() or None,
                "perfil": "MOTORISTA" if is_manager else profile.value,
                "organizacao_id": manager_organization_id if is_manager else (
                    int(organization.value) if organization.value else None
                ),
            }
            try:
                if user:
                    self.api.request("PUT", f'/usuarios/{user["id"]}', json=payload)
                    message = "Usuário atualizado."
                else:
                    self.api.request("POST", "/usuarios", json=payload)
                    message = "Usuário cadastrado."
                # sucesso: fecha diálogo e atualiza lista
                self.close_dialog(dialog)
                self.notify(message)
                self.users_view()
            except ApiError as exc:
                # não fecha o diálogo automaticamente; mostra erro detalhado dentro do diálogo
                err_msg = str(exc)
                error_message.value = f"Não foi possível salvar: {err_msg}"
                self.page.update()
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Editar usuário" if user else "Novo usuário"),
            content=ft.Column([error_message, name, email, password, phone, profile, organization], tight=True, width=380, height=420, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                     ft.FilledButton("Salvar", on_click=save)],
        )
        self.open_dialog(dialog)

    def _has_other_admin(self, target_user_id):
        limit = 100
        offset = 0
        while True:
            users = self.api.request("GET", f"/usuarios?limit={limit}&offset={offset}")
            if any(
                item.get("perfil") == "ADMIN" and item.get("id") != target_user_id
                for item in users
            ):
                return True
            if len(users) < limit:
                return False
            offset += limit

    def _confirm_admin_user_action(self, user, action, method, path, payload_factory, success_message):
        action_title = "exclusão" if action == "excluir" else "desativação"
        password = ft.TextField(
            label="Senha do usuário autenticado",
            password=True,
            can_reveal_password=True,
        )
        error_message = ft.Text("", color=ft.Colors.RED_700)

        def confirm(_):
            if not (password.value or "").strip():
                error_message.value = "Informe sua senha para confirmar esta operação."
                self.page.update()
                return
            try:
                self.api.request(method, path, json=payload_factory(password.value))
            except ApiError as exc:
                error_message.value = str(exc)
                self.page.update()
                return
            self.close_dialog(dialog)
            self.notify(success_message)
            self.users_view()

        dialog = ft.AlertDialog(
            title=ft.Text(f"Confirmar {action_title} de ADMIN"),
            content=ft.Column([
                ft.Text(
                    f'Informe sua senha para {action} o usuário ADMIN "{user["nome"]}".'
                ),
                password,
                error_message,
            ], tight=True, width=420),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Confirmar", on_click=confirm),
            ],
        )
        self.open_dialog(dialog)

    def _prepare_admin_user_action(self, user, action):
        try:
            has_other_admin = self._has_other_admin(user["id"])
        except ApiError as exc:
            self.notify(str(exc), True)
            return False
        if not has_other_admin:
            self.notify(
                f"Não é possível {action} o único ADMIN cadastrado. "
                "Cadastre outro ADMIN antes de realizar esta operação.",
                True,
            )
            return False
        return True

    def set_user_status(self, user_id, active, user=None):
        if not active and user and user.get("perfil") == "ADMIN":
            if not self._prepare_admin_user_action(user, "desativar"):
                return
            self._confirm_admin_user_action(
                user,
                "desativar",
                "PATCH",
                f"/usuarios/{user_id}/status",
                lambda password: {"ativo": False, "senha": password},
                "Usuário desativado.",
            )
            return
        try:
            self.api.request("PATCH", f"/usuarios/{user_id}/status", json={"ativo": active})
            self.notify("Usuário ativado." if active else "Usuário desativado.")
            self.users_view()
        except ApiError as exc:
            self.notify(str(exc), True)

    def confirm_delete_user(self, user):
        if user.get("perfil") == "ADMIN":
            if not self._prepare_admin_user_action(user, "excluir"):
                return
            self._confirm_admin_user_action(
                user,
                "excluir",
                "DELETE",
                f'/usuarios/{user["id"]}',
                lambda password: {"senha": password},
                "Usuário excluído.",
            )
            return

        def delete(_):
            try:
                self.api.request("DELETE", f'/usuarios/{user["id"]}')
                dialog.open = False
                self.notify("Usuário excluído.")
                self.users_view()
            except ApiError as exc:
                self.page.update()
                self.notify(str(exc), True)
                return

        dialog = ft.AlertDialog(
            title=ft.Text("Excluir usuário"),
            content=ft.Text(f'Deseja excluir "{user["nome"]}"?'),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda _: self.close_dialog(dialog)),
                ft.FilledButton("Excluir", icon=ft.Icons.DELETE, on_click=delete),
            ],
        )
        self.open_dialog(dialog)
