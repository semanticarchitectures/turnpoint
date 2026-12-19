"""MCP tools for plan model v3 (docs/specs/unmanned-plan-model.md section 3).

All values are notional (AGENTS.md section 2).
"""

import asyncio

import pytest

from turnpoint.mcp_server import server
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


@pytest.fixture(autouse=True)
def isolated_store(monkeypatch):
    monkeypatch.setattr(server, "_store", PlanStore())


def _plan_id():
    out = server.create_plan(
        "resupply",
        [
            {"name": "LZ1", "lat": 0.0, "lon": 0.0, "altitude_ft": 1000.0},
            {"name": "DZ1", "lat": 0.5, "lon": 0.5, "altitude_ft": 1500.0, "action": "deliver"},
            {"name": "LZ1-R", "lat": 0.0, "lon": 0.01, "altitude_ft": 1000.0},
        ],
        actor="agent-a",
    )
    assert out["plan"]["turnpoints"][1]["action"] == "deliver"
    return out["plan"]["id"]


def test_uncrewed_tools_registered():
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert {
        "list_vehicle_classes",
        "get_vehicle_class",
        "set_plan_vehicle",
        "set_plan_launch_recovery",
        "set_plan_envelope",
        "set_plan_departure",
        "add_contingency_point",
        "remove_contingency_point",
        "set_lost_link_behavior",
        "set_comms_plan",
    } <= names


def test_catalog_tools_name_the_catalog_version():
    out = server.list_vehicle_classes()
    assert [vc["id"] for vc in out["vehicle_classes"]] == [VEH]
    assert out["meta"]["vehicle_catalog_version"] == "1.0.0"
    one = server.get_vehicle_class(VEH)
    assert one["vehicle_class"]["cruise_speed_kt"] == 100.0
    assert one["meta"]["vehicle_catalog_version"] == "1.0.0"


def test_agent_builds_an_uncrewed_plan():
    pid = _plan_id()
    out = server.set_plan_vehicle(pid, VEH, 150.0, actor="agent-a")
    assert out["plan"]["vehicle_class_id"] == VEH
    assert out["meta"]["vehicle_catalog_version"] == "1.0.0"
    server.set_plan_launch_recovery(pid, SITE, SITE, actor="agent-a")
    server.set_plan_departure(pid, 15.0, actor="agent-a")
    server.set_plan_envelope(pid, ENVELOPE, actor="agent-a")
    server.add_contingency_point(
        pid,
        {"name": "L1", "lat": 0.5, "lon": 0.5, "altitude_ft": 1500.0, "kind": "loiter"},
        actor="agent-a",
    )
    server.set_lost_link_behavior(
        pid,
        {"timeout_s": 30.0, "action": "loiter_then_return", "point": "L1", "loiter_min": 10.0},
        actor="agent-a",
    )
    out = server.set_comms_plan(
        pid,
        [
            {
                "link_type": "Line_Of_Sight",
                "primary": True,
                "ground_station": {"name": "GS1", "lat": 0.0, "lon": 0.0},
                "coverage_radius_nm": 40.0,
            },
            {"link_type": "LEO_Satellite", "primary": False},
        ],
        actor="agent-a",
    )
    plan = server.get_plan(pid)["plan"]
    assert plan == out["plan"]
    assert plan["envelope"]["ceiling_ft"] == 5000.0
    assert [list(v) for v in plan["envelope"]["geofence"]] == ENVELOPE["geofence"]
    assert plan["lost_link"]["point"] == "L1"
    assert len(plan["comms_plan"]) == 2
    out = server.remove_contingency_point(pid, "L1", actor="agent-a")
    assert list(out["plan"]["contingency_points"]) == []


def test_crewed_plan_meta_has_no_catalog_version():
    assert "vehicle_catalog_version" not in server.get_plan(_plan_id())["meta"]


@pytest.mark.parametrize(
    ("call", "exc"),
    [
        (lambda pid: server.set_plan_vehicle(pid, "CARGO-A", None, actor="a"), KeyError),
        (lambda pid: server.set_plan_envelope(pid, {"geofence": []}, actor="a"), ValueError),
        (
            lambda pid: server.set_plan_launch_recovery(
                pid, {**SITE, "mode": "catapult"}, None, actor="a"
            ),
            ValueError,
        ),
        (
            lambda pid: server.set_comms_plan(
                pid, [{"link_type": "Fiber", "primary": True}], actor="a"
            ),
            ValueError,
        ),
        (
            lambda pid: server.set_lost_link_behavior(
                pid, {"timeout_s": 30.0, "action": "proceed_to_point"}, actor="a"
            ),
            ValueError,
        ),
    ],
)
def test_bad_input_rejected(call, exc):
    pid = _plan_id()
    with pytest.raises(exc):
        call(pid)
