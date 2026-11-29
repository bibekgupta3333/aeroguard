"""Spherical geometry for the simulation and planner."""

from __future__ import annotations

from math import asin, atan2, cos, degrees, hypot, isfinite, radians, remainder, sin, sqrt

type Waypoint = tuple[float, float]

EARTH_RADIUS_M = 6_371_000.0


# ---------- pure functions ----------


def validate_waypoint(point: Waypoint) -> None:
    lat, lon = point
    if not (isfinite(lat) and -90 <= lat <= 90 and isfinite(lon) and -180 <= lon <= 180):
        raise ValueError("waypoint latitude and longitude must be finite and in range")


def distance_m(start: Waypoint, end: Waypoint) -> float:
    """Return great-circle distance using the haversine formula."""
    lat1, lat2 = radians(start[0]), radians(end[0])
    dlat = lat2 - lat1
    dlon = radians(remainder(end[1] - start[1], 360))
    haversine = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * asin(sqrt(min(1.0, haversine)))


def bearing_deg(start: Waypoint, end: Waypoint) -> float:
    """Return the initial great-circle bearing clockwise from north."""
    lat1, lat2 = radians(start[0]), radians(end[0])
    dlon = radians(remainder(end[1] - start[1], 360))
    east = sin(dlon) * cos(lat2)
    north = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(dlon)
    heading = degrees(atan2(east, north)) % 360
    return 0.0 if heading == 360 else heading


def destination(start: Waypoint, heading_deg: float, travel_m: float) -> Waypoint:
    """Move along a great circle and wrap longitude at the antimeridian."""
    if travel_m == 0:
        return start
    lat = radians(start[0])
    heading = radians(heading_deg)
    arc = travel_m / EARTH_RADIUS_M
    north = sin(arc) * cos(heading)
    east = sin(arc) * sin(heading)
    meridian = cos(lat) * cos(arc) - sin(lat) * north
    vertical = sin(lat) * cos(arc) + cos(lat) * north
    lat2 = degrees(atan2(vertical, hypot(meridian, east)))
    lon2 = remainder(start[1] + degrees(atan2(east, meridian)), 360)
    return lat2, lon2
