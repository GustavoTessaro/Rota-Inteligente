from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import lock_rows_for_update
from ..models import (
    Entrega,
    HistoricoEntrega,
    Pedido,
    Rota,
    RotaEntrega,
    RotaHistorico,
    StatusEntrega,
    StatusPedido,
    StatusRota,
    TipoEventoRota,
    now as current_time,
)


TERMINAL_DELIVERY_STATUSES = {
    StatusEntrega.ENTREGUE,
    StatusEntrega.NAO_ENTREGUE,
    StatusEntrega.CANCELADA,
}

def ordered_route_stops(rota: Rota) -> list[RotaEntrega]:
    return sorted(
        rota.entregas,
        key=lambda entry: (
            entry.sequencia_otimizada
            if entry.sequencia_otimizada is not None
            else (entry.ordem_visita or 0),
            entry.id,
        ),
    )


def lock_delivery_transition(db: Session, delivery: Entrega):
    # Serialize the read/recalculate step for deliveries sharing an order or route.
    lock_rows_for_update(db, Pedido, [delivery.pedido_id])
    route_ids = db.scalars(
        select(Rota.id)
        .join(RotaEntrega, RotaEntrega.rota_id == Rota.id)
        .where(RotaEntrega.entrega_id == delivery.id)
        .where(Rota.status.in_({StatusRota.EM_EXECUCAO, StatusRota.PAUSADA, StatusRota.PRONTA}))
    ).all()
    lock_rows_for_update(db, Rota, route_ids)
    db.refresh(delivery)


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
