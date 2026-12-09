"""Geometry helpers: TopoJSON decoding, polygon centroids and distances.

Implemented with NumPy only, so the project does not depend on heavy GIS
libraries. Coordinates are (longitude, latitude) in degrees (EPSG:4326).
"""

from __future__ import annotations

from typing import Any

import numpy as np

EARTH_RADIUS_KM = 6371.0088


class TopoJSONDecoder:
    """Decode the geometries of a quantized TopoJSON topology.

    A topology stores shared borders ("arcs") once. Each arc is a list of
    integer positions where the first is absolute and the rest are deltas;
    ``transform`` converts them back to degrees. Polygons reference arcs by
    index, and a negative index ``~i`` means arc ``i`` reversed.
    """

    def __init__(self, topology: dict[str, Any]) -> None:
        self._arcs = topology["arcs"]
        transform = topology.get("transform")
        if transform:
            self._scale = np.asarray(transform["scale"], dtype=float)
            self._translate = np.asarray(transform["translate"], dtype=float)
        else:
            self._scale = np.ones(2)
            self._translate = np.zeros(2)
        self._quantized = transform is not None
        self._cache: dict[int, np.ndarray] = {}

    def arc(self, index: int) -> np.ndarray:
        """Return arc ``index`` as an (n, 2) array of degrees."""
        if index not in self._cache:
            points = np.asarray(self._arcs[index], dtype=float)[:, :2]
            if self._quantized:
                points = np.cumsum(points, axis=0)
            self._cache[index] = points * self._scale + self._translate
        return self._cache[index]

    def ring(self, arc_indexes: list[int]) -> np.ndarray:
        """Join the arcs of one ring into a closed (n, 2) array."""
        parts = []
        for position, index in enumerate(arc_indexes):
            points = self.arc(index) if index >= 0 else self.arc(~index)[::-1]
            # Consecutive arcs share their end and start point.
            parts.append(points if position == 0 else points[1:])
        return np.concatenate(parts)

    def polygons(self, geometry: dict[str, Any]) -> list[list[np.ndarray]]:
        """Return a geometry as a list of polygons, each a list of rings.

        The first ring of each polygon is the exterior; the rest are holes.
        """
        if geometry["type"] == "Polygon":
            return [[self.ring(ring) for ring in geometry["arcs"]]]
        if geometry["type"] == "MultiPolygon":
            return [[self.ring(ring) for ring in polygon] for polygon in geometry["arcs"]]
        raise ValueError(f"Unsupported geometry type: {geometry['type']}")


def _ring_area_and_centroid(ring: np.ndarray) -> tuple[float, float, float]:
    """Signed planar area and centroid of a closed ring (shoelace formula)."""
    x0, y0 = ring[:-1, 0], ring[:-1, 1]
    x1, y1 = ring[1:, 0], ring[1:, 1]
    cross = x0 * y1 - x1 * y0
    area = cross.sum() / 2
    if area == 0:
        return 0.0, float(ring[:, 0].mean()), float(ring[:, 1].mean())
    centroid_x = ((x0 + x1) * cross).sum() / (6 * area)
    centroid_y = ((y0 + y1) * cross).sum() / (6 * area)
    return float(area), float(centroid_x), float(centroid_y)


def polygon_centroid(polygons: list[list[np.ndarray]]) -> tuple[float, float]:
    """Area-weighted centroid (latitude, longitude) of one or more polygons.

    Exterior rings add area and holes subtract it. The calculation is planar
    in degrees, which is accurate enough at municipal scale.
    """
    total_weight = weighted_x = weighted_y = 0.0
    for rings in polygons:
        for position, ring in enumerate(rings):
            area, centroid_x, centroid_y = _ring_area_and_centroid(ring)
            weight = abs(area) if position == 0 else -abs(area)
            total_weight += weight
            weighted_x += weight * centroid_x
            weighted_y += weight * centroid_y
    if total_weight == 0:
        points = np.concatenate([ring for rings in polygons for ring in rings])
        return float(points[:, 1].mean()), float(points[:, 0].mean())
    return weighted_y / total_weight, weighted_x / total_weight


def line_vertices(features: list[dict[str, Any]], spacing: float) -> np.ndarray:
    """Vertices of GeoJSON line features as (latitude, longitude), thinned out.

    A vertex closer than ``spacing`` degrees to the previous kept vertex is
    dropped; the first and last vertices of every line are always kept and
    heights (Z values) are ignored. Used to measure distances to roads and
    railways with far fewer points than the source geometry.
    """
    points = []
    for feature in features:
        geometry = feature.get("geometry") or {}
        lines = geometry.get("coordinates", [])
        if geometry.get("type") == "LineString":
            lines = [lines]
        for line in lines:
            line = np.asarray(line, dtype=float)[:, :2]
            kept = [line[0]]
            for vertex in line[1:]:
                if np.abs(vertex - kept[-1]).max() >= spacing:
                    kept.append(vertex)
            if not np.array_equal(kept[-1], line[-1]):
                kept.append(line[-1])
            points.extend(kept)
    points = np.asarray(points)
    return points[:, ::-1] if len(points) else np.empty((0, 2))


def haversine_km(
    latitude_1: np.ndarray | float,
    longitude_1: np.ndarray | float,
    latitude_2: np.ndarray | float,
    longitude_2: np.ndarray | float,
) -> np.ndarray:
    """Great-circle distance in kilometers between points (vectorized)."""
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(value, dtype=float)) for value in (latitude_1, longitude_1, latitude_2, longitude_2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def nearest_distance_km(
    origin_latitudes: np.ndarray,
    origin_longitudes: np.ndarray,
    target_latitudes: np.ndarray,
    target_longitudes: np.ndarray,
    chunk_size: int = 512,
) -> tuple[np.ndarray, np.ndarray]:
    """Distance from each origin to its nearest target, and that target's index.

    Used by the ETL steps that measure the distance from every municipality
    to the nearest substation, reservoir, airport, port and so on. Origins
    are processed in chunks to keep memory use low.
    """
    origin_latitudes = np.asarray(origin_latitudes, dtype=float)
    origin_longitudes = np.asarray(origin_longitudes, dtype=float)
    target_latitudes = np.asarray(target_latitudes, dtype=float)
    target_longitudes = np.asarray(target_longitudes, dtype=float)
    if target_latitudes.size == 0:
        raise ValueError("No target points to measure distances to.")

    distances = np.empty(origin_latitudes.size)
    nearest = np.empty(origin_latitudes.size, dtype=int)
    for start in range(0, origin_latitudes.size, chunk_size):
        stop = start + chunk_size
        matrix = haversine_km(
            origin_latitudes[start:stop, None],
            origin_longitudes[start:stop, None],
            target_latitudes[None, :],
            target_longitudes[None, :],
        )
        nearest[start:stop] = matrix.argmin(axis=1)
        distances[start:stop] = matrix.min(axis=1)
    return distances, nearest


def inverse_distance_weighting(
    origin_latitudes: np.ndarray,
    origin_longitudes: np.ndarray,
    target_latitudes: np.ndarray,
    target_longitudes: np.ndarray,
    target_values: np.ndarray,
    neighbours: int = 4,
    power: float = 2.0,
    chunk_size: int = 512,
) -> np.ndarray:
    """Estimate a value at each origin from the nearest measured targets.

    Each origin takes the average of its ``neighbours`` nearest targets,
    weighted by ``1 / distance ** power``, so closer measurements count more.
    An origin that coincides with a target (closer than 10 meters) takes that
    target's value. Targets without a value (NaN) are ignored.

    Used to turn weather-station measurements into municipal values.
    """
    origin_latitudes = np.asarray(origin_latitudes, dtype=float)
    origin_longitudes = np.asarray(origin_longitudes, dtype=float)
    target_values = np.asarray(target_values, dtype=float)
    valid = ~np.isnan(target_values)
    target_latitudes = np.asarray(target_latitudes, dtype=float)[valid]
    target_longitudes = np.asarray(target_longitudes, dtype=float)[valid]
    target_values = target_values[valid]
    if target_values.size == 0:
        raise ValueError("No target points with a value to interpolate from.")
    neighbours = min(neighbours, target_values.size)

    estimates = np.empty(origin_latitudes.size)
    for start in range(0, origin_latitudes.size, chunk_size):
        stop = start + chunk_size
        matrix = haversine_km(
            origin_latitudes[start:stop, None],
            origin_longitudes[start:stop, None],
            target_latitudes[None, :],
            target_longitudes[None, :],
        )
        nearest = np.argpartition(matrix, neighbours - 1, axis=1)[:, :neighbours]
        distances = np.take_along_axis(matrix, nearest, axis=1)
        values = target_values[nearest]
        weights = 1.0 / np.maximum(distances, 0.01) ** power
        estimates[start:stop] = (weights * values).sum(axis=1) / weights.sum(axis=1)
    return estimates


def _points_in_ring(longitudes: np.ndarray, latitudes: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """Even-odd test: which points fall inside one closed ring (ray casting)."""
    x0, y0 = ring[:-1, 0], ring[:-1, 1]
    x1, y1 = ring[1:, 0], ring[1:, 1]
    px, py = longitudes[:, None], latitudes[:, None]
    crosses = (y0 > py) != (y1 > py)
    with np.errstate(divide="ignore", invalid="ignore"):
        x_at_y = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
    return (crosses & (px < x_at_y)).sum(axis=1) % 2 == 1


def features_containing_points(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
    features: list[dict[str, Any]],
) -> list[list[str]]:
    """Return, for each point, the ``id`` of every polygon feature containing it.

    ``features`` are GeoJSON features with Polygon or MultiPolygon geometry.
    Features may overlap (aquifers at different depths, for example), so a
    point can fall in several of them, or in none (abroad or at sea). A
    bounding-box filter keeps the exact test to a few candidates per point.
    """
    latitudes = np.asarray(latitudes, dtype=float)
    longitudes = np.asarray(longitudes, dtype=float)
    result: list[list[str]] = [[] for _ in range(latitudes.size)]

    for feature in features:
        geometry = feature.get("geometry")
        if not geometry:
            continue
        polygons = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            polygons = [polygons]
        rings = [np.asarray(ring, dtype=float)[:, :2] for polygon in polygons for ring in polygon]
        points = np.concatenate(rings)
        in_box = (
            (longitudes >= points[:, 0].min())
            & (longitudes <= points[:, 0].max())
            & (latitudes >= points[:, 1].min())
            & (latitudes <= points[:, 1].max())
        )
        if not in_box.any():
            continue
        candidates = np.flatnonzero(in_box)
        # A point is inside when it crosses an odd number of ring edges in
        # total, which handles holes and multi-part features in one rule.
        inside_count = np.zeros(candidates.size, dtype=int)
        for ring in rings:
            inside_count += _points_in_ring(longitudes[candidates], latitudes[candidates], ring)
        for index in candidates[inside_count % 2 == 1]:
            result[index].append(str(feature["id"]))
    return result


def locate_points(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
    features: list[dict[str, Any]],
) -> list[str | None]:
    """Return the ``id`` of the polygon feature that contains each point.

    Meant for features that do not overlap, such as municipal boundaries.
    Points outside every feature (abroad or at sea) get ``None``.
    """
    return [ids[0] if ids else None for ids in features_containing_points(latitudes, longitudes, features)]
