"""Tests for the geometry helpers."""

from __future__ import annotations

import numpy as np
import pytest

from etl.geo import TopoJSONDecoder, haversine_km, nearest_distance_km, polygon_centroid


def _square(x0: float, y0: float, size: float) -> np.ndarray:
    return np.array([[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]])


def test_centroid_of_square() -> None:
    latitude, longitude = polygon_centroid([[_square(-4.0, 40.0, 2.0)]])
    assert latitude == pytest.approx(41.0)
    assert longitude == pytest.approx(-3.0)


def test_centroid_ignores_orientation_and_subtracts_holes() -> None:
    outer = _square(0.0, 0.0, 4.0)[::-1]  # clockwise
    hole = _square(0.0, 0.0, 2.0)  # bottom-left quarter removed
    latitude, longitude = polygon_centroid([[outer, hole]])
    # Three remaining unit-2 squares centered at (1, 3), (3, 1) and (3, 3).
    assert latitude == pytest.approx(7 / 3)
    assert longitude == pytest.approx(7 / 3)


def test_centroid_weights_multipolygon_parts_by_area() -> None:
    big = _square(0.0, 0.0, 2.0)  # area 4, center (1, 1)
    small = _square(10.0, 0.0, 1.0)  # area 1, center (10.5, 0.5)
    latitude, longitude = polygon_centroid([[big], [small]])
    assert longitude == pytest.approx((4 * 1 + 1 * 10.5) / 5)
    assert latitude == pytest.approx((4 * 1 + 1 * 0.5) / 5)


def test_topojson_decoding_with_quantized_and_reversed_arcs() -> None:
    topology = {
        "type": "Topology",
        "transform": {"scale": [0.5, 0.5], "translate": [-4.0, 40.0]},
        # Arc 0: (0,0) -> (4,0) -> (4,4); arc 1: (0,0) -> (0,4) -> (4,4), stored as deltas.
        "arcs": [[[0, 0], [4, 0], [0, 4]], [[0, 0], [0, 4], [4, 0]]],
    }
    decoder = TopoJSONDecoder(topology)
    ring = decoder.ring([0, ~1])
    expected = np.array([[-4, 40], [-2, 40], [-2, 42], [-4, 42], [-4, 40]], dtype=float)
    np.testing.assert_allclose(ring, expected)
    polygons = decoder.polygons({"type": "Polygon", "arcs": [[0, ~1]]})
    assert polygon_centroid(polygons) == pytest.approx((41.0, -3.0))


def test_haversine_madrid_barcelona() -> None:
    # Puerta del Sol to Plaça de Catalunya: about 505 km in a straight line.
    distance = haversine_km(40.4169, -3.7035, 41.3870, 2.1700)
    assert distance == pytest.approx(505, abs=5)


def test_nearest_distance_picks_closest_target() -> None:
    distances, nearest = nearest_distance_km(
        np.array([40.0, 41.0]),
        np.array([-3.0, 2.0]),
        np.array([41.0, 40.0, 30.0]),
        np.array([2.0, -3.0, 0.0]),
        max_cells=1,  # one origin per chunk
    )
    assert list(nearest) == [1, 0]
    np.testing.assert_allclose(distances, [0.0, 0.0], atol=1e-9)


def test_nearest_distance_requires_targets() -> None:
    with pytest.raises(ValueError):
        nearest_distance_km(np.array([40.0]), np.array([-3.0]), np.array([]), np.array([]))


def test_inverse_distance_weighting_prefers_closer_stations() -> None:
    from etl.geo import inverse_distance_weighting

    estimates = inverse_distance_weighting(
        np.array([40.0, 40.0]),
        np.array([-3.0, -2.9]),
        np.array([40.0, 40.0, 41.0, 30.0]),
        np.array([-3.0, -2.0, -3.0, 0.0]),
        np.array([10.0, 20.0, 30.0, np.nan]),
        neighbours=3,
    )
    # The first origin sits on a station and takes its value.
    assert estimates[0] == pytest.approx(10.0)
    # The second is nearest to the 10-degree station, so its estimate stays close to 10.
    assert 10.0 < estimates[1] < 15.0


def test_inverse_distance_weighting_requires_values() -> None:
    from etl.geo import inverse_distance_weighting

    with pytest.raises(ValueError):
        inverse_distance_weighting(
            np.array([40.0]), np.array([-3.0]), np.array([41.0]), np.array([-3.0]), np.array([np.nan])
        )


def test_locate_points_handles_holes_and_multipolygons() -> None:
    from etl.geo import locate_points

    def square(x: float, y: float, size: float) -> list[list[float]]:
        return [[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]

    features = [
        {"id": "A", "geometry": {"type": "Polygon", "coordinates": [square(0, 0, 4), square(1, 1, 1)]}},
        {"id": "B", "geometry": {"type": "MultiPolygon", "coordinates": [[square(10, 0, 1)], [square(20, 0, 1)]]}},
    ]
    located = locate_points(
        np.array([0.5, 1.5, 0.5, 0.5, 5.0]),  # latitudes
        np.array([0.5, 1.5, 10.5, 20.5, 5.0]),  # longitudes
        features,
    )
    # Inside A; inside A's hole; in each part of B; outside everything.
    assert located == ["A", None, "B", "B", None]
