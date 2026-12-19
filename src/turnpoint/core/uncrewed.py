"""Uncrewed plan elements: plan model v3 (docs/specs/unmanned-plan-model.md, decision 0020).

Launch and recovery sites, the autonomy envelope, contingency points,
lost-link behavior and the comms plan. Each type validates its own shape on
construction. Rules that relate one element to another or to the vehicle
class (payload against the class, site mode against the class, a lost-link
point that must exist, every point inside the geofence) are envelope checks
(spec section 4), reported by the scorer rather than raised here, so a plan
under construction can be inspected while it is still incomplete.

Every value is notional (AGENTS.md section 2). Turnpoint records these
elements and checks their geometry; it never commands a vehicle (decision
0018).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from turnpoint.core.vehicle import LAUNCH_RECOVERY_MODES, LaunchRecoveryMode
from turnpoint.geodesy.sphere import angle_deg, mean_direction, unit_vector

ContingencyKind = Literal["loiter", "divert", "emergency_landing"]
CONTINGENCY_KINDS: tuple[ContingencyKind, ...] = ("loiter", "divert", "emergency_landing")
LANDING_KINDS: tuple[ContingencyKind, ...] = ("divert", "emergency_landing")

LostLinkAction = Literal["continue", "loiter_then_return", "proceed_to_point"]
LOST_LINK_ACTIONS: tuple[LostLinkAction, ...] = (
    "continue",
    "loiter_then_return",
    "proceed_to_point",
)

# GMNS airborne link types (GMNS .kiro/specs/matlab-network-sim/requirements.md,
# glossary "Link_Type"; SOURCES.md S-022). GMNS's "Fiber" is ground-only and
# excluded (spec section 2.7).
LinkType = Literal["GEO_Satellite", "LEO_Satellite", "Line_Of_Sight"]
LINK_TYPES: tuple[LinkType, ...] = ("GEO_Satellite", "LEO_Satellite", "Line_Of_Sight")

TurnpointAction = Literal["deliver"]
TURNPOINT_ACTIONS: tuple[TurnpointAction, ...] = ("deliver",)

# Spec section 2.5: every geofence vertex must be less than 90 degrees from
# the geofence's center, where the gnomonic projection is defined.
HEMISPHERE_LIMIT_DEG = 90.0


def _check_lat_lon(what: str, lat: float, lon: float) -> None:
    if not -90.0 <= lat <= 90.0:
        raise ValueError(f"{what}: latitude {lat} out of range [-90, 90]")
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"{what}: longitude {lon} out of range [-180, 180]")


@dataclass(frozen=True)
class Site:
    """A launch or recovery site (spec section 2.2)."""

    name: str
    lat: float
    lon: float
    elevation_ft: float
    mode: LaunchRecoveryMode

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("site name is required")
        _check_lat_lon(f"site {self.name}", self.lat, self.lon)
        if self.mode not in LAUNCH_RECOVERY_MODES:
            raise ValueError(f"site {self.name}: unknown mode {self.mode!r}")


@dataclass(frozen=True)
class AutonomyEnvelope:
    """Where and when the vehicle may operate without further approval (spec 2.5).

    ``geofence`` is one closed ring of ``(lat, lon)`` pairs (first equals
    last, at least three distinct vertices, no holes). Edges are great-circle
    arcs. Altitudes are feet MSL; times are mission minutes after the
    scenario epoch T0 (spec 2.4).
    """

    geofence: tuple[tuple[float, float], ...]
    floor_ft: float
    ceiling_ft: float
    window_start_min: float
    window_end_min: float

    def __post_init__(self) -> None:
        ring = self.geofence
        if len(ring) < 4:
            raise ValueError("geofence needs at least 3 distinct vertices plus the closing vertex")
        if tuple(ring[0]) != tuple(ring[-1]):
            raise ValueError("geofence ring must be closed (first vertex equals last)")
        for i, (lat, lon) in enumerate(ring):
            _check_lat_lon(f"geofence vertex {i}", lat, lon)
        if len({unit_vector(lat, lon) for lat, lon in ring[:-1]}) < 3:
            raise ValueError("geofence needs at least 3 distinct vertices")
        center = mean_direction(ring[:-1])
        for i, (lat, lon) in enumerate(ring[:-1]):
            if angle_deg(center, unit_vector(lat, lon)) >= HEMISPHERE_LIMIT_DEG:
                raise ValueError(
                    f"geofence vertex {i} is {HEMISPHERE_LIMIT_DEG:.0f} degrees or more from the "
                    "geofence center; a geofence must fit within a hemisphere (spec section 2.5)"
                )
        if not self.floor_ft < self.ceiling_ft:
            raise ValueError("envelope floor_ft must be below ceiling_ft")
        if not self.window_start_min < self.window_end_min:
            raise ValueError("envelope window_start_min must be before window_end_min")


@dataclass(frozen=True)
class ContingencyPoint:
    """A loiter, divert or emergency-landing point (spec section 2.6)."""

    name: str
    lat: float
    lon: float
    altitude_ft: float
    kind: ContingencyKind

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("contingency point name is required")
        _check_lat_lon(f"contingency point {self.name}", self.lat, self.lon)
        if self.kind not in CONTINGENCY_KINDS:
            raise ValueError(f"contingency point {self.name}: unknown kind {self.kind!r}")

    @property
    def is_landing_site(self) -> bool:
        return self.kind in LANDING_KINDS


@dataclass(frozen=True)
class LostLinkBehavior:
    """What the vehicle does when the link is lost (spec section 2.6)."""

    timeout_s: float
    action: LostLinkAction
    point: str | None = None
    loiter_min: float | None = None

    def __post_init__(self) -> None:
        if not self.timeout_s > 0:
            raise ValueError("lost-link timeout_s must be > 0")
        if self.action not in LOST_LINK_ACTIONS:
            raise ValueError(f"unknown lost-link action {self.action!r}")
        if self.action in ("proceed_to_point", "loiter_then_return") and not self.point:
            raise ValueError(f"lost-link action {self.action!r} requires point")
        if self.action == "loiter_then_return" and (
            self.loiter_min is None or not self.loiter_min > 0
        ):
            raise ValueError("lost-link action 'loiter_then_return' requires loiter_min > 0")
        if self.action == "continue" and (self.point is not None or self.loiter_min is not None):
            raise ValueError("lost-link action 'continue' takes no point or loiter_min")
        if self.action == "proceed_to_point" and self.loiter_min is not None:
            raise ValueError("lost-link action 'proceed_to_point' takes no loiter_min")


@dataclass(frozen=True)
class GroundStation:
    name: str
    lat: float
    lon: float

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("ground station name is required")
        _check_lat_lon(f"ground station {self.name}", self.lat, self.lon)


@dataclass(frozen=True)
class CommsLink:
    """One entry in a plan's comms plan, naming a GMNS link type (spec 2.7)."""

    link_type: LinkType
    primary: bool
    ground_station: GroundStation | None = None
    coverage_radius_nm: float | None = None

    def __post_init__(self) -> None:
        if self.link_type not in LINK_TYPES:
            raise ValueError(f"unknown link type {self.link_type!r}; one of {LINK_TYPES}")
        if self.link_type == "Line_Of_Sight":
            if self.ground_station is None:
                raise ValueError("Line_Of_Sight link requires ground_station")
            if self.coverage_radius_nm is None or not self.coverage_radius_nm > 0:
                raise ValueError("Line_Of_Sight link requires coverage_radius_nm > 0")
        elif self.ground_station is not None or self.coverage_radius_nm is not None:
            raise ValueError(f"{self.link_type} link takes no ground_station or coverage_radius_nm")


def validate_comms_plan(links: Sequence[CommsLink]) -> None:
    """A non-empty comms plan has exactly one primary link (spec section 2.7)."""
    if links and sum(1 for link in links if link.primary) != 1:
        raise ValueError("comms plan must have exactly one primary link")


def validate_contingency_points(points: Sequence[ContingencyPoint]) -> None:
    names = [p.name for p in points]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ValueError(f"duplicate contingency point name(s) {dupes}")


# -- wire parsing (docs/specs/route-schema.md, "Uncrewed plan elements") --------
# Output uses dataclasses.asdict, like every other plan response.


def _strict(d: Any, what: str, required: set[str], optional: set[str] = frozenset()) -> dict:
    if not isinstance(d, dict):
        raise ValueError(f"{what} must be an object")
    missing = sorted(required - set(d))
    if missing:
        raise ValueError(f"{what} missing field(s) {missing}")
    extra = sorted(set(d) - required - optional)
    if extra:
        raise ValueError(f"{what} has unknown field(s) {extra}")
    return d


def _num(v: Any) -> float | None:
    return None if v is None else float(v)


def site_from_dict(d: Any) -> Site:
    d = _strict(d, "site", {"name", "lat", "lon", "elevation_ft", "mode"})
    return Site(d["name"], float(d["lat"]), float(d["lon"]), float(d["elevation_ft"]), d["mode"])


def envelope_from_dict(d: Any) -> AutonomyEnvelope:
    keys = {"geofence", "floor_ft", "ceiling_ft", "window_start_min", "window_end_min"}
    d = _strict(d, "envelope", keys)
    ring = tuple((float(lat), float(lon)) for lat, lon in d["geofence"])
    return AutonomyEnvelope(
        ring,
        float(d["floor_ft"]),
        float(d["ceiling_ft"]),
        float(d["window_start_min"]),
        float(d["window_end_min"]),
    )


def contingency_point_from_dict(d: Any) -> ContingencyPoint:
    d = _strict(d, "contingency point", {"name", "lat", "lon", "altitude_ft", "kind"})
    return ContingencyPoint(
        d["name"], float(d["lat"]), float(d["lon"]), float(d["altitude_ft"]), d["kind"]
    )


def lost_link_from_dict(d: Any) -> LostLinkBehavior:
    d = _strict(d, "lost_link", {"timeout_s", "action"}, {"point", "loiter_min"})
    return LostLinkBehavior(
        float(d["timeout_s"]), d["action"], d.get("point"), _num(d.get("loiter_min"))
    )


def comms_link_from_dict(d: Any) -> CommsLink:
    d = _strict(d, "comms link", {"link_type", "primary"}, {"ground_station", "coverage_radius_nm"})
    gs = d.get("ground_station")
    station = None
    if gs is not None:
        gs = _strict(gs, "ground_station", {"name", "lat", "lon"})
        station = GroundStation(gs["name"], float(gs["lat"]), float(gs["lon"]))
    if not isinstance(d["primary"], bool):
        raise ValueError("comms link primary must be true or false")
    return CommsLink(d["link_type"], d["primary"], station, _num(d.get("coverage_radius_nm")))


def comms_plan_from_list(items: Any) -> tuple[CommsLink, ...]:
    if not isinstance(items, list):
        raise ValueError("comms_plan must be a list")
    links = tuple(comms_link_from_dict(i) for i in items)
    validate_comms_plan(links)
    return links
