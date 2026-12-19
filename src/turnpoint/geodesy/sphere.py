"""Unit-vector helpers on a spherical earth, for geofence geometry.

Used by the autonomy-envelope model (docs/specs/unmanned-plan-model.md
sections 2.5 and 4). Working on unit vectors, never on raw (lon, lat)
differences, is what keeps the antimeridian and the poles from being
special cases. Distances that are reported to users stay on the WGS 84
geodesic (``turnpoint.geodesy.geodesic``, SOURCES.md S-005); this module only
answers containment-style questions, where a spherical earth is adequate
(spec section 4, "Ellipsoid").

Source: J. P. Snyder, *Map Projections -- A Working Manual*, USGS
Professional Paper 1395 (1987), spherical relations and the gnomonic
projection (SOURCES.md S-021). The angle between unit vectors is computed as
atan2(|u x v|, u . v), which is well conditioned at every angle, unlike
acos(u . v) near 0 and 180 degrees.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

Vec3 = tuple[float, float, float]

# Below this norm the mean of a set of unit vectors has no usable direction
# (for example, vertices spread evenly around a great circle).
_DEGENERATE_NORM = 1e-9


def unit_vector(lat_deg: float, lon_deg: float) -> Vec3:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    c = math.cos(lat)
    return (c * math.cos(lon), c * math.sin(lon), math.sin(lat))


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a: Vec3) -> float:
    return math.sqrt(_dot(a, a))


def angle_deg(u: Vec3, v: Vec3) -> float:
    """Central angle between two unit vectors, degrees, in [0, 180]."""
    return math.degrees(math.atan2(_norm(_cross(u, v)), _dot(u, v)))


def mean_direction(points: Iterable[tuple[float, float]]) -> Vec3:
    """Normalized mean of the unit vectors of ``(lat, lon)`` points.

    Raises ``ValueError`` when the mean has no usable direction.
    """
    sx = sy = sz = 0.0
    for lat, lon in points:
        x, y, z = unit_vector(lat, lon)
        sx, sy, sz = sx + x, sy + y, sz + z
    n = math.sqrt(sx * sx + sy * sy + sz * sz)
    if n < _DEGENERATE_NORM:
        raise ValueError("points have no well-defined center direction")
    return (sx / n, sy / n, sz / n)


def to_lat_lon(v: Vec3) -> tuple[float, float]:
    x, y, z = v
    return (math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x)))
