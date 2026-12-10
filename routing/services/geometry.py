import math

EARTH_RADIUS_MILES = 3958.8

# A conservative (over-inclusive) degrees-per-mile estimate used only to
# build a bounding box for the initial DB prefilter. The precise corridor
# check afterwards uses real haversine distance, so over-inclusion here just
# costs a few extra candidate rows, never correctness.
DEGREES_PER_MILE = 1 / 50


def haversine_miles(lat1, lon1, lat2, lon2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def build_route_points(geometry_coordinates, max_points=800):
    """Turn OSRM's [[lon, lat], ...] geometry into a list of
    {lat, lon, cum_miles} samples with accurate cumulative distance, then
    thin it down to at most `max_points` samples for fast nearest-neighbour
    lookups (thinning never touches the cumulative distance values, so
    mile-marker accuracy is preserved to the precision of the original
    OSRM geometry).
    """
    points = []
    cum_miles = 0.0
    prev = None
    for lon, lat in geometry_coordinates:
        if prev is not None:
            cum_miles += haversine_miles(prev[0], prev[1], lat, lon)
        points.append({"lat": lat, "lon": lon, "cum_miles": cum_miles})
        prev = (lat, lon)

    if len(points) <= max_points:
        return points

    stride = math.ceil(len(points) / max_points)
    thinned = points[::stride]
    if thinned[-1] is not points[-1]:
        thinned.append(points[-1])
    return thinned


def bounding_box(route_points, corridor_miles):
    lats = [p["lat"] for p in route_points]
    lons = [p["lon"] for p in route_points]
    pad = corridor_miles * DEGREES_PER_MILE
    return {
        "min_lat": min(lats) - pad,
        "max_lat": max(lats) + pad,
        "min_lon": min(lons) - pad,
        "max_lon": max(lons) + pad,
    }


def nearest_point_on_route(route_points, lat, lon):
    """Return (distance_miles, cum_miles) for the route sample closest to
    (lat, lon). This approximates true point-to-polyline distance by nearest
    vertex, which is accurate enough given route samples are far denser than
    the corridor width used to filter stations.
    """
    best_dist = None
    best_cum = None
    for p in route_points:
        d = haversine_miles(lat, lon, p["lat"], p["lon"])
        if best_dist is None or d < best_dist:
            best_dist = d
            best_cum = p["cum_miles"]
    return best_dist, best_cum
