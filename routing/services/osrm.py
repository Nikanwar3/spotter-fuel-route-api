import requests
from django.conf import settings

from .exceptions import RoutingError

METERS_PER_MILE = 1609.344


def get_route(start, finish):
    """One call to the public OSRM demo routing server. `start`/`finish` are
    (lat, lon) tuples. Returns dict with distance_miles, duration_hours, and
    geometry_coordinates (list of [lon, lat], OSRM's native order).
    """
    start_lat, start_lon = start
    finish_lat, finish_lon = finish
    coords = f"{start_lon},{start_lat};{finish_lon},{finish_lat}"
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{coords}"

    try:
        response = requests.get(
            url,
            params={"overview": "full", "geometries": "geojson", "steps": "false"},
            timeout=settings.EXTERNAL_API_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise RoutingError(
            f"Could not reach the routing service: {exc}", status_code=502
        ) from exc

    payload = response.json()
    if payload.get("code") != "Ok" or not payload.get("routes"):
        raise RoutingError(
            "No drivable route found between the given start and finish "
            f"locations (routing service said: {payload.get('message', payload.get('code'))})."
        )

    route = payload["routes"][0]
    return {
        "distance_miles": route["distance"] / METERS_PER_MILE,
        "duration_hours": route["duration"] / 3600,
        "geometry_coordinates": route["geometry"]["coordinates"],
    }
