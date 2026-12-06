"""
Testes de regressão para a seleção de pedidos em Gestão de Entregas.

Valida que a sincronização de estado de checkboxes funciona corretamente:
- Clique individual habilita/desabilita o botão
- "Selecionar Todos" continua funcionando
- "Limpar seleção" funciona
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_delivery_order_toggle_state_update():
    """Verifica que _toggle_delivery_order() atualiza a view corretamente."""
    from unittest.mock import MagicMock, patch
    from app.application import DeliveryApp
    import flet as ft

    # Criar mock do page
    mock_page = MagicMock()
    mock_page.title = ""
    mock_page.theme_mode = None
    mock_page.theme = None
    mock_page.padding = 0

    app = DeliveryApp(mock_page)

    # Estado inicial: sem pedidos selecionados
    app.delivery_management_selection = {"pedido_ids": []}
    assert app.delivery_management_selection["pedido_ids"] == []

    # Mockar delivery_management_view para rastrear chamadas
    view_call_count = 0
    original_view = app.delivery_management_view

    def mock_delivery_management_view():
        nonlocal view_call_count
        view_call_count += 1

    app.delivery_management_view = mock_delivery_management_view

    # Teste 1: Marcar primeiro pedido
    app._toggle_delivery_order(order_id=1, checked=True)
    assert app.delivery_management_selection["pedido_ids"] == [1], "Pedido 1 deveria estar selecionado"
    assert view_call_count == 1, "delivery_management_view() deveria ter sido chamado após toggle individual"

    # Teste 2: Marcar segundo pedido
    app._toggle_delivery_order(order_id=2, checked=True)
    assert app.delivery_management_selection["pedido_ids"] == [1, 2], "Pedidos 1 e 2 deveriam estar selecionados"
    assert view_call_count == 2, "delivery_management_view() deveria ter sido chamado novamente"

    # Teste 3: Desmarcar primeiro pedido
    app._toggle_delivery_order(order_id=1, checked=False)
    assert app.delivery_management_selection["pedido_ids"] == [2], "Apenas pedido 2 deveria estar selecionado"
    assert view_call_count == 3, "delivery_management_view() deveria ter sido chamado novamente"

    # Teste 4: Desmarcar segundo pedido (lista vazia)
    app._toggle_delivery_order(order_id=2, checked=False)
    assert app.delivery_management_selection["pedido_ids"] == [], "Nenhum pedido deveria estar selecionado"
    assert view_call_count == 4, "delivery_management_view() deveria ter sido chamado novamente"

    # Teste 5: Não duplicar ao marcar novamente (e reconstruir view)
    app._toggle_delivery_order(order_id=1, checked=True)
    app._toggle_delivery_order(order_id=1, checked=True)  # Marcar novamente sem desmarcar
    assert app.delivery_management_selection["pedido_ids"] == [1], "Pedido 1 não deveria duplicar"
    # Ambas as chamadas reconstroem a view por consistência
    assert view_call_count == 6, "Ambas as chamadas devem reconstruir a view"


def test_delivery_management_orders_box_uses_column_width_with_vertical_scroll():
    from unittest.mock import MagicMock
    import flet as ft
    from app.application import DeliveryApp

    app = DeliveryApp.__new__(DeliveryApp)
    app.api = MagicMock()
    app.api.request.return_value = []
    app.delivery_management_selection = {"pedido_ids": []}
    app.generated_route = None
    app.content = ft.Column()
    app.page = MagicMock()
    app._load_client_lookup = lambda orders: ({}, {})
    app.header_bar = lambda title, subtitle: ft.Text(title)

    app.delivery_management_view()

    main_layout = app.content.controls[1].content
    assert isinstance(main_layout, ft.ResponsiveRow)
    assert [column.col for column in main_layout.controls] == [
        {"xs": 12, "md": 7}, {"xs": 12, "md": 5},
    ]
    orders_box = main_layout.controls[0].controls[1]
    vertical_scroll = orders_box.content
    assert main_layout.controls[0].horizontal_alignment == ft.CrossAxisAlignment.STRETCH
    assert vertical_scroll.horizontal_alignment == ft.CrossAxisAlignment.STRETCH
    assert vertical_scroll.scroll == ft.ScrollMode.AUTO
    assert orders_box.width is None
    assert orders_box.height == 420


def test_select_all_clears_and_consistency():
    """Verifica que _select_all_orders() e _clear_selected_orders() funcionam."""
    from unittest.mock import MagicMock
    from app.application import DeliveryApp

    mock_page = MagicMock()
    app = DeliveryApp(mock_page)

    app.delivery_management_selection = {"pedido_ids": []}

    # Mockar delivery_management_view
    view_calls = []

    def mock_view():
        view_calls.append(app.delivery_management_selection["pedido_ids"].copy())

    app.delivery_management_view = mock_view

    available_orders = [
        {"id": 1, "numero_pedido": "PED-001"},
        {"id": 2, "numero_pedido": "PED-002"},
        {"id": 3, "numero_pedido": "PED-003"},
    ]

    # Teste 1: Selecionar todos
    app._select_all_orders(available_orders)
    assert app.delivery_management_selection["pedido_ids"] == [1, 2, 3], "Todos os pedidos deveriam estar selecionados"
    assert view_calls[-1] == [1, 2, 3]

    # Teste 2: Limpar seleção
    app._clear_selected_orders()
    assert app.delivery_management_selection["pedido_ids"] == [], "Nenhum pedido deveria estar selecionado"
    assert view_calls[-1] == []


def test_selection_reuses_addresses_until_planning_is_reopened():
    from collections import Counter
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from app.application import DeliveryApp

    app = DeliveryApp(MagicMock())
    responses = {
        "/pedidos?limit=100&offset=0": [
            {"id": 1, "cliente_id": 8, "organizacao_id": 2, "endereco_entrega_id": 80},
            {"id": 2, "cliente_id": 8, "organizacao_id": 2, "endereco_entrega_id": 80},
        ],
        "/clientes": [{"id": 8, "nome": "Cliente de teste"}],
        "/clientes/8/enderecos": [{"id": 80, "logradouro": "Rua A"}],
        "/organizacoes?limit=100&offset=0": [{"id": 2, "endereco_id": 99, "nome": "Organização de teste"}],
        "/organizacoes/2/enderecos": [{"id": 99, "logradouro": "Rua B"}],
    }
    calls = Counter()

    def request(method, path):
        assert method == "GET"
        calls[path] += 1
        return responses.get(path, [])

    def orders_column():
        return app.content.controls[1].content.controls[0]

    def check_order(index, checked):
        checkbox = orders_column().controls[1].content.controls[index].content.controls[0]
        checkbox.value = checked
        checkbox.on_change(SimpleNamespace(control=checkbox))

    app.api.request = request
    app.delivery_management_view()
    assert sum(calls.values()) == 6

    check_order(0, True)
    assert calls["/organizacoes/2/enderecos"] == 1
    check_order(1, True)
    check_order(0, False)
    orders_column().controls[2].controls[0].on_click(None)
    assert app.delivery_management_selection["pedido_ids"] == [1, 2]
    orders_column().controls[2].controls[1].on_click(None)
    assert app.delivery_management_selection["pedido_ids"] == []
    check_order(0, True)
    assert sum(calls.values()) == 7

    responses["/clientes/8/enderecos"][0] = {"id": 80, "logradouro": "Rua atualizada"}
    app.delivery_management_view()
    first_order = orders_column().controls[1].content.controls[0].content.controls
    assert first_order[0].value is True
    assert "Rua atualizada" in first_order[2].value
    assert calls["/clientes/8/enderecos"] == 2


if __name__ == "__main__":
    test_delivery_order_toggle_state_update()
    test_select_all_clears_and_consistency()
    print("✅ Todos os testes de regressão passaram!")
