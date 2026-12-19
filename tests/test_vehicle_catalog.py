"""Notional vehicle catalog (docs/specs/unmanned-plan-model.md section 1, decision 0020)."""

import json

import pytest

from turnpoint.core import VehicleClass
from turnpoint.vehicles import load_catalog
from turnpoint.vehicles.catalog import parse_catalog


def _entry(**over):
    d = {
        "id": "NOTIONAL-TEST-A",
        "name": "Notional test vehicle",
        "cruise_speed_kt": 50,
        "max_range_nm": 100,
        "endurance_min": 120,
        "reserve_min": 10,
        "service_ceiling_ft": 5000,
        "max_payload_lb": 20,
        "launch_recovery_modes": ["runway"],
        "source": "notional (test)",
    }
    d.update(over)
    return d


def test_packaged_catalog_has_the_approved_cargo_uas():
    cat = load_catalog()
    assert cat.catalog_version == "1.0.0"
    assert cat.ids() == ["NOTIONAL-CARGO-UAS-A"]
    # Values approved by Kevin on 2026-12-13 (spec section 1, decision 0020).
    assert cat.get("NOTIONAL-CARGO-UAS-A") == VehicleClass(
        id="NOTIONAL-CARGO-UAS-A",
        name="Notional cargo UAS A",
        cruise_speed_kt=100.0,
        max_range_nm=300.0,
        endurance_min=240.0,
        reserve_min=30.0,
        service_ceiling_ft=10000.0,
        max_payload_lb=200.0,
        launch_recovery_modes=("vtol",),
    )


def test_every_packaged_class_is_notional():
    for vc in load_catalog().classes:
        assert vc.id.startswith("NOTIONAL-")


def test_unknown_class_names_the_catalog():
    with pytest.raises(KeyError, match="1.0.0"):
        load_catalog().get("NOTIONAL-NOPE")


def test_load_from_path(tmp_path):
    p = tmp_path / "cat.json"
    p.write_text(json.dumps({"catalog_version": "t1", "classes": [_entry()]}))
    assert load_catalog(p).ids() == ["NOTIONAL-TEST-A"]


@pytest.mark.parametrize(
    ("over", "match"),
    [
        ({"id": "CARGO-A"}, "NOTIONAL-"),
        ({"source": "vendor brochure"}, "notional source"),
        ({"colour": "grey"}, "unknown field"),
        ({"cruise_speed_kt": 0}, "cruise_speed_kt"),
        ({"reserve_min": 120}, "reserve_min"),
        ({"max_payload_lb": -1}, "max_payload_lb"),
        ({"launch_recovery_modes": []}, "at least one"),
        ({"launch_recovery_modes": ["catapult"]}, "unknown launch"),
    ],
)
def test_bad_entries_rejected(over, match):
    with pytest.raises(ValueError, match=match):
        parse_catalog({"catalog_version": "t1", "classes": [_entry(**over)]})


def test_missing_field_rejected():
    e = _entry()
    del e["endurance_min"]
    with pytest.raises(ValueError, match="endurance_min"):
        parse_catalog({"catalog_version": "t1", "classes": [e]})


def test_duplicate_ids_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        parse_catalog({"catalog_version": "t1", "classes": [_entry(), _entry()]})


def test_version_required():
    with pytest.raises(ValueError, match="catalog_version"):
        parse_catalog({"classes": []})
