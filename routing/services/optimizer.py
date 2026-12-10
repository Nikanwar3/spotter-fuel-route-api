"""Fuel-stop selection: minimum-cost refueling along a fixed route.

Model & assumptions (see README for the full write-up):
  - The vehicle starts the trip with a full tank (VEHICLE_MAX_RANGE_MILES of
    range), so the very first leg never requires a purchase.
  - The tank holds at most VEHICLE_MAX_RANGE_MILES / VEHICLE_MPG gallons, so
    consecutive fuel stops (and the start->first-stop and last-stop->finish
    legs) can never be more than VEHICLE_MAX_RANGE_MILES apart.
  - Fuel can be purchased in any (continuous) amount - at each chosen stop
    you buy exactly enough for the next leg of the journey. Total dollars
    spent are identical whether you "top off" or buy the exact amount
    (consumption only depends on distance), so this assumption costs nothing
    in realism while making the optimization exact and easy to reason about.

Under these assumptions the cheapest plan is the shortest path through a DAG
where nodes are "reachable" fuel stations (plus virtual start/finish nodes)
and the edge i -> j (only present when the gap is within vehicle range) costs
price_i * gap_miles / mpg. Because nodes are naturally ordered by position
along the route, this is solved with an O(n^2) forward DP - n here is the
number of candidate stations within the route corridor, typically a few
dozen to a few hundred, so this is well within the "fast response" goal.
"""

from dataclasses import dataclass

from django.conf import settings
from django.db.models import Q

from routing.models import FuelStation

from . import geometry
from .exceptions import InfeasibleFuelPlanError

# If no feasible fuel plan exists at the default corridor width, retry with a
# progressively wider corridor before giving up - handles routes through
# sparsely-covered areas without forcing the caller to guess a width.
CORRIDOR_WIDEN_STEPS_MILES = [1, 2, 4, 8, 15, 25, 50]


@dataclass
class Candidate:
    station: FuelStation
    mile_marker: float
    distance_from_route_miles: float


@dataclass
class FuelStop:
    station: FuelStation
    mile_marker: float
    gallons_purchased: float
    price_per_gallon: float
    cost: float


@dataclass
class FuelPlan:
    stops: list
    total_cost: float
    total_gallons: float
    corridor_width_miles: float


def find_candidate_stations(route_points, corridor_miles):
    bbox = geometry.bounding_box(route_points, corridor_miles)
    qs = FuelStation.objects.filter(
        latitude__isnull=False,
        longitude__isnull=False,
        latitude__gte=bbox["min_lat"],
        latitude__lte=bbox["max_lat"],
        longitude__gte=bbox["min_lon"],
        longitude__lte=bbox["max_lon"],
    )

    candidates = []
    for station in qs.iterator():
        dist, cum_miles = geometry.nearest_point_on_route(
            route_points, station.latitude, station.longitude
        )
        if dist <= corridor_miles:
            candidates.append(
                Candidate(
                    station=station,
                    mile_marker=cum_miles,
                    distance_from_route_miles=dist,
                )
            )

    candidates.sort(key=lambda c: c.mile_marker)
    return candidates


def _solve_dp(total_distance_miles, candidates, max_range_miles, mpg):
    """Returns (total_cost, chosen_edges) or raises InfeasibleFuelPlanError.
    chosen_edges is a list of (from_index, to_index) along the optimal path.
    nodes[] = [start] + candidates + [finish]
    """
    nodes = [0.0] + [c.mile_marker for c in candidates] + [total_distance_miles]
    n = len(nodes)

    INF = float("inf")
    dp = [INF] * n
    parent = [None] * n
    dp[0] = 0.0

    for i in range(n):
        if dp[i] == INF:
            continue
        for j in range(i + 1, n):
            gap = nodes[j] - nodes[i]
            if gap > max_range_miles:
                break  # nodes sorted ascending -> no further j can be in range
            price = 0.0 if i == 0 else float(candidates[i - 1].station.retail_price)
            cost = dp[i] + price * (gap / mpg)
            if cost < dp[j]:
                dp[j] = cost
                parent[j] = i

    if dp[n - 1] == INF:
        _raise_infeasible(nodes, max_range_miles)

    # reconstruct path
    path = []
    cur = n - 1
    while parent[cur] is not None:
        path.append((parent[cur], cur))
        cur = parent[cur]
    path.reverse()
    return dp[n - 1], path, nodes


def _raise_infeasible(nodes, max_range_miles):
    gaps = [nodes[i + 1] - nodes[i] for i in range(len(nodes) - 1)]
    worst = max(gaps)
    worst_idx = gaps.index(worst)
    raise InfeasibleFuelPlanError(
        "No feasible fueling plan: there is a "
        f"{worst:.1f}-mile stretch of the route (between mile "
        f"{nodes[worst_idx]:.1f} and mile {nodes[worst_idx + 1]:.1f}) with no "
        f"fuel station within range (vehicle range is {max_range_miles} miles). "
        "Try again with a wider search corridor."
    )


def plan_fuel_stops(total_distance_miles, route_points):
    """Top-level entry point: widen the search corridor until a feasible
    plan is found (or we run out of widths), then solve the DP and return a
    FuelPlan.
    """
    max_range = settings.VEHICLE_MAX_RANGE_MILES
    mpg = settings.VEHICLE_MPG

    if total_distance_miles <= max_range:
        return FuelPlan(
            stops=[], total_cost=0.0, total_gallons=total_distance_miles / mpg,
            corridor_width_miles=0,
        )

    widths = sorted(set([settings.ROUTE_CORRIDOR_WIDTH_MILES, *CORRIDOR_WIDEN_STEPS_MILES]))
    last_error = None
    for width in widths:
        candidates = find_candidate_stations(route_points, width)
        try:
            total_cost, path, nodes = _solve_dp(
                total_distance_miles, candidates, max_range, mpg
            )
        except InfeasibleFuelPlanError as exc:
            last_error = exc
            continue

        stops = []
        for from_idx, to_idx in path:
            if from_idx == 0:
                continue  # the start node is virtual, never a purchase
            candidate = candidates[from_idx - 1]
            gap = nodes[to_idx] - nodes[from_idx]
            gallons = gap / mpg
            price = float(candidate.station.retail_price)
            stops.append(
                FuelStop(
                    station=candidate.station,
                    mile_marker=candidate.mile_marker,
                    gallons_purchased=gallons,
                    price_per_gallon=price,
                    cost=gallons * price,
                )
            )

        return FuelPlan(
            stops=stops,
            total_cost=total_cost,
            total_gallons=total_distance_miles / mpg,
            corridor_width_miles=width,
        )

    raise last_error
