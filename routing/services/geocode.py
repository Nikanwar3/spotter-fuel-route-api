import requests
from django.conf import settings

from .exceptions import GeocodingError

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

# Nominatim's usage policy (https://operations.osmfoundation.org/policies/nominatim/)
# requires a descriptive User-Agent and asks for no more than ~1 request/sec.
# We make exactly one geocoding call per endpoint (start, finish), so this
# header is the only courtesy needed - no artificial delay is required for a
# single-request flow, but we still identify the client honestly.
HEADERS = {"User-Agent": "spotter-fuel-route-api (take-home assessment)"}


def geocode_location(query: str) -> tuple[float, float]:
    """Resolve a free-form US location string ("Chicago, IL", a full street
    address, a landmark, etc.) to (lat, lon) using the free OpenStreetMap
    Nominatim API. Raises GeocodingError if nothing matches.
    """
    query = (query or "").strip()
    if not query:
        raise GeocodingError("Location must not be empty.")

    try:
        response = requests.get(
            NOMINATIM_URL,
            params={
                "q": query,
                "format": "jsonv2",
                "limit": 1,
                "countrycodes": "us",
            },
            headers=HEADERS,
            timeout=settings.EXTERNAL_API_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise GeocodingError(
            f"Could not reach the geocoding service for '{query}': {exc}",
            status_code=502,
        ) from exc

    results = response.json()
    if not results:
        raise GeocodingError(
            f"Could not find a US location matching '{query}'. Try a more "
            "specific address, or 'City, ST'."
        )

    first = results[0]
    return float(first["lat"]), float(first["lon"])
