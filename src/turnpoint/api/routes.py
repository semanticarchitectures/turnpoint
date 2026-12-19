"""REST API routes (docs/specs/route-schema.md).

The viewer talks only to this API, never directly to the store, terrain
or tiles modules (decision 0003).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

import shapefile
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from turnpoint.aero import get_airport as _get_airport
from turnpoint.aero import get_navaid as _get_navaid
from turnpoint.aero import list_airports_near as _list_airports_near
from turnpoint.aero import list_class_airspace_near as _list_class_airspace_near
from turnpoint.core import fidelity_report_dict, meta
from turnpoint.core.route import Turnpoint
from turnpoint.core.uncrewed import (
    comms_plan_from_list,
    contingency_point_from_dict,
    envelope_from_dict,
    lost_link_from_dict,
    site_from_dict,
)
from turnpoint.formats import get_importer as _get_importer
from turnpoint.formats import list_importers as _list_importers
from turnpoint.products import build_route_card as _build_route_card
from turnpoint.scenario import load_scenario as _load_scenario
from turnpoint.scenario import score_route as _score_route
from turnpoint.store import (
    open_default_overlay_store,
    open_default_store,
    open_default_threat_store,
)
from turnpoint.terrain import DEFAULT_SAMPLE_INTERVAL_NM, elevation_m, terrain_clear
from turnpoint.terrain import line_of_sight as _line_of_sight
from turnpoint.terrain import route_exposure as _route_exposure
from turnpoint.terrain import terrain_profile as _terrain_profile
from turnpoint.tiles import open_source

router = APIRouter()
_store = open_default_store()
_overlay_store = open_default_overlay_store()
_threat_store = open_default_threat_store()

# Tile sources are resolved under this directory only (data/README.md:
# public, local data). TURNPOINT_DATA_DIR overrides it, mainly for tests.
DATA_DIR = Path(os.environ.get("TURNPOINT_DATA_DIR", "data")).resolve()


class TurnpointIn(BaseModel):
    name: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    altitude_ft: float | None = None
    action: Literal["deliver"] | None = None


class PlanCreate(BaseModel):
    name: str
    turnpoints: list[TurnpointIn] = Field(min_length=2)
    actor: str


class OverlayImport(BaseModel):
    format: str
    path: str
    name: str
    actor: str


class ThreatCreate(BaseModel):
    name: str
    threat_type: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    engagement_radius_nm: float = Field(gt=0)
    sensor_height_ft: float = 0.0
    sidc: str | None = None
    actor: str


def _plan_response(plan_id: str) -> dict[str, Any]:
    try:
        plan = _store.get_plan(plan_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    legs = _store.to_route(plan_id).legs()
    return {"plan": asdict(plan), "legs": [leg.__dict__ for leg in legs], "meta": _plan_meta(plan)}


def _plan_meta(plan: Any) -> dict[str, Any]:
    """meta(), naming the vehicle catalog version when the plan uses one."""
    if plan.vehicle_class_id is None:
        return meta()
    return meta(vehicle_catalog_version=_store.catalog.catalog_version)


def _resolve_data_path(name: str) -> Path:
    """Resolve a filename under DATA_DIR only -- used by both tile sources
    and overlay imports, since both accept a filename from a client."""
    candidate = (DATA_DIR / name).resolve()
    if not candidate.is_relative_to(DATA_DIR):
        raise HTTPException(status_code=400, detail="invalid path")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail=f"no such file: {name}")
    return candidate


@router.post("/plans", status_code=201)
def create_plan(body: PlanCreate) -> dict[str, Any]:
    turnpoints = [
        Turnpoint(tp.name, tp.lat, tp.lon, tp.altitude_ft, tp.action) for tp in body.turnpoints
    ]
    try:
        plan = _store.create_plan(body.name, turnpoints, actor=body.actor, tool_call="create_plan")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _plan_response(plan.id)


@router.get("/plans")
def list_plans() -> dict[str, Any]:
    return {"plans": [asdict(p) for p in _store.list_plans()], "meta": meta()}


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str) -> dict[str, Any]:
    return _plan_response(plan_id)


# -- uncrewed plan elements (plan model v3; docs/specs/unmanned-plan-model.md
# section 3, decision 0020). Mirrors the MCP tools of the same names; bodies
# use the wire shapes in docs/specs/route-schema.md, parsed strictly.


class VehicleSet(BaseModel):
    vehicle_class_id: str | None
    payload_lb: float | None = None
    actor: str


class LaunchRecoverySet(BaseModel):
    launch: dict[str, Any] | None
    recovery: dict[str, Any] | None
    actor: str


class EnvelopeSet(BaseModel):
    envelope: dict[str, Any] | None
    actor: str


class DepartureSet(BaseModel):
    departure_min: float | None
    actor: str


class ContingencyAdd(BaseModel):
    point: dict[str, Any]
    actor: str


class LostLinkSet(BaseModel):
    lost_link: dict[str, Any] | None
    actor: str


class CommsPlanSet(BaseModel):
    comms_plan: list[dict[str, Any]]
    actor: str


def _uncrewed(plan_id: str, mutate: Callable[[], Any]) -> dict[str, Any]:
    """Run one store mutation, mapping bad input to 400 and unknown ids to 404."""
    try:
        mutate()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _plan_response(plan_id)


def _opt(parse: Callable[[Any], Any], d: Any) -> Any:
    return None if d is None else parse(d)


@router.get("/vehicles")
def list_vehicle_classes() -> dict[str, Any]:
    cat = _store.catalog
    return {
        "vehicle_classes": [asdict(vc) for vc in cat.classes],
        "meta": meta(vehicle_catalog_version=cat.catalog_version),
    }


@router.get("/vehicles/{vehicle_class_id}")
def get_vehicle_class(vehicle_class_id: str) -> dict[str, Any]:
    cat = _store.catalog
    try:
        vc = cat.get(vehicle_class_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"vehicle_class": asdict(vc), "meta": meta(vehicle_catalog_version=cat.catalog_version)}


@router.put("/plans/{plan_id}/vehicle")
def set_plan_vehicle(plan_id: str, body: VehicleSet) -> dict[str, Any]:
    return _uncrewed(
        plan_id,
        lambda: _store.set_vehicle(
            plan_id,
            body.vehicle_class_id,
            body.payload_lb,
            actor=body.actor,
            tool_call="set_plan_vehicle",
        ),
    )


@router.put("/plans/{plan_id}/launch-recovery")
def set_plan_launch_recovery(plan_id: str, body: LaunchRecoverySet) -> dict[str, Any]:
    return _uncrewed(
        plan_id,
        lambda: _store.set_launch_recovery(
            plan_id,
            _opt(site_from_dict, body.launch),
            _opt(site_from_dict, body.recovery),
            actor=body.actor,
            tool_call="set_plan_launch_recovery",
        ),
    )


@router.put("/plans/{plan_id}/envelope")
def set_plan_envelope(plan_id: str, body: EnvelopeSet) -> dict[str, Any]:
    return _uncrewed(
        plan_id,
        lambda: _store.set_envelope(
            plan_id,
            _opt(envelope_from_dict, body.envelope),
            actor=body.actor,
            tool_call="set_plan_envelope",
        ),
    )


@router.put("/plans/{plan_id}/departure")
def set_plan_departure(plan_id: str, body: DepartureSet) -> dict[str, Any]:
    return _uncrewed(
        plan_id,
        lambda: _store.set_departure(
            plan_id, body.departure_min, actor=body.actor, tool_call="set_plan_departure"
        ),
    )


@router.post("/plans/{plan_id}/contingency-points")
def add_contingency_point(plan_id: str, body: ContingencyAdd) -> dict[str, Any]:
    return _uncrewed(
        plan_id,
        lambda: _store.add_contingency_point(
            plan_id,
            contingency_point_from_dict(body.point),
            actor=body.actor,
            tool_call="add_contingency_point",
        ),
    )


@router.delete("/plans/{plan_id}/contingency-points/{name}")
def remove_contingency_point(plan_id: str, name: str, actor: str) -> dict[str, Any]:
    return _uncrewed(
        plan_id,
        lambda: _store.remove_contingency_point(
            plan_id, name, actor=actor, tool_call="remove_contingency_point"
        ),
    )


@router.put("/plans/{plan_id}/lost-link")
def set_lost_link_behavior(plan_id: str, body: LostLinkSet) -> dict[str, Any]:
    return _uncrewed(
        plan_id,
        lambda: _store.set_lost_link(
            plan_id,
            _opt(lost_link_from_dict, body.lost_link),
            actor=body.actor,
            tool_call="set_lost_link_behavior",
        ),
    )


@router.put("/plans/{plan_id}/comms-plan")
def set_comms_plan(plan_id: str, body: CommsPlanSet) -> dict[str, Any]:
    return _uncrewed(
        plan_id,
        lambda: _store.set_comms_plan(
            plan_id,
            list(comms_plan_from_list(body.comms_plan)),
            actor=body.actor,
            tool_call="set_comms_plan",
        ),
    )


@router.get("/plans/{plan_id}/route-card.pdf")
def get_route_card(plan_id: str, groundspeed_kt: float | None = None) -> Response:
    """A one-page printable PDF summarizing the plan's turnpoints and legs
    (docs/PLAN.md Phase 4, "print products") -- a table, not a plotted
    chart image."""
    try:
        plan = _store.get_plan(plan_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        legs = _store.to_route(plan_id).legs(groundspeed_kt)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    pdf_bytes = _build_route_card(plan, legs)
    return Response(content=pdf_bytes, media_type="application/pdf")


@router.get("/plans/{plan_id}/clearance")
def get_clearance(
    plan_id: str,
    clearance_margin_ft: float,
    dted_source: str,
    sample_interval_nm: float = DEFAULT_SAMPLE_INTERVAL_NM,
) -> dict[str, Any]:
    try:
        route = _store.to_route(plan_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        report = terrain_clear(
            route,
            clearance_margin_ft=clearance_margin_ft,
            dted_source=dted_source,
            sample_interval_nm=sample_interval_nm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "clear": report.clear,
        "clearance_margin_ft": report.clearance_margin_ft,
        "legs": [
            {
                "from_name": leg.from_name,
                "to_name": leg.to_name,
                "min_clearance_ft": leg.min_clearance_ft,
                "clear": leg.clear,
            }
            for leg in report.legs
        ],
        "violations": [asdict(v) for v in report.violations],
        "meta": meta(dted_source=report.dted_source),
    }


@router.get("/terrain/elevation")
def get_elevation(lat: float, lon: float, dted_source: str) -> dict[str, Any]:
    try:
        value_m = elevation_m(lat, lon, dted_source)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "elevation_m": value_m,
        "elevation_ft": value_m / 0.3048,
        "meta": meta(dted_source=dted_source),
    }


@router.get("/terrain/line-of-sight")
def line_of_sight(
    lat1: float,
    lon1: float,
    height1_ft: float,
    lat2: float,
    lon2: float,
    height2_ft: float,
    dted_source: str,
    sample_interval_nm: float = DEFAULT_SAMPLE_INTERVAL_NM,
) -> dict[str, Any]:
    """Whether a straight line between two MSL-height points clears terrain
    ("masking", docs/PLAN.md Phase 3)."""
    try:
        result = _line_of_sight(
            lat1, lon1, height1_ft, lat2, lon2, height2_ft, dted_source, sample_interval_nm
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "visible": result.visible,
        "first_obstruction": (
            asdict(result.first_obstruction) if result.first_obstruction else None
        ),
        "samples": [asdict(s) for s in result.samples],
        "meta": meta(dted_source=result.dted_source),
    }


@router.get("/plans/{plan_id}/profile")
def get_terrain_profile(
    plan_id: str, dted_source: str, sample_interval_nm: float = DEFAULT_SAMPLE_INTERVAL_NM
) -> dict[str, Any]:
    """Raw elevation samples along a persisted plan's route."""
    try:
        route = _store.to_route(plan_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        report = _terrain_profile(route, dted_source, sample_interval_nm)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "legs": [
            {
                "from_name": leg.from_name,
                "to_name": leg.to_name,
                "samples": [asdict(s) for s in leg.samples],
            }
            for leg in report.legs
        ],
        "meta": meta(dted_source=report.dted_source),
    }


@router.get("/plans/{plan_id}/exposure")
def get_exposure(
    plan_id: str,
    threat_id: str,
    dted_source: str,
    sample_interval_nm: float = DEFAULT_SAMPLE_INTERVAL_NM,
) -> dict[str, Any]:
    """Where along a persisted plan a persisted threat's sensor can see the
    aircraft -- in engagement range and not masked by terrain."""
    try:
        route = _store.to_route(plan_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        threat = _threat_store.get_threat(threat_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        report = _route_exposure(route, threat, dted_source, sample_interval_nm)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "exposed": report.exposed,
        "threat_id": report.threat_id,
        "legs": [
            {"from_name": leg.from_name, "to_name": leg.to_name, "exposed": leg.exposed}
            for leg in report.legs
        ],
        "exposed_samples": [asdict(s) for s in report.exposed_samples],
        "meta": meta(dted_source=report.dted_source),
    }


@router.get("/plans/{plan_id}/score")
def get_score(plan_id: str, scenario: str) -> dict[str, Any]:
    """Score a persisted plan against a scenario file (docs/specs/scenario-format.md).

    ``scenario`` is a filename resolved under DATA_DIR, same as
    ``nasr_source`` -- unlike ``dted_source`` elsewhere, this is new
    API-facing input this route adds, so it's sandboxed (decision 0013).
    Checks terrain clearance, timing and threat exposure; never airspace
    (``airspace_checked`` is always false -- no data source yet).
    """
    scenario_path = _resolve_data_path(scenario)
    try:
        route = _store.to_route(plan_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        loaded = _load_scenario(scenario_path)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        report = _score_route(route, loaded)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "scenario_name": report.scenario_name,
        "score": report.score,
        "max_score": report.max_score,
        "reached_objective": report.reached_objective,
        "clear": report.clear,
        "clearance_violation_legs": report.clearance_violation_legs,
        "exposure": [asdict(e) for e in report.exposure],
        "ete_min": report.ete_min,
        "within_target_time": report.within_target_time,
        "within_max_time": report.within_max_time,
        "airspace_checked": report.airspace_checked,
        "meta": meta(dted_source=loaded.dted_source, scenario_path=scenario),
    }


@router.get("/tiles/{source}/{z}/{x}/{y}.png")
def get_tile(source: str, z: int, x: int, y: int) -> Response:
    path = _resolve_data_path(source)
    try:
        png = open_source(path).tile(z, x, y)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png")


def _overlay_response(overlay_id: str) -> dict[str, Any]:
    try:
        overlay = _overlay_store.get_overlay(overlay_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"overlay": asdict(overlay), "meta": meta()}


@router.post("/overlays/import", status_code=201)
def import_overlay(body: OverlayImport) -> dict[str, Any]:
    try:
        importer = _get_importer(body.format)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    path = _resolve_data_path(body.path)
    try:
        features, fidelity_report = importer(path)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    overlay = _overlay_store.create_overlay(
        body.name, features, source_format=body.format, source_path=str(path), actor=body.actor
    )
    return {
        "overlay": asdict(overlay),
        "fidelity_report": fidelity_report_dict(fidelity_report),
        "meta": meta(),
    }


@router.get("/overlays")
def list_overlays() -> dict[str, Any]:
    return {"overlays": [asdict(o) for o in _overlay_store.list_overlays()], "meta": meta()}


@router.get("/overlays/formats")
def list_import_formats() -> dict[str, Any]:
    """Every format name import_overlay accepts -- built-in and any
    installed plug-in alike, indistinguishable in this list by design
    (docs/specs/plugin-api.md, decision 0014). Registered before
    /overlays/{overlay_id} so "formats" is never matched as an id."""
    return {"formats": _list_importers(), "meta": meta()}


@router.get("/overlays/{overlay_id}")
def get_overlay(overlay_id: str) -> dict[str, Any]:
    return _overlay_response(overlay_id)


@router.post("/threats", status_code=201)
def create_threat(body: ThreatCreate) -> dict[str, Any]:
    threat = _threat_store.create_threat(
        body.name,
        body.threat_type,
        body.lat,
        body.lon,
        body.engagement_radius_nm,
        sensor_height_ft=body.sensor_height_ft,
        sidc=body.sidc,
        actor=body.actor,
    )
    return {"threat": asdict(threat), "meta": meta()}


@router.get("/threats")
def list_threats() -> dict[str, Any]:
    return {"threats": [asdict(t) for t in _threat_store.list_threats()], "meta": meta()}


@router.get("/threats/{threat_id}")
def get_threat(threat_id: str) -> dict[str, Any]:
    try:
        threat = _threat_store.get_threat(threat_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"threat": asdict(threat), "meta": meta()}


@router.get("/aero/airports")
def list_airports_near(
    lat: float, lon: float, radius_nm: float, nasr_source: str, nasr_cycle: str
) -> dict[str, Any]:
    """Airports within radius_nm of (lat, lon). nasr_source is a filename
    under DATA_DIR (data/README.md); nasr_cycle is required (decision 0011)."""
    path = _resolve_data_path(nasr_source)
    airports, fidelity_report = _list_airports_near(lat, lon, radius_nm, path, nasr_cycle)
    return {
        "airports": [asdict(a) for a in airports],
        "fidelity_report": fidelity_report_dict(fidelity_report),
        "meta": meta(nasr_source=nasr_source, nasr_cycle=nasr_cycle),
    }


@router.get("/aero/airspace")
def list_class_airspace_near(
    lat: float, lon: float, radius_nm: float, shapefile_source: str, nasr_cycle: str
) -> dict[str, Any]:
    """Class B/C/D/E airspace within radius_nm of (lat, lon), from a named
    FAA Class Airspace shapefile (decision 0017). shapefile_source is a
    filename (the .shp) under DATA_DIR; nasr_cycle is required (decision
    0011). Floor/ceiling fields are the FAA's raw values, not resolved to
    absolute MSL -- see docs/specs/aero-data.md "Open gaps."
    """
    path = _resolve_data_path(shapefile_source)
    try:
        airspaces, fidelity_report = _list_class_airspace_near(
            lat, lon, radius_nm, path, nasr_cycle
        )
    except shapefile.ShapefileException as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "airspace": [asdict(a) for a in airspaces],
        "fidelity_report": fidelity_report_dict(fidelity_report),
        "meta": meta(shapefile_source=shapefile_source, nasr_cycle=nasr_cycle),
    }


@router.get("/aero/airports/{ident}")
def get_airport(ident: str, nasr_source: str, nasr_cycle: str) -> dict[str, Any]:
    path = _resolve_data_path(nasr_source)
    try:
        airport = _get_airport(ident, path, nasr_cycle)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "airport": asdict(airport),
        "meta": meta(nasr_source=nasr_source, nasr_cycle=nasr_cycle),
    }


@router.get("/aero/navaids/{ident}")
def get_navaid(ident: str, nasr_source: str, nasr_cycle: str) -> dict[str, Any]:
    path = _resolve_data_path(nasr_source)
    try:
        navaid = _get_navaid(ident, path, nasr_cycle)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"navaid": asdict(navaid), "meta": meta(nasr_source=nasr_source, nasr_cycle=nasr_cycle)}
