import traceback
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Cliente, ComprovanteEntrega, Endereco, Entrega, Organizacao, Rota, StatusRota
from .route_lifecycle import TERMINAL_DELIVERY_STATUSES, ordered_route_stops
from .route_optimization import alternatives_are_equivalent, serialize_alternatives


def serialize_route_for_driver(db: Session, rota: Rota) -> dict[str, Any]:
    try:
        origem = None
        if rota.origem_endereco_id is not None:
            origem_endereco = db.get(Endereco, rota.origem_endereco_id)
            origem = {
                "endereco_id": rota.origem_endereco_id,
                "logradouro": origem_endereco.logradouro if origem_endereco else None,
                "numero": origem_endereco.numero if origem_endereco else None,
                "complemento": origem_endereco.complemento if origem_endereco else None,
                "bairro": origem_endereco.bairro if origem_endereco else None,
                "cidade": origem_endereco.cidade if origem_endereco else None,
                "estado": origem_endereco.estado if origem_endereco else None,
                "cep": origem_endereco.cep if origem_endereco else None,
                "latitude": float(origem_endereco.latitude) if origem_endereco and origem_endereco.latitude is not None else None,
                "longitude": float(origem_endereco.longitude) if origem_endereco and origem_endereco.longitude is not None else None,
                "endereco_formatado": origem_endereco.endereco_formatado if origem_endereco else None,
            }
        elif rota.organizacao_id:
            org = db.get(Organizacao, rota.organizacao_id)
            if org and org.endereco_id is not None:
                org_endereco = db.get(Endereco, org.endereco_id)
                origem = {
                    "tipo": "organizacao",
                    "organizacao_id": org.id,
                    "nome": org.nome,
                    "endereco_id": org_endereco.id,
                    "logradouro": org_endereco.logradouro if org_endereco else None,
                    "numero": org_endereco.numero if org_endereco else None,
                    "complemento": org_endereco.complemento if org_endereco else None,
                    "bairro": org_endereco.bairro if org_endereco else None,
                    "cidade": org_endereco.cidade if org_endereco else None,
                    "estado": org_endereco.estado if org_endereco else None,
                    "cep": org_endereco.cep if org_endereco else None,
                    "latitude": float(org_endereco.latitude) if org_endereco and org_endereco.latitude is not None else None,
                    "longitude": float(org_endereco.longitude) if org_endereco and org_endereco.longitude is not None else None,
                    "endereco_formatado": org_endereco.endereco_formatado if org_endereco else org.endereco,
                }

        entregas = []
        ordered_entries = ordered_route_stops(rota)
        delivery_ids = [entry.entrega_id for entry in ordered_entries]
        receipts_by_delivery = {
            receipt.entrega_id: receipt
            for receipt in db.scalars(
                select(ComprovanteEntrega).where(ComprovanteEntrega.entrega_id.in_(delivery_ids))
            ).all()
        } if delivery_ids else {}
        for entry in ordered_entries:
            entrega = db.get(Entrega, entry.entrega_id)
            receipt = receipts_by_delivery.get(entry.entrega_id)
            destino = None
            cliente_payload = None
            if entrega and entrega.pedido_id:
                pedido = entrega.pedido
                if pedido and pedido.cliente_id:
                    cliente = db.get(Cliente, pedido.cliente_id)
                    if cliente:
                        cliente_payload = {
                            "id": cliente.id,
                            "nome": cliente.nome,
                            "telefone": cliente.telefone,
                            "observacoes": cliente.observacoes,
                        }
            if entrega and entrega.endereco_destino_id:
                end = db.get(Endereco, entrega.endereco_destino_id)
                if end:
                    destino = {
                        "id": end.id,
                        "logradouro": end.logradouro,
                        "numero": end.numero,
                        "complemento": end.complemento,
                        "bairro": end.bairro,
                        "cidade": end.cidade,
                        "estado": end.estado,
                        "cep": end.cep,
                        "endereco_formatado": end.endereco_formatado,
                        "latitude": float(end.latitude) if end.latitude is not None else None,
                        "longitude": float(end.longitude) if end.longitude is not None else None,
                    }

            payload = {
                "id": entry.id,
                "entrega_id": entry.entrega_id,
                "ordem_visita": entry.ordem_visita,
                "sequencia_otimizada": entry.sequencia_otimizada,
                "status": entrega.status.value if entrega and entrega.status else None,
                "pedido_id": entrega.pedido_id if entrega else None,
                "cliente": cliente_payload,
                "previsao_entrega": entrega.previsao_entrega.isoformat() if entrega and entrega.previsao_entrega else None,
                "observacoes": entrega.observacoes if entrega else None,
                "comprovante": {
                    "nome_recebedor": receipt.nome_recebedor,
                    "documento_recebedor": receipt.documento_recebedor,
                    "observacao": receipt.observacao,
                    "criado_em": receipt.criado_em.isoformat(),
                } if receipt else None,
                "destino": destino,
                "endereco_destino_formatado": destino.get("endereco_formatado") if destino else None,
            }
            entregas.append(payload)

        next_delivery = None
        for item in entregas:
            entrega = db.get(Entrega, item["entrega_id"])
            if entrega is None or entrega.status in TERMINAL_DELIVERY_STATUSES:
                continue
            next_delivery = {
                "entrega_id": item["entrega_id"],
                "pedido_id": item["pedido_id"],
                "ordem_visita": item["ordem_visita"],
                "sequencia_otimizada": item["sequencia_otimizada"],
                "status": entrega.status.value,
                "cliente": item.get("cliente"),
                "destino": item.get("destino"),
                "endereco_destino_formatado": item.get("endereco_destino_formatado"),
            }
            break

        org_payload = None
        if rota.organizacao:
            org_payload = {"id": rota.organizacao.id, "nome": rota.organizacao.nome}
        elif rota.organizacao_id:
            org = db.get(Organizacao, rota.organizacao_id)
            org_payload = {"id": rota.organizacao_id, "nome": org.nome if org else None}

        payload = {
            "id": rota.id,
            "nome": rota.nome,
            "descricao": rota.descricao,
            "organizacao_id": rota.organizacao_id,
            "organizacao": org_payload,
            "veiculo_id": rota.veiculo_id,
            "motorista_id": rota.motorista_id,
            "status": rota.status.value if isinstance(rota.status, StatusRota) else rota.status,
            "data_planejada": rota.data_planejada.isoformat() if rota.data_planejada else None,
            "data_inicio": rota.data_inicio.isoformat() if rota.data_inicio else None,
            "data_conclusao": rota.data_conclusao.isoformat() if rota.data_conclusao else None,
            "origem_endereco_id": rota.origem_endereco_id,
            "destino_endereco_id": rota.destino_endereco_id,
            "carga_confirmada": rota.carga_confirmada,
            "origem": origem,
            "route_geometry": rota.geometria_do_plano,
            "entregas": entregas,
            "proxima_entrega": next_delivery,
            "progresso_percentual": rota.progresso_percentual,
            "distancia_prevista": float(rota.distancia_do_plano or 0),
            "duracao_prevista": float(rota.duracao_do_plano or 0),
            "veiculo": {
                "id": rota.veiculo_id,
                "placa": rota.veiculo.placa,
                "modelo": rota.veiculo.modelo,
                "marca": rota.veiculo.marca,
            } if rota.veiculo else None,
            "motorista": {
                "id": rota.motorista_id,
                "nome": rota.motorista.nome,
                "email": rota.motorista.email,
                "perfil": rota.motorista.perfil.value,
            } if rota.motorista else None,
            "distancia_real": float(rota.distancia_real or 0),
            "duracao_real": float(rota.duracao_real or 0),
            "alternativa_recomendada_id": rota.alternativa_recomendada_id,
            "alternativa_escolhida_id": rota.alternativa_escolhida_id,
            "alternativa_escolhida_por": rota.alternativa_escolhida_por,
            "alternativa_escolhida_em": rota.alternativa_escolhida_em.isoformat() if rota.alternativa_escolhida_em else None,
            "procedencia": rota.procedencia,
            "metricas_estimadas": rota.metricas_estimadas,
            "alternativas": serialize_alternatives(rota),
            "alternativas_equivalentes": alternatives_are_equivalent(rota.alternativas),
            "pode_iniciar": rota.alternativa_escolhida_id is not None,
        }
        return payload
    except Exception:
        print("=== DRIVER CURRENT ROUTE SERIALIZER ERROR ===")
        traceback.print_exc()
        raise
