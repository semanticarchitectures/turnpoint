"""REST routes for plan model v3, mirroring the MCP tools (spec section 3).

All values are notional (AGENTS.md section 2).
"""

import pytest
from fastapi.testclient import TestClient

from turnpoint.api import routes
from turnpoint.api.app import app
from turnpoint.store import PlanStore

VEH = "NOTIONAL-CARGO-UAS-A"
SITE = {"name": "LZ1", "lat": 0.0, "lon": 0.0, "elevation_ft": 100.0, "mode": "vtol"}
ENVELOPE = {
    "geofence": [[1.0, -1.0], [1.0, 1.0], [-1.0, 1.0], [-1.0, -1.0], [1.0, -1.0]],
    "floor_ft": 500.0,
    "ceiling_ft": 5000.0,
    "window_start_min": 0.0,
    "window_end_min": 240.0,
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(routes, "_store", PlanStore())
    return TestClient(app)


def _plan(client):
    resp = client.post(
        "/plans",
        json={
            "name": "resupply",
            "actor": "u",
            "turnpoints": [
                {"name": "LZ1", "lat": 0.0, "lon": 0.0, "altitude_ft": 1000.0},
                {"name": "DZ1", "lat": 0.5, "lon": 0.5, "altitude_ft": 1500.0, "action": "deliver"},
            ],
        },
    )
    assert resp.status_code == 201
    assert resp.json()["plan"]["turnpoints"][1]["action"] == "deliver"
    return resp.json()["plan"]["id"]


def test_vehicle_catalog_routes(client):
    out = client.get("/vehicles").json()
    assert [vc["id"] for vc in out["vehicle_classes"]] == [VEH]
    assert out["meta"]["vehicle_catalog_version"] == "1.0.0"
    assert client.get(f"/vehicles/{VEH}").json()["vehicle_class"]["max_range_nm"] == 300.0
    assert client.get("/vehicles/NOTIONAL-NOPE").status_code == 404


def test_build_uncrewed_plan_over_rest(client):
    pid = _plan(client)
    steps = [
        ("put", "vehicle", {"vehicle_class_id": VEH, "payload_lb": 150.0}),
        ("put", "launch-recovery", {"launch": SITE, "recovery": SITE}),
        ("put", "departure", {"departure_min": 15.0}),
        ("put", "envelope", {"envelope": ENVELOPE}),
        (
            "post",
            "contingency-points",
            {
                "point": {
                    "name": "D1",
                    "lat": 0.7,
                    "lon": 0.2,
                    "altitude_ft": 800.0,
                    "kind": "divert",
                }
            },
        ),
        (
            "put",
            "lost-link",
            {"lost_link": {"timeout_s": 30, "action": "proceed_to_point", "point": "D1"}},
        ),
        ("put", "comms-plan", {"comms_plan": [{"link_type": "GEO_Satellite", "primary": True}]}),
    ]
    for method, path, body in steps:
        resp = getattr(client, method)(f"/plans/{pid}/{path}", json={**body, "actor": "u"})
        assert resp.status_code == 200, (path, resp.text)
    plan = client.get(f"/plans/{pid}").json()
    assert plan["meta"]["vehicle_catalog_version"] == "1.0.0"
    p = plan["plan"]
    assert p["vehicle_class_id"] == VEH and p["departure_min"] == 15.0
    assert p["contingency_points"][0]["name"] == "D1"
    assert p["lost_link"]["action"] == "proceed_to_point"
    resp = client.delete(f"/plans/{pid}/contingency-points/D1", params={"actor": "u"})
    assert resp.status_code == 200 and resp.json()["plan"]["contingency_points"] == []


def test_errors_map_to_400_and_404(client):
    pid = _plan(client)
    bad = client.put(
        f"/plans/{pid}/envelope", json={"envelope": {**ENVELOPE, "floor_ft": 9000.0}, "actor": "u"}
    )
    assert bad.status_code == 400 and "floor_ft" in bad.json()["detail"]
    assert (
        client.put(
            f"/plans/{pid}/envelope", json={"envelope": {"geofence": 5}, "actor": "u"}
        ).status_code
        == 400
    )
    assert (
        client.put(
            f"/plans/{pid}/vehicle", json={"vehicle_class_id": "NOTIONAL-NOPE", "actor": "u"}
        ).status_code
        == 404
    )
    assert (
        client.put("/plans/nope/departure", json={"departure_min": 0, "actor": "u"}).status_code
        == 404
    )
    assert (
        client.delete(f"/plans/{pid}/contingency-points/none", params={"actor": "u"}).status_code
        == 404
    )


def test_unknown_turnpoint_action_rejected(client):
    resp = client.post(
        "/plans",
        json={
            "name": "x",
            "actor": "u",
            "turnpoints": [
                {"name": "A", "lat": 0, "lon": 0, "action": "strike"},
                {"name": "B", "lat": 0, "lon": 1},
            ],
        },
    )
    assert resp.status_code == 422
