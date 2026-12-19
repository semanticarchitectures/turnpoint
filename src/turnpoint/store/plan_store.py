"""SQLite-backed plan store with per-mutation provenance.

See docs/specs/plan-model.md for the model and docs/decisions/0007 for why
altitude and provenance events exist. Every mutating method requires an
explicit ``actor`` and ``tool_call`` — there is no default "system" actor —
because a plan change with no recorded author is exactly the silent
provenance loss this store exists to prevent (the "Provenance" agent
interface property in docs/PLAN.md).
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from turnpoint.core.route import Route, Turnpoint
from turnpoint.core.uncrewed import (
    AutonomyEnvelope,
    CommsLink,
    ContingencyPoint,
    LostLinkBehavior,
    Site,
    comms_plan_from_list,
    contingency_point_from_dict,
    envelope_from_dict,
    lost_link_from_dict,
    site_from_dict,
    validate_comms_plan,
    validate_contingency_points,
)
from turnpoint.store.db import connect
from turnpoint.vehicles import VehicleCatalog, load_catalog

Clock = Callable[[], datetime]

# The store the MCP server and API share, so a plan created via one is
# visible via the other (docs/PLAN.md Phase 1 exit criterion). Configurable
# via TURNPOINT_STORE_PATH; defaults to a local sqlite file, gitignored.
DEFAULT_STORE_PATH = Path(os.environ.get("TURNPOINT_STORE_PATH", ".turnpoint/store.sqlite3"))


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


@dataclass(frozen=True)
class Plan:
    id: str
    name: str
    turnpoints: list[Turnpoint]
    created_at: str
    updated_at: str
    # Plan model v3, uncrewed elements (docs/specs/unmanned-plan-model.md
    # section 2, decision 0020). All optional: a plan with no
    # vehicle_class_id is a crewed or legacy plan. Persisted in the
    # plan_uncrewed table (store migration 4).
    vehicle_class_id: str | None = None
    payload_lb: float | None = None
    launch: Site | None = None
    recovery: Site | None = None
    departure_min: float | None = None
    envelope: AutonomyEnvelope | None = None
    contingency_points: tuple[ContingencyPoint, ...] = ()
    lost_link: LostLinkBehavior | None = None
    comms_plan: tuple[CommsLink, ...] = ()

    @property
    def is_uncrewed(self) -> bool:
        return self.vehicle_class_id is not None


@dataclass(frozen=True)
class ProvenanceEvent:
    id: str
    plan_id: str
    actor: str
    tool_call: str
    tool_call_args: dict[str, Any]
    created_at: str
    parent_event_id: str | None


class PlanStore:
    """SQLite-backed store for Plans (docs/specs/plan-model.md)."""

    def __init__(
        self,
        path: str | Path = ":memory:",
        *,
        clock: Clock = _utcnow,
        catalog: VehicleCatalog | None = None,
    ) -> None:
        self._conn: sqlite3.Connection = connect(path)
        self._clock = clock
        self._catalog = catalog if catalog is not None else load_catalog()

    @property
    def catalog(self) -> VehicleCatalog:
        return self._catalog

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> PlanStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- reads ------------------------------------------------------

    def get_plan(self, plan_id: str) -> Plan:
        row = self._conn.execute(
            "SELECT id, name, created_at, updated_at FROM plans WHERE id = ?", (plan_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"no such plan: {plan_id}")
        tps = self._conn.execute(
            "SELECT name, lat, lon, altitude_ft, action FROM turnpoints "
            "WHERE plan_id = ? ORDER BY seq",
            (plan_id,),
        ).fetchall()
        turnpoints = [
            Turnpoint(t["name"], t["lat"], t["lon"], t["altitude_ft"], t["action"]) for t in tps
        ]
        u = self._conn.execute(
            "SELECT * FROM plan_uncrewed WHERE plan_id = ?", (plan_id,)
        ).fetchone()
        if u is None:
            return Plan(row["id"], row["name"], turnpoints, row["created_at"], row["updated_at"])
        return Plan(
            row["id"],
            row["name"],
            turnpoints,
            row["created_at"],
            row["updated_at"],
            vehicle_class_id=u["vehicle_class_id"],
            payload_lb=u["payload_lb"],
            launch=_load(u["launch_json"], site_from_dict),
            recovery=_load(u["recovery_json"], site_from_dict),
            departure_min=u["departure_min"],
            envelope=_load(u["envelope_json"], envelope_from_dict),
            contingency_points=tuple(
                contingency_point_from_dict(d) for d in json.loads(u["contingency_points_json"])
            ),
            lost_link=_load(u["lost_link_json"], lost_link_from_dict),
            comms_plan=comms_plan_from_list(json.loads(u["comms_plan_json"])),
        )

    def list_plans(self) -> list[Plan]:
        rows = self._conn.execute("SELECT id FROM plans ORDER BY created_at").fetchall()
        return [self.get_plan(row["id"]) for row in rows]

    def events(self, plan_id: str) -> list[ProvenanceEvent]:
        rows = self._conn.execute(
            "SELECT id, plan_id, actor, tool_call, tool_call_args_json, created_at, "
            "parent_event_id FROM events WHERE plan_id = ? ORDER BY seq",
            (plan_id,),
        ).fetchall()
        return [
            ProvenanceEvent(
                r["id"],
                r["plan_id"],
                r["actor"],
                r["tool_call"],
                json.loads(r["tool_call_args_json"]),
                r["created_at"],
                r["parent_event_id"],
            )
            for r in rows
        ]

    def to_route(self, plan_id: str) -> Route:
        """Bridge to the pure leg-math value object (never duplicate leg math)."""
        plan = self.get_plan(plan_id)
        return Route(plan.name, plan.turnpoints)

    # -- mutations ----------------------------------------------------
    # Each wraps its writes and provenance event in one transaction: a
    # refused mutation (e.g. too few turnpoints) leaves no partial trace.

    def create_plan(
        self,
        name: str,
        turnpoints: list[Turnpoint],
        *,
        actor: str,
        tool_call: str,
        tool_call_args: dict[str, Any] | None = None,
    ) -> Plan:
        if len(turnpoints) < 2:
            raise ValueError("a plan needs at least two turnpoints")
        plan_id = str(uuid.uuid4())
        now = _iso(self._clock())
        with self._conn:
            self._conn.execute(
                "INSERT INTO plans (id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (plan_id, name, now, now),
            )
            for seq, tp in enumerate(turnpoints):
                self._conn.execute(
                    "INSERT INTO turnpoints (plan_id, seq, name, lat, lon, altitude_ft, action) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (plan_id, seq, tp.name, tp.lat, tp.lon, tp.altitude_ft, tp.action),
                )
            self._record_event(
                plan_id,
                actor=actor,
                tool_call=tool_call,
                tool_call_args=tool_call_args or {"name": name, "turnpoints": len(turnpoints)},
                now=now,
            )
        return self.get_plan(plan_id)

    def add_turnpoint(
        self,
        plan_id: str,
        turnpoint: Turnpoint,
        *,
        actor: str,
        tool_call: str,
        tool_call_args: dict[str, Any] | None = None,
    ) -> Plan:
        now = _iso(self._clock())
        with self._conn:
            next_seq = self._conn.execute(
                "SELECT COALESCE(MAX(seq), -1) + 1 AS next_seq FROM turnpoints WHERE plan_id = ?",
                (plan_id,),
            ).fetchone()["next_seq"]
            self._conn.execute(
                "INSERT INTO turnpoints (plan_id, seq, name, lat, lon, altitude_ft, action) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    plan_id,
                    next_seq,
                    turnpoint.name,
                    turnpoint.lat,
                    turnpoint.lon,
                    turnpoint.altitude_ft,
                    turnpoint.action,
                ),
            )
            self._record_event(
                plan_id,
                actor=actor,
                tool_call=tool_call,
                tool_call_args=tool_call_args or {"turnpoint": turnpoint.name},
                now=now,
            )
        return self.get_plan(plan_id)

    def update_turnpoint(
        self,
        plan_id: str,
        seq: int,
        turnpoint: Turnpoint,
        *,
        actor: str,
        tool_call: str,
        tool_call_args: dict[str, Any] | None = None,
    ) -> Plan:
        now = _iso(self._clock())
        with self._conn:
            cur = self._conn.execute(
                "UPDATE turnpoints SET name = ?, lat = ?, lon = ?, altitude_ft = ?, action = ? "
                "WHERE plan_id = ? AND seq = ?",
                (
                    turnpoint.name,
                    turnpoint.lat,
                    turnpoint.lon,
                    turnpoint.altitude_ft,
                    turnpoint.action,
                    plan_id,
                    seq,
                ),
            )
            if cur.rowcount == 0:
                raise KeyError(f"no turnpoint at seq {seq} in plan {plan_id}")
            self._record_event(
                plan_id,
                actor=actor,
                tool_call=tool_call,
                tool_call_args=tool_call_args or {"seq": seq, "turnpoint": turnpoint.name},
                now=now,
            )
        return self.get_plan(plan_id)

    def delete_turnpoint(
        self,
        plan_id: str,
        seq: int,
        *,
        actor: str,
        tool_call: str,
        tool_call_args: dict[str, Any] | None = None,
    ) -> Plan:
        now = _iso(self._clock())
        with self._conn:
            cur = self._conn.execute(
                "DELETE FROM turnpoints WHERE plan_id = ? AND seq = ?", (plan_id, seq)
            )
            if cur.rowcount == 0:
                raise KeyError(f"no turnpoint at seq {seq} in plan {plan_id}")
            remaining = self._conn.execute(
                "SELECT id, seq FROM turnpoints WHERE plan_id = ? AND seq > ? ORDER BY seq",
                (plan_id, seq),
            ).fetchall()
            for row in remaining:
                self._conn.execute(
                    "UPDATE turnpoints SET seq = ? WHERE id = ?", (row["seq"] - 1, row["id"])
                )
            remaining_count = self._conn.execute(
                "SELECT COUNT(*) AS n FROM turnpoints WHERE plan_id = ?", (plan_id,)
            ).fetchone()["n"]
            if remaining_count < 2:
                raise ValueError("a plan needs at least two turnpoints; refusing to delete")
            self._record_event(
                plan_id,
                actor=actor,
                tool_call=tool_call,
                tool_call_args=tool_call_args or {"seq": seq},
                now=now,
            )
        return self.get_plan(plan_id)

    # -- uncrewed elements (plan model v3, decision 0020) ----------------
    # Each replaces one element whole (None clears it) and records one
    # provenance event whose tool_call_args are the values set. Rules that
    # relate elements to each other are envelope checks (spec section 4),
    # not raised here; only the vehicle class reference and the shape rules
    # of each element are enforced at write time.

    def set_vehicle(
        self,
        plan_id: str,
        vehicle_class_id: str | None,
        payload_lb: float | None,
        *,
        actor: str,
        tool_call: str,
    ) -> Plan:
        if vehicle_class_id is not None:
            self._catalog.get(vehicle_class_id)  # KeyError names the catalog
        if payload_lb is not None and payload_lb < 0:
            raise ValueError("payload_lb must be >= 0")
        return self._set_uncrewed(
            plan_id,
            {"vehicle_class_id": vehicle_class_id, "payload_lb": payload_lb},
            args={"vehicle_class_id": vehicle_class_id, "payload_lb": payload_lb},
            actor=actor,
            tool_call=tool_call,
        )

    def set_launch_recovery(
        self,
        plan_id: str,
        launch: Site | None,
        recovery: Site | None,
        *,
        actor: str,
        tool_call: str,
    ) -> Plan:
        args = {"launch": _dump(launch), "recovery": _dump(recovery)}
        return self._set_uncrewed(
            plan_id,
            {"launch_json": args["launch"], "recovery_json": args["recovery"]},
            args=args,
            actor=actor,
            tool_call=tool_call,
        )

    def set_departure(
        self, plan_id: str, departure_min: float | None, *, actor: str, tool_call: str
    ) -> Plan:
        return self._set_uncrewed(
            plan_id,
            {"departure_min": departure_min},
            args={"departure_min": departure_min},
            actor=actor,
            tool_call=tool_call,
        )

    def set_envelope(
        self, plan_id: str, envelope: AutonomyEnvelope | None, *, actor: str, tool_call: str
    ) -> Plan:
        dumped = _dump(envelope)
        return self._set_uncrewed(
            plan_id,
            {"envelope_json": dumped},
            args={"envelope": dumped},
            actor=actor,
            tool_call=tool_call,
        )

    def add_contingency_point(
        self, plan_id: str, point: ContingencyPoint, *, actor: str, tool_call: str
    ) -> Plan:
        points = (*self.get_plan(plan_id).contingency_points, point)
        validate_contingency_points(points)
        return self._set_uncrewed(
            plan_id,
            {"contingency_points_json": [asdict(p) for p in points]},
            args={"point": asdict(point)},
            actor=actor,
            tool_call=tool_call,
        )

    def remove_contingency_point(
        self, plan_id: str, name: str, *, actor: str, tool_call: str
    ) -> Plan:
        current = self.get_plan(plan_id).contingency_points
        points = tuple(p for p in current if p.name != name)
        if len(points) == len(current):
            raise KeyError(f"no contingency point {name!r} in plan {plan_id}")
        return self._set_uncrewed(
            plan_id,
            {"contingency_points_json": [asdict(p) for p in points]},
            args={"name": name},
            actor=actor,
            tool_call=tool_call,
        )

    def set_lost_link(
        self, plan_id: str, lost_link: LostLinkBehavior | None, *, actor: str, tool_call: str
    ) -> Plan:
        dumped = _dump(lost_link)
        return self._set_uncrewed(
            plan_id,
            {"lost_link_json": dumped},
            args={"lost_link": dumped},
            actor=actor,
            tool_call=tool_call,
        )

    def set_comms_plan(
        self, plan_id: str, comms_plan: list[CommsLink], *, actor: str, tool_call: str
    ) -> Plan:
        validate_comms_plan(comms_plan)
        dumped = [asdict(link) for link in comms_plan]
        return self._set_uncrewed(
            plan_id,
            {"comms_plan_json": dumped},
            args={"comms_plan": dumped},
            actor=actor,
            tool_call=tool_call,
        )

    def _set_uncrewed(
        self,
        plan_id: str,
        columns: dict[str, Any],
        *,
        args: dict[str, Any],
        actor: str,
        tool_call: str,
    ) -> Plan:
        if self._conn.execute("SELECT 1 FROM plans WHERE id = ?", (plan_id,)).fetchone() is None:
            raise KeyError(f"no such plan: {plan_id}")
        values = {
            k: (json.dumps(v) if k.endswith("_json") and v is not None else v)
            for k, v in columns.items()
        }
        now = _iso(self._clock())
        with self._conn:
            self._conn.execute(
                "INSERT INTO plan_uncrewed (plan_id) VALUES (?) ON CONFLICT (plan_id) DO NOTHING",
                (plan_id,),
            )
            assignments = ", ".join(f"{k} = ?" for k in values)  # keys are ours, never input
            self._conn.execute(
                f"UPDATE plan_uncrewed SET {assignments} WHERE plan_id = ?",
                (*values.values(), plan_id),
            )
            self._record_event(
                plan_id, actor=actor, tool_call=tool_call, tool_call_args=args, now=now
            )
        return self.get_plan(plan_id)

    def _record_event(
        self,
        plan_id: str,
        *,
        actor: str,
        tool_call: str,
        tool_call_args: dict[str, Any],
        now: str,
    ) -> None:
        if not actor:
            raise ValueError("actor is required")
        if not tool_call:
            raise ValueError("tool_call is required")
        last = self._conn.execute(
            "SELECT id, seq FROM events WHERE plan_id = ? ORDER BY seq DESC LIMIT 1",
            (plan_id,),
        ).fetchone()
        parent_id = last["id"] if last else None
        seq = (last["seq"] + 1) if last else 0
        self._conn.execute(
            "INSERT INTO events (id, plan_id, seq, actor, tool_call, tool_call_args_json, "
            "created_at, parent_event_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()),
                plan_id,
                seq,
                actor,
                tool_call,
                json.dumps(tool_call_args),
                now,
                parent_id,
            ),
        )
        self._conn.execute("UPDATE plans SET updated_at = ? WHERE id = ?", (now, plan_id))


def _dump(element: Any) -> dict[str, Any] | None:
    return None if element is None else asdict(element)


def _load(text: str | None, parse: Callable[[Any], Any]) -> Any:
    return None if text is None else parse(json.loads(text))


def open_default_store() -> PlanStore:
    """The store the MCP server and API both open, at DEFAULT_STORE_PATH."""
    DEFAULT_STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    return PlanStore(DEFAULT_STORE_PATH)
