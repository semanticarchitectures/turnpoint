"""Spherical unit-vector helpers (turnpoint.geodesy.sphere).

Reference values are exact by construction (points on the equator and
meridians), checked by hand.
"""

import pytest

from turnpoint.geodesy.sphere import angle_deg, mean_direction, to_lat_lon, unit_vector


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ((0, 0), (0, 90), 90.0),
        ((0, 0), (0, 180), 180.0),
        ((0, 179), (0, -179), 2.0),  # across the antimeridian
        ((89, 0), (89, 180), 2.0),  # across the North Pole
        ((-90, 0), (-90, 123), 0.0),  # the South Pole is one point at any longitude
        ((0, 0), (0, 0), 0.0),
    ],
)
def test_angle(a, b, expected):
    assert angle_deg(unit_vector(*a), unit_vector(*b)) == pytest.approx(expected, abs=1e-9)


def test_mean_direction_across_antimeridian():
    lat, lon = to_lat_lon(mean_direction([(10, 170), (10, -170), (-10, -170), (-10, 170)]))
    assert lat == pytest.approx(0.0, abs=1e-9)
    assert abs(lon) == pytest.approx(180.0, abs=1e-9)


def test_mean_direction_around_pole():
    lat, _ = to_lat_lon(mean_direction([(80, 0), (80, 90), (80, 180), (80, -90)]))
    assert lat == pytest.approx(90.0, abs=1e-9)


def test_degenerate_mean_rejected():
    with pytest.raises(ValueError, match="center"):
        mean_direction([(0, 0), (0, 90), (0, 180), (0, -90)])
