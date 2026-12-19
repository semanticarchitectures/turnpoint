"""Notional uncrewed vehicle classes (docs/specs/unmanned-plan-model.md section 1).

No real aircraft performance data, ever (AGENTS.md section 2). Every class id
must start with ``NOTIONAL-`` and every value is a round, notional number
approved for planning tests (decisions 0019 and 0020), not a description of
any real vehicle.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

LaunchRecoveryMode = Literal["vtol", "runway"]
LAUNCH_RECOVERY_MODES: tuple[LaunchRecoveryMode, ...] = ("vtol", "runway")
NOTIONAL_PREFIX = "NOTIONAL-"


@dataclass(frozen=True)
class VehicleClass:
    id: str
    name: str
    cruise_speed_kt: float  # true airspeed; also planning groundspeed (no wind model)
    max_range_nm: float  # still air, at cruise, with max_payload_lb
    endurance_min: float  # still air, at cruise
    reserve_min: float  # must remain at recovery
    service_ceiling_ft: float  # feet MSL, same unit as Turnpoint.altitude_ft
    max_payload_lb: float
    launch_recovery_modes: tuple[LaunchRecoveryMode, ...]

    def __post_init__(self) -> None:
        if not self.id.startswith(NOTIONAL_PREFIX):
            raise ValueError(
                f"vehicle class id {self.id!r} must start with {NOTIONAL_PREFIX!r} "
                "(AGENTS.md section 2: notional vehicles only)"
            )
        if not self.name:
            raise ValueError(f"{self.id}: name is required")
        for field_name in (
            "cruise_speed_kt",
            "max_range_nm",
            "endurance_min",
            "service_ceiling_ft",
        ):
            if not getattr(self, field_name) > 0:
                raise ValueError(f"{self.id}: {field_name} must be > 0")
        for field_name in ("reserve_min", "max_payload_lb"):
            if getattr(self, field_name) < 0:
                raise ValueError(f"{self.id}: {field_name} must be >= 0")
        if self.reserve_min >= self.endurance_min:
            raise ValueError(f"{self.id}: reserve_min must be less than endurance_min")
        if not self.launch_recovery_modes:
            raise ValueError(f"{self.id}: at least one launch/recovery mode is required")
        unknown = [m for m in self.launch_recovery_modes if m not in LAUNCH_RECOVERY_MODES]
        if unknown:
            raise ValueError(f"{self.id}: unknown launch/recovery mode(s) {unknown}")
