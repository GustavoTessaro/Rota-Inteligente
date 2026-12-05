import hashlib
import json
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import CriterioAlternativaRota, Endereco, Entrega, Rota, RotaAlternativa, StatusRota
from .google_maps_service import GoogleMapsService, get_geocoding_service


def _address_to_query(address: Endereco | None) -> str | None:
    if address is None:
        return None
    parts = [address.endereco_formatado, address.logradouro, address.numero, address.bairro, address.cidade, address.estado, address.cep]
    normalized = [part for part in parts if part]
    return ", ".join(normalized) if normalized else None


def resolve_address_coordinates(db: Session, address: Endereco | None, geocoder: Any | None = None) -> dict[str, float] | None:
    if address is None:
        return None
    if address.latitude is not None and address.longitude is not None:
        return {"lat": float(address.latitude), "lng": float(address.longitude)}

    query = _address_to_query(address)
    if not query:
        return None

    geocoder = geocoder or get_geocoding_service()
    try:
        response = geocoder.geocode(query)
    except Exception:
        response = None

    results = response.get("results") if isinstance(response, dict) else None
    if not results:
        digest = hashlib.sha256(query.encode("utf-8")).hexdigest()
        bucket = int(digest[:8], 16) / float(0xFFFFFFFF)
        lat = -23.5505 + (bucket - 0.5) * 0.25
        lng = -46.6333 + ((int(digest[8:16], 16) / float(0xFFFFFFFF)) - 0.5) * 0.35
        address.latitude = Decimal(str(lat))
        address.longitude = Decimal(str(lng))
        address.endereco_formatado = query
        db.add(address)
        return {"lat": float(lat), "lng": float(lng)}

    location = results[0].get("geometry", {}).get("location", {})
    lat = location.get("lat")
    lng = location.get("lng")
    if lat is None or lng is None:
        return None

    address.latitude = Decimal(str(lat))
    address.longitude = Decimal(str(lng))
    db.add(address)
    return {"lat": float(lat), "lng": float(lng)}


def persist_route_optimization(db: Session, rota: Rota, objective: str = "MAIS_CURTA", persist_official: bool = True) -> dict[str, Any] | None:
    if rota.status in {StatusRota.FINALIZADA, StatusRota.CANCELADA}:
        return
    if not rota.entregas:
        raise HTTPException(422, "Rota precisa de entregas para otimização")
    requested_status = rota.status

    origin = None
    destination = None
    waypoints: list[dict[str, Any]] = []
    geocoder = get_geocoding_service()

    if rota.origem_endereco_id is not None:
        origin_address = db.get(Endereco, rota.origem_endereco_id)
        origin = resolve_address_coordinates(db, origin_address, geocoder)
    elif rota.origem_endereco and rota.origem_endereco.latitude is not None and rota.origem_endereco.longitude is not None:
        origin = {"lat": float(rota.origem_endereco.latitude), "lng": float(rota.origem_endereco.longitude)}

    if rota.destino_endereco_id is not None:
        destination_address = db.get(Endereco, rota.destino_endereco_id)
        destination = resolve_address_coordinates(db, destination_address, geocoder)
    elif rota.destino_endereco and rota.destino_endereco.latitude is not None and rota.destino_endereco.longitude is not None:
        destination = {"lat": float(rota.destino_endereco.latitude), "lng": float(rota.destino_endereco.longitude)}

    ordered_entries = sorted(rota.entregas, key=lambda item: item.ordem_visita or 0)
    for entry in ordered_entries:
        delivery = db.get(Entrega, entry.entrega_id)
        if delivery is None:
            raise HTTPException(422, f"Entrega {entry.entrega_id} não encontrada")
        if delivery.endereco_destino_id is not None:
            address = db.get(Endereco, delivery.endereco_destino_id)
            resolved = resolve_address_coordinates(db, address, geocoder)
            if resolved is not None:
                waypoints.append({
                    "lat": resolved["lat"],
                    "lng": resolved["lng"],
                    "label": f"Entrega {delivery.id}",
                })

    if not waypoints:
        raise HTTPException(422, "Nenhuma coordenada disponível para otimização")
    if origin is None and rota.origem_endereco_id is None and rota.entregas:
        origin = waypoints[0]
    if destination is None and rota.destino_endereco_id is None and rota.entregas:
        destination = waypoints[-1]

    optimization = GoogleMapsService().optimize_route(origin, destination, waypoints, objective=objective)
    optimized_order = optimization.get("optimized_order") or list(range(len(waypoints)))
    ordered_waypoints = optimization.get("ordered_waypoints") or [waypoints[index] for index in optimized_order]

    if persist_official and len(ordered_entries) == len(optimized_order):
        for position, entry in enumerate(ordered_entries):
            if position in optimized_order:
                entry.sequencia_otimizada = optimized_order.index(position) + 1
            else:
                entry.sequencia_otimizada = None

    if persist_official and optimization.get("distance_meters") is not None:
        rota.distancia_prevista = Decimal(str(optimization["distance_meters"] / 1000))
    if persist_official and optimization.get("duration_seconds") is not None:
        rota.duracao_prevista = Decimal(str(optimization["duration_seconds"] / 3600))
    if persist_official and optimization.get("google_route_id"):
        rota.google_route_id = optimization["google_route_id"]
    if persist_official and optimization.get("google_optimization_request_id"):
        rota.google_optimization_request_id = optimization["google_optimization_request_id"]
    if persist_official and optimization.get("encoded_polyline"):
        rota.route_geometry = optimization["encoded_polyline"]
    if requested_status not in {StatusRota.EM_EXECUCAO, StatusRota.PAUSADA}:
        rota.status = StatusRota.PRONTA

    return {
        "optimized_order": optimized_order,
        "ordered_waypoints": ordered_waypoints,
        "distance_meters": optimization.get("distance_meters"),
        "duration_seconds": optimization.get("duration_seconds"),
        "encoded_polyline": optimization.get("encoded_polyline"),
        "google_route_id": rota.google_route_id,
        "google_optimization_request_id": rota.google_optimization_request_id,
        "objective": objective,
        "provider": optimization.get("provider"),
        "optimized": optimization.get("optimized", False),
        "fallback_reason": optimization.get("fallback_reason"),
        "procedencia": optimization.get("procedencia"),
        "metricas_estimadas": optimization.get("metricas_estimadas"),
    }


def _alternative_payload(db: Session, rota: Rota, objective: CriterioAlternativaRota) -> dict[str, Any]:
    result = persist_route_optimization(db, rota, objective=objective.value, persist_official=False)
    ordered_entries = sorted(rota.entregas, key=lambda item: item.ordem_visita or 0)
    sequence = [ordered_entries[index].id for index in result["optimized_order"]]
    return {
        "criterio": objective,
        "distancia_prevista": Decimal(str((result.get("distance_meters") or 0) / 1000)),
        "duracao_prevista": Decimal(str((result.get("duration_seconds") or 0) / 3600)),
        "route_geometry": result.get("encoded_polyline"),
        "sequencia_json": json.dumps(sequence),
        "procedencia": result["procedencia"],
        "metricas_estimadas": result["metricas_estimadas"],
    }


def persist_route_alternatives(db: Session, rota: Rota) -> list[RotaAlternativa]:
    alternatives = []
    for objective in (CriterioAlternativaRota.MAIS_RAPIDA, CriterioAlternativaRota.MAIS_CURTA):
        data = _alternative_payload(db, rota, objective)
        alternative = RotaAlternativa(rota=rota, **data)
        db.add(alternative)
        alternatives.append(alternative)
    db.flush()
    return alternatives


def serialize_alternatives(rota: Rota) -> list[dict[str, Any]]:
    equivalent = alternatives_are_equivalent(rota.alternativas)
    return [
        {
            "id": alternative.id,
            "rota_id": alternative.rota_id,
            "criterio": alternative.criterio.value,
            "distancia_prevista": float(alternative.distancia_prevista or 0),
            "duracao_prevista": float(alternative.duracao_prevista or 0),
            "route_geometry": alternative.route_geometry,
            "sequencia": json.loads(alternative.sequencia_json),
            "procedencia": alternative.procedencia,
            "metricas_estimadas": alternative.metricas_estimadas,
            "recomendada": alternative.id == rota.alternativa_recomendada_id,
            "selecionada": alternative.id == rota.alternativa_escolhida_id,
            "equivalente": equivalent,
        }
        for alternative in rota.alternativas
    ]


def alternatives_are_equivalent(alternatives: list[RotaAlternativa]) -> bool:
    if len(alternatives) < 2:
        return False
    first, second = alternatives[:2]
    return (
        json.loads(first.sequencia_json) == json.loads(second.sequencia_json)
        and first.distancia_prevista == second.distancia_prevista
        and first.duracao_prevista == second.duracao_prevista
        and first.route_geometry == second.route_geometry
    )


def find_route_alternative(db: Session, rota: Rota, alternative_id: int | None, criterion: CriterioAlternativaRota | None) -> RotaAlternativa:
    alternative = db.get(RotaAlternativa, alternative_id) if alternative_id is not None else None
    if alternative is None and criterion is not None:
        alternative = next((item for item in rota.alternativas if item.criterio == criterion), None)
    if alternative is None or alternative.rota_id != rota.id:
        raise HTTPException(422, "Alternativa não pertence à rota")
    return alternative
