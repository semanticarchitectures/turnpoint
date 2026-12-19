"""Load the versioned notional vehicle catalog shipped with the package.

The catalog lives in ``catalog.json`` beside this module, not under
``data/`` (git-ignored, AGENTS.md section 2): it is notional, public and
part of Turnpoint itself. Every response that uses a vehicle class names
``catalog_version`` (AGENTS.md section 6).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

from turnpoint.core.vehicle import VehicleClass

_FIELDS = (
    "id",
    "name",
    "cruise_speed_kt",
    "max_range_nm",
    "endurance_min",
    "reserve_min",
    "service_ceiling_ft",
    "max_payload_lb",
    "launch_recovery_modes",
)
_ALLOWED = {*_FIELDS, "source"}


@dataclass(frozen=True)
class VehicleCatalog:
    catalog_version: str
    classes: tuple[VehicleClass, ...]

    def get(self, vehicle_class_id: str) -> VehicleClass:
        for vc in self.classes:
            if vc.id == vehicle_class_id:
                return vc
        raise KeyError(
            f"unknown vehicle class {vehicle_class_id!r} "
            f"(catalog {self.catalog_version}: {[vc.id for vc in self.classes]})"
        )

    def ids(self) -> list[str]:
        return [vc.id for vc in self.classes]


def _vehicle_from_dict(d: dict[str, Any]) -> VehicleClass:
    missing = [f for f in _FIELDS if f not in d]
    if missing:
        raise ValueError(f"catalog entry {d.get('id', '?')!r} missing {missing}")
    extra = sorted(set(d) - _ALLOWED)
    if extra:
        raise ValueError(f"catalog entry {d['id']!r} has unknown field(s) {extra}")
    if not str(d.get("source", "")).startswith("notional"):
        raise ValueError(f"catalog entry {d['id']!r} must cite a notional source")
    return VehicleClass(
        id=str(d["id"]),
        name=str(d["name"]),
        cruise_speed_kt=float(d["cruise_speed_kt"]),
        max_range_nm=float(d["max_range_nm"]),
        endurance_min=float(d["endurance_min"]),
        reserve_min=float(d["reserve_min"]),
        service_ceiling_ft=float(d["service_ceiling_ft"]),
        max_payload_lb=float(d["max_payload_lb"]),
        launch_recovery_modes=tuple(d["launch_recovery_modes"]),
    )


def parse_catalog(data: dict[str, Any]) -> VehicleCatalog:
    version = data.get("catalog_version")
    if not isinstance(version, str) or not version:
        raise ValueError("catalog_version is required")
    classes = tuple(_vehicle_from_dict(d) for d in data.get("classes", []))
    ids = [vc.id for vc in classes]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate vehicle class ids in catalog {version}: {ids}")
    return VehicleCatalog(catalog_version=version, classes=classes)


def load_catalog(path: str | Path | None = None) -> VehicleCatalog:
    """The packaged catalog, or one at ``path`` (tests)."""
    if path is not None:
        return parse_catalog(json.loads(Path(path).read_text(encoding="utf-8")))
    return _packaged()


@cache
def _packaged() -> VehicleCatalog:
    text = resources.files("turnpoint.vehicles").joinpath("catalog.json").read_text("utf-8")
    return parse_catalog(json.loads(text))
