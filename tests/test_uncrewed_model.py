"""Plan model v3 elements (docs/specs/unmanned-plan-model.md section 2, decision 0020).

All values are notional (AGENTS.md section 2).
"""

from dataclasses import asdict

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
from turnpoint.core.uncrewed import (
    comms_link_from_dict,
    comms_plan_from_list,
    contingency_point_from_dict,
    envelope_from_dict,
    lost_link_from_dict,
    site_from_dict,
    validate_comms_plan,
    validate_contingency_points,
)
from turnpoint.store.plan_store import Plan, PlanStore

SQUARE = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0))


def _env(ring=SQUARE, **over):
    kw = {
        "floor_ft": 500.0,
        "ceiling_ft": 5000.0,
        "window_start_min": 0.0,
        "window_end_min": 240.0,
    }
    kw.update(over)
    return AutonomyEnvelope(ring, **kw)


# -- Turnpoint.action ------------------------------------------------------


def test_turnpoint_action_defaults_to_none():
    assert Turnpoint("A", 0, 0).action is None


def test_deliver_action_accepted():
    assert Turnpoint("DZ", 0, 0, 1500.0, "deliver").action == "deliver"


def test_unknown_action_rejected():
    with pytest.raises(ValueError, match="unknown action"):
        Turnpoint("A", 0, 0, action="strike")


# -- envelope geometry and limits ------------------------------------------


def test_envelope_accepted():
    assert _env().ceiling_ft == 5000.0


@pytest.mark.parametrize(
    "ring",
    [
        # Across the antimeridian.
        ((10.0, 170.0), (10.0, -170.0), (-10.0, -170.0), (-10.0, 170.0), (10.0, 170.0)),
        # Containing the North Pole.
        ((80.0, 0.0), (80.0, 90.0), (80.0, 180.0), (80.0, -90.0), (80.0, 0.0)),
        # Containing the South Pole.
        ((-80.0, 0.0), (-80.0, 90.0), (-80.0, 180.0), (-80.0, -90.0), (-80.0, 0.0)),
    ],
)
def test_geofence_valid_at_any_latitude_and_longitude(ring):
    assert _env(ring).geofence == ring


def test_geofence_must_be_closed():
    with pytest.raises(ValueError, match="closed"):
        _env(SQUARE[:-1] + ((0.5, 0.5),))


def test_geofence_needs_three_distinct_vertices():
    with pytest.raises(ValueError, match="at least 3"):
        _env(((0.0, 0.0), (0.0, 1.0), (0.0, 0.0)))
    with pytest.raises(ValueError, match="3 distinct"):
        _env(((0.0, 0.0), (0.0, 1.0), (0.0, 1.0), (0.0, 0.0)))


def test_geofence_out_of_range_coordinate_rejected():
    with pytest.raises(ValueError, match="latitude"):
        _env(((0.0, 0.0), (0.0, 1.0), (91.0, 1.0), (0.0, 0.0)))


def test_geofence_larger_than_a_hemisphere_rejected():
    # Center works out to (0, 180); vertex (0, 0) is 180 degrees from it.
    with pytest.raises(ValueError, match="hemisphere"):
        _env(((0.0, 0.0), (0.0, 170.0), (0.0, -170.0), (0.0, 0.0)))


def test_geofence_with_no_center_rejected():
    with pytest.raises(ValueError, match="center"):
        _env(((0.0, 0.0), (0.0, 90.0), (0.0, 180.0), (0.0, -90.0), (0.0, 0.0)))


def test_altitude_block_and_window_ordered():
    with pytest.raises(ValueError, match="floor_ft"):
        _env(floor_ft=5000.0, ceiling_ft=5000.0)
    with pytest.raises(ValueError, match="window_start_min"):
        _env(window_start_min=10.0, window_end_min=10.0)


# -- sites, contingency points, lost link ----------------------------------


def test_site_mode_checked():
    assert Site("LZ1", 0, 0, 100.0, "vtol").mode == "vtol"
    with pytest.raises(ValueError, match="unknown mode"):
        Site("LZ1", 0, 0, 100.0, "catapult")


def test_contingency_kinds():
    assert ContingencyPoint("D1", 0, 0, 1000.0, "divert").is_landing_site
    assert ContingencyPoint("E1", 0, 0, 0.0, "emergency_landing").is_landing_site
    assert not ContingencyPoint("L1", 0, 0, 1500.0, "loiter").is_landing_site
    with pytest.raises(ValueError, match="unknown kind"):
        ContingencyPoint("X", 0, 0, 0.0, "ditch")


def test_contingency_names_unique():
    p = ContingencyPoint("L1", 0, 0, 1500.0, "loiter")
    with pytest.raises(ValueError, match="duplicate"):
        validate_contingency_points([p, p])


def test_lost_link_rules():
    assert LostLinkBehavior(30.0, "continue").point is None
    assert LostLinkBehavior(30.0, "proceed_to_point", "D1").point == "D1"
    assert LostLinkBehavior(30.0, "loiter_then_return", "L1", 10.0).loiter_min == 10.0
    with pytest.raises(ValueError, match="timeout_s"):
        LostLinkBehavior(0.0, "continue")
    with pytest.raises(ValueError, match="requires point"):
        LostLinkBehavior(30.0, "proceed_to_point")
    with pytest.raises(ValueError, match="loiter_min"):
        LostLinkBehavior(30.0, "loiter_then_return", "L1")
    with pytest.raises(ValueError, match="takes no"):
        LostLinkBehavior(30.0, "continue", "L1")
    with pytest.raises(ValueError, match="unknown lost-link"):
        LostLinkBehavior(30.0, "self_destruct")


# -- comms plan --------------------------------------------------------------


def test_los_link_needs_station_and_radius():
    gs = GroundStation("GS1", 0, 0)
    assert CommsLink("Line_Of_Sight", True, gs, 40.0).coverage_radius_nm == 40.0
    with pytest.raises(ValueError, match="ground_station"):
        CommsLink("Line_Of_Sight", True)
    with pytest.raises(ValueError, match="coverage_radius_nm"):
        CommsLink("Line_Of_Sight", True, gs)
    with pytest.raises(ValueError, match="takes no"):
        CommsLink("LEO_Satellite", True, gs, 40.0)


def test_fiber_is_not_an_airborne_link_type():
    with pytest.raises(ValueError, match="unknown link type"):
        CommsLink("Fiber", True)


def test_exactly_one_primary():
    leo = CommsLink("LEO_Satellite", True)
    geo = CommsLink("GEO_Satellite", False)
    validate_comms_plan([])
    validate_comms_plan([leo, geo])
    with pytest.raises(ValueError, match="exactly one primary"):
        validate_comms_plan([geo])
    with pytest.raises(ValueError, match="exactly one primary"):
        validate_comms_plan([leo, CommsLink("GEO_Satellite", True)])


# -- wire round trip -----------------------------------------------------------


def test_wire_round_trip():
    site = Site("LZ1", 0.1, 0.1, 100.0, "vtol")
    env = _env()
    cp = ContingencyPoint("L1", 0.5, 0.5, 1500.0, "loiter")
    ll = LostLinkBehavior(30.0, "loiter_then_return", "L1", 10.0)
    links = (
        CommsLink("Line_Of_Sight", True, GroundStation("GS1", 0.1, 0.1), 40.0),
        CommsLink("LEO_Satellite", False),
    )
    assert site_from_dict(asdict(site)) == site
    assert envelope_from_dict(asdict(env)) == env
    assert contingency_point_from_dict(asdict(cp)) == cp
    assert lost_link_from_dict(asdict(ll)) == ll
    assert comms_plan_from_list([asdict(link) for link in links]) == links


def test_wire_rejects_unknown_and_missing_fields():
    with pytest.raises(ValueError, match="unknown field"):
        site_from_dict({**asdict(Site("LZ1", 0, 0, 0.0, "vtol")), "fuel": 1})
    with pytest.raises(ValueError, match="missing"):
        envelope_from_dict({"geofence": [list(v) for v in SQUARE]})
    with pytest.raises(ValueError, match="true or false"):
        comms_link_from_dict({"link_type": "LEO_Satellite", "primary": "yes"})


def test_geofence_accepts_json_lists():
    d = asdict(_env())
    d["geofence"] = [list(v) for v in SQUARE]
    assert envelope_from_dict(d) == _env()


# -- Plan ------------------------------------------------------------------------


def test_plan_v3_fields_default_to_crewed():
    with PlanStore() as store:
        plan = store.create_plan(
            "P", [Turnpoint("A", 0, 0), Turnpoint("B", 0, 1)], actor="test", tool_call="test"
        )
        assert isinstance(plan, Plan)
        assert not plan.is_uncrewed
        assert plan.vehicle_class_id is None
        assert plan.envelope is None
        assert plan.contingency_points == ()
        assert plan.comms_plan == ()
        assert asdict(plan)["turnpoints"][0]["action"] is None
