from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import get_db
from .models import (
    ComprovanteEntrega,
    Entrega,
    HistoricoEntrega,
    Ocorrencia,
    Organizacao,
    Pedido,
    PedidoItem,
    Perfil,
    Rota,
    RotaEntrega,
    RotaHistorico,
    StatusEntrega,
    StatusPedido,
    StatusRota,
    TipoEventoRota,
    Usuario,
    Veiculo,
    Endereco,
    now as current_time,
)
from .security import require_roles
from .services.google_maps_service import get_geocoding_service

admin = require_roles(Perfil.ADMIN)
staff = require_roles(Perfil.ADMIN, Perfil.GESTOR)
delivery_roles = require_roles(Perfil.ADMIN, Perfil.GESTOR, Perfil.MOTORISTA)

ACTIVE_ROUTE_STATUSES = {
    StatusRota.RASCUNHO,
    StatusRota.OTIMIZANDO,
    StatusRota.PLANEJADA,
    StatusRota.AGUARDANDO_ACEITE,
    StatusRota.AGUARDANDO_MOTORISTA,
    StatusRota.AGUARDANDO_VEICULO,
    StatusRota.PRONTA,
    StatusRota.EM_EXECUCAO,
    StatusRota.PAUSADA,
}

TERMINAL_DELIVERY_STATUSES = {
    StatusEntrega.ENTREGUE,
    StatusEntrega.NAO_ENTREGUE,
    StatusEntrega.CANCELADA,
}

PENDING_DELIVERY_STATUSES = {
    StatusEntrega.AGUARDANDO_COLETA,
    StatusEntrega.COLETADA,
    StatusEntrega.EM_ROTA,
}

PLANNABLE_DELIVERY_STATUSES = {StatusEntrega.AGUARDANDO_COLETA}


def get_or_404(db: Session, model, item_id: int):
    item = db.get(model, item_id)
    if not item:
        raise HTTPException(404, "Registro não encontrado")
    return item


def commit(db: Session):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Registro duplicado ou relacionamento inválido") from exc
    except Exception as exc:
        db.rollback()
        raise HTTPException(500, "Não foi possível persistir a operação") from exc


def lock_route_planning_rows(db: Session, model, ids):
    # All planners take the same locks in ascending order before checking links.
    for item_id in sorted(set(ids)):
        db.scalar(
            select(model.id)
            .where(model.id == item_id)
            .with_hint(model, "WITH (UPDLOCK, HOLDLOCK)", dialect_name="mssql")
            .with_for_update()
        )


def validate_driver(db: Session, driver_id: int) -> Usuario:
    driver = get_or_404(db, Usuario, driver_id)
    if driver.perfil != Perfil.MOTORISTA or not driver.ativo:
        raise HTTPException(422, "O motorista deve possuir perfil MOTORISTA e estar ativo")
    return driver


def validate_organization(db: Session, organization_id: int) -> Organizacao:
    organization = get_or_404(db, Organizacao, organization_id)
    if not organization.ativo:
        raise HTTPException(422, "Organização inativa não pode receber veículos")
    return organization


def ensure_vehicle_access_scope(user: Usuario, vehicle: Veiculo):
    if user.perfil == Perfil.ADMIN:
        return
    if user.perfil == Perfil.GESTOR:
        if user.organizacao_id is None or vehicle.organizacao_id != user.organizacao_id:
            raise HTTPException(403, "Acesso negado ao veículo de outra organização")
        return
    if user.perfil == Perfil.MOTORISTA:
        if vehicle.motorista_id != user.id or vehicle.organizacao_id != user.organizacao_id:
            raise HTTPException(403, "Acesso negado ao veículo de outro motorista")
        return
    raise HTTPException(403, "Perfil sem permissão para esta operação")


def ensure_vehicle_payload_scope(user: Usuario, data):
    if user.perfil == Perfil.ADMIN:
        return
    if user.perfil == Perfil.GESTOR:
        if user.organizacao_id is None:
            raise HTTPException(403, "Gestor sem organização não pode gerir veículos")
        if data.organizacao_id is not None and data.organizacao_id != user.organizacao_id:
            raise HTTPException(403, "Gestor só pode gerir veículos de sua organização")
        data.organizacao_id = user.organizacao_id
        return
    raise HTTPException(403, "Perfil sem permissão para esta operação")


def ensure_manageable_user_payload(current: Usuario, data):
    if current.perfil == Perfil.ADMIN:
        return
    if current.perfil != Perfil.GESTOR:
        raise HTTPException(403, "Perfil sem permissão para esta operação")
    if data.perfil != Perfil.MOTORISTA:
        raise HTTPException(403, "Gestor só pode criar ou alterar usuários com perfil MOTORISTA")
    if current.organizacao_id is None:
        raise HTTPException(403, "Gestor sem organização não pode gerir usuários")
    if data.organizacao_id is not None and data.organizacao_id != current.organizacao_id:
        raise HTTPException(403, "Gestor só pode gerir usuários de sua organização")
    data.organizacao_id = current.organizacao_id


def report_organization_scope(user: Usuario) -> int | None:
    if user.perfil == Perfil.ADMIN:
        return None
    if user.perfil == Perfil.GESTOR and user.organizacao_id is not None:
        return user.organizacao_id
    raise HTTPException(403, "Perfil sem permissão para esta operação")


def ensure_organization_access(user: Usuario, organization_id: int | None) -> None:
    scope = report_organization_scope(user)
    if scope is not None and scope != organization_id:
        raise HTTPException(403, "Acesso negado a recurso de outra organização")


def address_outside_organization(organization_id: int | None):
    other_organizations = select(Organizacao.id).where(Organizacao.endereco_id == Endereco.id)
    owned_by_another = Endereco.organizacao_id.is_not(None)
    if organization_id is not None:
        other_organizations = other_organizations.where(Organizacao.id != organization_id)
        owned_by_another = owned_by_another & (Endereco.organizacao_id != organization_id)
    return owned_by_another | other_organizations.exists()


def ensure_address_organization(db: Session, address: Endereco, organization_id: int | None) -> None:
    if db.scalar(select(Endereco.id).where(Endereco.id == address.id, address_outside_organization(organization_id))) is not None:
        raise HTTPException(422, "Endereço pertence a outra organização")


def get_scoped_order(db: Session, order_id: int, user: Usuario) -> Pedido:
    order = get_or_404(db, Pedido, order_id)
    ensure_organization_access(user, order.organizacao_id)
    return order


def get_scoped_delivery(db: Session, delivery_id: int, user: Usuario) -> Entrega:
    delivery = get_or_404(db, Entrega, delivery_id)
    if user.perfil == Perfil.MOTORISTA:
        if delivery.entregador_id != user.id or delivery.pedido.organizacao_id not in (None, user.organizacao_id):
            raise HTTPException(403, "Entrega não atribuída ao usuário")
    else:
        ensure_organization_access(user, delivery.pedido.organizacao_id)
    return delivery


def validate_driver_organization(db: Session, driver_id: int, organization_id: int | None) -> Usuario:
    driver = validate_driver(db, driver_id)
    if organization_id is not None and driver.organizacao_id != organization_id:
        raise HTTPException(422, "Motorista deve pertencer à organização do recurso")
    return driver


def ensure_user_management_scope(current: Usuario, target: Usuario):
    if current.perfil == Perfil.ADMIN:
        return
    if current.perfil != Perfil.GESTOR:
        raise HTTPException(403, "Perfil sem permissão para esta operação")
    if current.organizacao_id is None:
        raise HTTPException(403, "Gestor sem organização não pode gerir usuários")
    if target.perfil != Perfil.MOTORISTA:
        raise HTTPException(403, "Gestor só pode gerir usuários com perfil MOTORISTA")
    if target.organizacao_id != current.organizacao_id:
        raise HTTPException(403, "Gestor só pode gerir usuários de sua organização")


def order_has_delivery(db: Session, order_id: int) -> bool:
    return bool(db.scalar(select(func.count()).select_from(Entrega).where(Entrega.pedido_id == order_id)))


def recalculate_order_total(order: Pedido):
    order.valor_total = sum((item.valor_unitario * item.quantidade for item in order.itens), Decimal("0"))


def ensure_route_access_scope(user: Usuario, rota: Rota):
    if user.perfil == Perfil.ADMIN:
        return
    if user.perfil == Perfil.GESTOR:
        if user.organizacao_id is None or rota.organizacao_id != user.organizacao_id:
            raise HTTPException(403, "Acesso negado à rota de outra organização")
        return
    if user.perfil == Perfil.MOTORISTA:
        if rota.motorista_id != user.id or rota.organizacao_id != user.organizacao_id:
            raise HTTPException(403, "Acesso negado à rota de outro motorista")
        return
    raise HTTPException(403, "Perfil sem permissão para esta operação")


def ensure_route_payload_scope(user: Usuario, data):
    if user.perfil == Perfil.ADMIN:
        return
    if user.perfil == Perfil.GESTOR:
        if user.organizacao_id is None:
            raise HTTPException(403, "Gestor sem organização não pode gerir rotas")
        if data.organizacao_id is not None and data.organizacao_id != user.organizacao_id:
            raise HTTPException(403, "Gestor só pode gerir rotas de sua organização")
        data.organizacao_id = user.organizacao_id
        return
    raise HTTPException(403, "Perfil sem permissão para esta operação")


def validate_route_delivery_entries(db: Session, route_data, user: Usuario, route_id: int):
    entrega_ids = set()
    for entry in route_data.entregas:
        if entry.entrega_id in entrega_ids:
            raise HTTPException(422, "Uma entrega só pode ser adicionada uma vez à rota")
        entrega_ids.add(entry.entrega_id)
        entrega = get_or_404(db, Entrega, entry.entrega_id)
        ensure_organization_access(user, entrega.pedido.organizacao_id)
        if entrega.pedido.organizacao_id not in (None, route_data.organizacao_id):
            raise HTTPException(422, "Entrega deve pertencer à organização da rota")
        if entrega.status == StatusEntrega.CANCELADA:
            raise HTTPException(422, "Entrega cancelada não pode fazer parte da rota")
        if route_data.status in ACTIVE_ROUTE_STATUSES:
            ensure_no_other_active_route(db, entrega, route_id)


def ensure_delivery_can_be_routed(db: Session, pedido: Pedido, delivery: Entrega):
    if pedido.status in {StatusPedido.FINALIZADO, StatusPedido.CANCELADO}:
        raise HTTPException(422, f"Pedido {pedido.id} não pode entrar em nova rota no estado {pedido.status.value}")
    if delivery.status not in PLANNABLE_DELIVERY_STATUSES:
        raise HTTPException(422, f"Entrega {delivery.id} no estado {delivery.status.value} não pode entrar em nova rota")

    ensure_no_other_active_route(db, delivery)


def ensure_no_other_active_route(db: Session, delivery: Entrega, route_id: int | None = None):
    statement = (
        select(Rota.id)
        .join(RotaEntrega, RotaEntrega.rota_id == Rota.id)
        .where(RotaEntrega.entrega_id == delivery.id, Rota.status.in_(ACTIVE_ROUTE_STATUSES))
    )
    if route_id is not None:
        statement = statement.where(Rota.id != route_id)
    active_route = db.scalar(statement)
    if active_route is not None:
        raise HTTPException(422, f"Entrega {delivery.id} já está vinculada à rota ativa {active_route}")


def route_has_pending_deliveries(db: Session, rota: Rota) -> bool:
    for entry in rota.entregas:
        deliver = db.get(Entrega, entry.entrega_id)
        if deliver is None:
            continue
        if deliver.status not in TERMINAL_DELIVERY_STATUSES:
            return True
    return False


def recalculate_route_progress(db: Session, rota: Rota) -> int:
    total = len(rota.entregas or [])
    if total == 0:
        rota.progresso_percentual = 0
        return 0

    processed = 0
    for entry in rota.entregas:
        deliver = db.get(Entrega, entry.entrega_id)
        if deliver is not None and deliver.status in TERMINAL_DELIVERY_STATUSES:
            processed += 1

    rota.progresso_percentual = min(100, int(round((processed / total) * 100)))
    return rota.progresso_percentual


def finalize_route_if_complete(db: Session, rota: Rota, user_id: int):
    if rota.status in {StatusRota.FINALIZADA, StatusRota.CANCELADA}:
        return False
    if rota.status not in {StatusRota.EM_EXECUCAO, StatusRota.PAUSADA}:
        return False
    if route_has_pending_deliveries(db, rota):
        return False

    previous_status = rota.status
    rota.status = StatusRota.FINALIZADA
    rota.progresso_percentual = 100
    if rota.data_conclusao is None:
        rota.data_conclusao = current_time()
    rota.historico.append(RotaHistorico(
        evento=TipoEventoRota.FINALIZADA,
        status_anterior=previous_status.value if previous_status else None,
        status_novo=StatusRota.FINALIZADA.value,
        observacao="Rota concluída automaticamente após processamento de todas as entregas",
        entrega_id=None,
        alterado_por=user_id,
    ))
    return True


def apply_delivery_status(db: Session, delivery: Entrega, new_status: StatusEntrega, observation: str | None, user_id: int):
    if delivery.status == StatusEntrega.ENTREGUE and new_status != StatusEntrega.ENTREGUE:
        raise HTTPException(422, "Entrega ENTREGUE não pode voltar a um estado operacional")
    previous = delivery.status
    delivery.status = new_status
    if new_status == StatusEntrega.COLETADA and not delivery.data_coleta:
        delivery.data_coleta = current_time()
    if new_status == StatusEntrega.ENTREGUE:
        delivery.data_entrega = current_time()
        order = delivery.pedido
        relevant = db.scalars(select(Entrega).where(Entrega.pedido_id == order.id)).all()
        if relevant and all(item.status in TERMINAL_DELIVERY_STATUSES for item in relevant):
            order.status = StatusPedido.FINALIZADO
    db.add(HistoricoEntrega(
        entrega_id=delivery.id,
        status_anterior=previous.value,
        status_novo=new_status.value,
        observacao=observation,
        alterado_por=user_id,
    ))

    route = db.scalar(
        select(Rota)
        .join(RotaEntrega, RotaEntrega.rota_id == Rota.id)
        .where(RotaEntrega.entrega_id == delivery.id)
        .where(Rota.status.in_({StatusRota.EM_EXECUCAO, StatusRota.PAUSADA, StatusRota.PRONTA}))
        .limit(1)
    )
    if route is not None:
        recalculate_route_progress(db, route)
        finalize_route_if_complete(db, route, user_id)


def geocode_address(db: Session, endereco: Endereco) -> dict:
    """
    Geocodifica um endereço usando Google Maps.
    
    Atualiza os campos:
    - latitude
    - longitude
    - endereco_formatado
    - place_id
    
    Args:
        db: Sessão do banco
        endereco: Objeto Endereco a geocodificar
        
    Returns:
        Dicionário com resultado:
        {
            "success": bool,
            "endereco_formatado": str | None,
            "latitude": float | None,
            "longitude": float | None,
            "place_id": str | None,
            "error": str | None,
        }
    """
    try:
        # Construir query apenas com os campos que afetam a geolocalização.
        # O complemento é persistido no banco, mas não deve ser enviado ao Nominatim/Google
        # porque ele pode quebrar o match do endereço ou gerar resultados inválidos.
        parts = [
            endereco.logradouro,
            endereco.numero,
            endereco.bairro,
            endereco.cidade,
            endereco.estado,
            endereco.cep,
        ]
        query = ", ".join(str(p) for p in parts if p)
        if "brasil" not in query.lower() and "brazil" not in query.lower():
            query = f"{query}, Brasil"
        
        if not query.strip():
            return {
                "success": False,
                "error": "Endereço vazio",
            }
        

        # Chamar provedor de geocodificação configurado (Google ou Nominatim)
        geocoder = get_geocoding_service()
        response = geocoder.geocode(query)

        
        if not isinstance(response, dict):
            return {
                "success": False,
                "error": "Resposta inválida da API de geocodificação",
            }
        
        # Verificar status da API
        api_status = response.get("status")
        
        if api_status != "OK":
            provider_name = (getattr(__import__('app.config', fromlist=['settings']).settings, 'geocoding_provider', 'nominatim') or 'nominatim').upper()
            provider_message = response.get("error_message")
            if provider_message:
                error_message = f"Falha no provedor {provider_name} ({api_status})"
            else:
                error_message = f"API Status: {api_status}"
                if api_status == "ZERO_RESULTS":
                    error_message = f"Endereço não encontrado pelo provedor de geocodificação ({provider_name})"
                elif api_status == "INVALID_REQUEST":
                    error_message = f"Requisição inválida para o provedor de geocodificação ({provider_name})"
                elif api_status == "REQUEST_DENIED":
                    error_message = f"Requisição negada pelo provedor de geocodificação ({provider_name})"
                elif api_status == "OVER_QUERY_LIMIT":
                    error_message = f"Limite de requisições excedido no provedor ({provider_name})"
                elif api_status == "UNKNOWN_ERROR":
                    error_message = f"Erro desconhecido no provedor de geocodificação ({provider_name})"

            return {
                "success": False,
                "error": error_message,
            }
        
        results = response.get("results", [])
        if not results:
            return {
                "success": False,
                "error": "Endereço não encontrado",
            }
        
        
        first_result = results[0]
        
        geometry = first_result.get("geometry", {})
        location = geometry.get("location", {})
        
        lat = location.get("lat")
        lng = location.get("lng")
        formatted = first_result.get("formatted_address")
        place_id = first_result.get("place_id")
        
        
        if lat is None or lng is None:
            return {
                "success": False,
                "error": "Coordenadas não encontradas",
            }
        
        # Atualizar o objeto
        endereco.latitude = Decimal(str(lat))
        endereco.longitude = Decimal(str(lng))
        endereco.endereco_formatado = formatted
        endereco.place_id = place_id
        
        
        return {
            "success": True,
            "endereco_formatado": formatted,
            "latitude": float(lat),
            "longitude": float(lng),
            "place_id": place_id,
        }
        
    except Exception as exc:
        return {
            "success": False,
            "error": "Erro ao geocodificar endereço",
        }
