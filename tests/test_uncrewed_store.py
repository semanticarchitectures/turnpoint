"""Plan store persistence of plan model v3 (migration 4, decision 0020).

All values are notional (AGENTS.md section 2).
"""

import sqlite3
from datetime import UTC, datetime

import pytest

from turnpoint.core import (
    AutonomyEnvelope,
    CommsLink,
    ContingencyPoint,
    GroundStation,
    LostLinkBehavior,
    Site,
    Turnpoint,
)
from turnpoint.store import PlanStore
from turnpoint.store.db import MIGRATIONS, connect

VEH = "NOTIONAL-CARGO-UAS-A"
LZ = Site("LZ1", 0.0, 0.0, 100.0, "vtol")
ENV = AutonomyEnvelope(
    ((10.0, 170.0), (10.0, -170.0), (-10.0, -170.0), (-10.0, 170.0), (10.0, 170.0)),
    500.0,
    5000.0,
    0.0,
    240.0,
)
LOITER = ContingencyPoint("L1", 0.5, 0.5, 1500.0, "loiter")
DIVERT = ContingencyPoint("D1", 0.7, 0.2, 800.0, "divert")
COMMS = [
    CommsLink("Line_Of_Sight", True, GroundStation("GS1", 0.0, 0.0), 40.0),
    CommsLink("LEO_Satellite", False),
]


def _tps():
    return [
        Turnpoint("LZ1", 0.0, 0.0, 1000.0),
        Turnpoint("DZ1", 0.5, 0.5, 1500.0, "deliver"),
        Turnpoint("LZ1-R", 0.0, 0.01, 1000.0),
    ]


def _fixed_clock():
    t = datetime(2026, 12, 19, tzinfo=UTC)
    return lambda: t


@pytest.fixture
def store(tmp_path):
    with PlanStore(tmp_path / "s.sqlite3", clock=_fixed_clock()) as s:
        yield s


def _build(store):
    p = store.create_plan("resupply", _tps(), actor="agent-a", tool_call="create_plan")
    store.set_vehicle(p.id, VEH, 150.0, actor="agent-a", tool_call="set_plan_vehicle")
    store.set_launch_recovery(p.id, LZ, LZ, actor="agent-a", tool_call="set_plan_launch_recovery")
    store.set_departure(p.id, 15.0, actor="agent-a", tool_call="set_plan_departure")
    store.set_envelope(p.id, ENV, actor="agent-a", tool_call="set_plan_envelope")
    store.add_contingency_point(p.id, LOITER, actor="agent-a", tool_call="add_contingency_point")
    store.add_contingency_point(p.id, DIVERT, actor="agent-a", tool_call="add_contingency_point")
    store.set_lost_link(
        p.id,
        LostLinkBehavior(30.0, "loiter_then_return", "L1", 10.0),
        actor="agent-a",
        tool_call="set_lost_link_behavior",
    )
    return store.set_comms_plan(p.id, COMMS, actor="agent-a", tool_call="set_comms_plan")


def test_every_element_round_trips(store):
    plan = _build(store)
    assert plan.is_uncrewed
    assert plan.vehicle_class_id == VEH
    assert plan.payload_lb == 150.0
    assert plan.launch == LZ and plan.recovery == LZ
    assert plan.departure_min == 15.0
    assert plan.envelope == ENV
    assert plan.contingency_points == (LOITER, DIVERT)
    assert plan.lost_link == LostLinkBehavior(30.0, "loiter_then_return", "L1", 10.0)
    assert plan.comms_plan == tuple(COMMS)
    assert [tp.action for tp in plan.turnpoints] == [None, "deliver", None]


def test_persists_across_reopen(tmp_path):
    path = tmp_path / "s.sqlite3"
    with PlanStore(path) as s:
        built = _build(s)
    with PlanStore(path) as s:
        assert s.get_plan(built.id) == built


def test_each_setter_records_one_provenance_event(store):
    plan = _build(store)
    events = store.events(plan.id)
    assert [e.tool_call for e in events] == [
        "create_plan",
        "set_plan_vehicle",
        "set_plan_launch_recovery",
        "set_plan_departure",
        "set_plan_envelope",
        "add_contingency_point",
        "add_contingency_point",
        "set_lost_link_behavior",
        "set_comms_plan",
    ]
    assert all(e.actor == "agent-a" for e in events)
    # The chain links each event to the one before it.
    assert [e.parent_event_id for e in events[1:]] == [e.id for e in events[:-1]]
    assert events[1].tool_call_args == {"vehicle_class_id": VEH, "payload_lb": 150.0}
    assert events[5].tool_call_args["point"]["name"] == "L1"


def test_clearing_returns_to_defaults(store):
    plan = _build(store)
    store.set_vehicle(plan.id, None, None, actor="u", tool_call="set_plan_vehicle")
    store.set_envelope(plan.id, None, actor="u", tool_call="set_plan_envelope")
    store.set_lost_link(plan.id, None, actor="u", tool_call="set_lost_link_behavior")
    cleared = store.set_comms_plan(plan.id, [], actor="u", tool_call="set_comms_plan")
    assert not cleared.is_uncrewed
    assert cleared.envelope is None and cleared.lost_link is None and cleared.comms_plan == ()
    # Untouched elements stay.
    assert cleared.launch == LZ


def test_remove_contingency_point(store):
    plan = _build(store)
    out = store.remove_contingency_point(
        plan.id, "L1", actor="u", tool_call="remove_contingency_point"
    )
    assert [p.name for p in out.contingency_points] == ["D1"]
    with pytest.raises(KeyError, match="L1"):
        store.remove_contingency_point(
            plan.id, "L1", actor="u", tool_call="remove_contingency_point"
        )


def test_refused_writes_leave_no_trace(store):
    plan = _build(store)
    before = (store.get_plan(plan.id), len(store.events(plan.id)))
    with pytest.raises(KeyError, match="unknown vehicle class"):
        store.set_vehicle(plan.id, "NOTIONAL-NOPE", None, actor="u", tool_call="set_plan_vehicle")
    with pytest.raises(ValueError, match="payload_lb"):
        store.set_vehicle(plan.id, VEH, -1.0, actor="u", tool_call="set_plan_vehicle")
    with pytest.raises(ValueError, match="duplicate"):
        store.add_contingency_point(plan.id, LOITER, actor="u", tool_call="add_contingency_point")
    with pytest.raises(ValueError, match="exactly one primary"):
        store.set_comms_plan(
            plan.id, [CommsLink("GEO_Satellite", False)], actor="u", tool_call="set_comms_plan"
        )
    with pytest.raises(ValueError, match="actor"):
        store.set_departure(plan.id, 0.0, actor="", tool_call="set_plan_departure")
    assert (store.get_plan(plan.id), len(store.events(plan.id))) == before


def test_unknown_plan(store):
    with pytest.raises(KeyError, match="no such plan"):
        store.set_departure("nope", 0.0, actor="u", tool_call="set_plan_departure")


def test_action_persists_through_add_and_update(store):
    p = store.create_plan(
        "p", [Turnpoint("A", 0, 0), Turnpoint("B", 0, 1)], actor="u", tool_call="create_plan"
    )
    store.add_turnpoint(p.id, Turnpoint("C", 0, 2, 1000.0, "deliver"), actor="u", tool_call="t")
    out = store.update_turnpoint(
        p.id, 0, Turnpoint("A", 0, 0, 900.0, "deliver"), actor="u", tool_call="t"
    )
    assert [tp.action for tp in out.turnpoints] == ["deliver", None, "deliver"]


def test_migration_4_upgrades_an_existing_store(tmp_path):
    """A store created before migration 4 keeps its plans, which read as crewed."""
    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    for script in MIGRATIONS[:3]:
        conn.executescript(script)
    conn.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
    conn.execute("INSERT INTO schema_version (version) VALUES (3)")
    conn.execute("INSERT INTO plans VALUES ('p1', 'old', 't0', 't0')")
    conn.execute(
        "INSERT INTO turnpoints (plan_id, seq, name, lat, lon, altitude_ft) "
        "VALUES ('p1', 0, 'A', 0, 0, 1000), ('p1', 1, 'B', 0, 1, NULL)"
    )
    conn.commit()
    conn.close()

    assert connect(path).execute("SELECT version FROM schema_version").fetchone()[0] == len(
        MIGRATIONS
    )
    with PlanStore(path) as s:
        plan = s.get_plan("p1")
    assert not plan.is_uncrewed
    assert [tp.action for tp in plan.turnpoints] == [None, None]
    assert plan.turnpoints[0].altitude_ft == 1000.0


def test_deleting_a_plan_row_cascades(store):
    plan = _build(store)
    with store._conn:  # direct delete; there is no delete_plan operation yet
        store._conn.execute("DELETE FROM plans WHERE id = ?", (plan.id,))
    assert store._conn.execute("SELECT COUNT(*) FROM plan_uncrewed").fetchone()[0] == 0
