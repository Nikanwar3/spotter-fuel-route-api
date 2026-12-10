import logging

from django.conf import settings
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .serializers import RoutePlanRequestSerializer
from .services import geometry, optimizer, osrm
from .services.exceptions import RouteServiceError
from .services.geocode import geocode_location

logger = logging.getLogger(__name__)


class RoutePlanView(APIView):
    """POST /api/route/

    Body: {"start": "Chicago, IL", "finish": "Los Angeles, CA"}

    Returns the driving route (for mapping) plus a cost-minimal fuel-stop
    plan respecting the vehicle's 500-mile range, and the total trip fuel
    cost at 10 mpg. See README.md for the full algorithm write-up.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "route"

    def post(self, request):
        serializer = RoutePlanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        start_query = serializer.validated_data["start"]
        finish_query = serializer.validated_data["finish"]

        try:
            start_coords = geocode_location(start_query)
            finish_coords = geocode_location(finish_query)
            route = osrm.get_route(start_coords, finish_coords)
            route_points = geometry.build_route_points(route["geometry_coordinates"])
            plan = optimizer.plan_fuel_stops(route["distance_miles"], route_points)
        except RouteServiceError as exc:
            logger.info("route plan failed: %s", exc.message)
            return Response({"error": exc.message}, status=exc.status_code)

        return Response(
            _serialize_response(
                start_query, finish_query, start_coords, finish_coords, route, plan
            )
        )


def _serialize_response(start_query, finish_query, start_coords, finish_coords, route, plan):
    stops = [
        {
            "sequence": i + 1,
            "name": stop.station.name,
            "address": stop.station.address,
            "city": stop.station.city,
            "state": stop.station.state,
            "location": {"lat": stop.station.latitude, "lon": stop.station.longitude},
            "mile_marker": round(stop.mile_marker, 1),
            "price_per_gallon": round(stop.price_per_gallon, 3),
            "gallons_purchased": round(stop.gallons_purchased, 2),
            "cost_usd": round(stop.cost, 2),
        }
        for i, stop in enumerate(plan.stops)
    ]

    return {
        "request": {"start": start_query, "finish": finish_query},
        "route": {
            "start_coordinates": {"lat": start_coords[0], "lon": start_coords[1]},
            "finish_coordinates": {"lat": finish_coords[0], "lon": finish_coords[1]},
            "distance_miles": round(route["distance_miles"], 1),
            "duration_hours": round(route["duration_hours"], 2),
            "geometry": {
                "type": "LineString",
                "coordinates": route["geometry_coordinates"],
            },
        },
        "fuel_plan": {
            "assumptions": {
                "vehicle_max_range_miles": settings.VEHICLE_MAX_RANGE_MILES,
                "vehicle_mpg": settings.VEHICLE_MPG,
                "starts_with_a_full_tank": True,
            },
            "search_corridor_miles": plan.corridor_width_miles,
            "stops": stops,
            "total_gallons": round(plan.total_gallons, 2),
            "total_fuel_cost_usd": round(plan.total_cost, 2),
        },
    }
