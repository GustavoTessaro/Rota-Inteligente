import httpx

from app.services.google_route_optimization_service import GoogleRouteOptimizationService


def test_google_route_service_returns_provider_route_metadata(monkeypatch):
    service = GoogleRouteOptimizationService()
    service.endpoint = None
    service.project_id = "test-project"
    service.api_key = "fake"
    monkeypatch.setattr(service, "_get_access_token", lambda: "test-token")
    origin = {"lat": -23.55052, "lng": -46.633308}
    destination = {"lat": -23.5615, "lng": -46.6602}
    waypoints = [
        {"lat": -23.5510, "lng": -46.6400, "label": "A"},
        {"lat": -23.5580, "lng": -46.6500, "label": "B"},
        {"lat": -23.5650, "lng": -46.6450, "label": "C"},
    ]

    order = [2, 0, 1]
    called = []

    def fake_post(url, *, json, headers, timeout, params=None):
        called.append(url)
        if url.endswith(":optimizeTours"):
            assert headers["Authorization"] == "Bearer test-token"
            assert [item["label"] for item in json["model"]["shipments"]] == ["A", "B", "C"]
            body = {"routes": [{"visits": [{"shipmentIndex": i} for i in order]}]}
        else:
            assert url == service.OFFICIAL_ROUTES_URL
            assert [item["location"]["latLng"]["latitude"] for item in json["intermediates"]] == [
                waypoints[index]["lat"] for index in order
            ]
            body = {"routes": [{
                "distanceMeters": 8123,
                "duration": "720.5s",
                "polyline": {"encodedPolyline": "test-polyline"},
            }]}
        return httpx.Response(200, request=httpx.Request("POST", url), json=body)

    monkeypatch.setattr("app.services.google_route_optimization_service.httpx.post", fake_post)
    result = service.optimize_route(origin, destination, waypoints)

    assert called == [service.OPTIMIZE_TOURS_URL.format(project_id=service.project_id), service.OFFICIAL_ROUTES_URL]
    assert result["optimized_order"] == order
    assert result["ordered_waypoints"] == [waypoints[index] for index in order]
    assert result["distance_meters"] == 8123
    assert result["duration_seconds"] == 720
    assert result["encoded_polyline"] == "test-polyline"
    assert result["optimized"] is True
    assert result["procedencia"] == "GOOGLE"
    assert result["metricas_estimadas"] is False


def test_routes_api_failure_discards_partial_google_result(monkeypatch):
    from app.services import google_maps_service as maps

    service = GoogleRouteOptimizationService()
    service.endpoint = None
    monkeypatch.setattr(maps.settings, "use_google_route_optimization", True)
    monkeypatch.setattr(maps, "GoogleRouteOptimizationService", lambda: service)
    monkeypatch.setattr(service, "_optimize_tours_order", lambda *_: [1, 0])

    def fail_routes(*_):
        raise httpx.ConnectError("fixture")

    monkeypatch.setattr(service, "_compute_routes_response", fail_routes)
    point = {"lat": -23.55, "lng": -46.63}
    stops = [{"lat": -23.56, "lng": -46.64}, {"lat": -23.57, "lng": -46.65}]
    result = maps.GoogleMapsService().optimize_route(point, point, stops)
    assert result["optimized_order"] == [0, 1]
    assert result["procedencia"] == "FALLBACK"
    assert result["metricas_estimadas"] is True


def test_custom_endpoint_does_not_establish_google_provenance(monkeypatch):
    service = GoogleRouteOptimizationService(endpoint="https://example.invalid/route")
    monkeypatch.setattr(service, "_get_access_token", lambda: None)
    monkeypatch.setattr(httpx, "post", lambda url, **_: httpx.Response(
        200, request=httpx.Request("POST", url),
        json={"optimized_order": [0], "procedencia": "GOOGLE", "metricas_estimadas": False},
    ))

    result = service.optimize_route(None, None, [{"lat": 0, "lng": 0}])
    assert result["optimized_order"] == [0]
    assert "procedencia" not in result
    assert "metricas_estimadas" not in result
