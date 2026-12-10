from django.test import TestCase, override_settings

from routing.models import FuelStation
from routing.services import optimizer
from routing.services.exceptions import InfeasibleFuelPlanError

MILES_PER_DEGREE_AT_EQUATOR = 69.17


def straight_route_points(total_miles, num_samples=3000):
    """A route running east along the equator, where 1 degree of longitude
    is a known, easy-to-reason-about number of miles."""
    total_deg = total_miles / MILES_PER_DEGREE_AT_EQUATOR
    coords = [
        [i * total_deg / (num_samples - 1), 0.0] for i in range(num_samples)
    ]
    from routing.services import geometry

    return geometry.build_route_points(coords, max_points=2000)


def make_station(mile_marker, price, name="station"):
    lon = mile_marker / MILES_PER_DEGREE_AT_EQUATOR
    return FuelStation.objects.create(
        opis_truckstop_id=1,
        name=name,
        address="",
        city="Testville",
        state="TX",
        retail_price=price,
        latitude=0.0,
        longitude=lon,
    )


@override_settings(VEHICLE_MAX_RANGE_MILES=500, VEHICLE_MPG=10, ROUTE_CORRIDOR_WIDTH_MILES=2)
class PlanFuelStopsTests(TestCase):
    def test_no_stops_needed_within_single_tank_range(self):
        route_points = straight_route_points(300)
        plan = optimizer.plan_fuel_stops(300, route_points)
        self.assertEqual(plan.stops, [])
        self.assertEqual(plan.total_cost, 0.0)
        self.assertAlmostEqual(plan.total_gallons, 30.0, places=2)

    def test_picks_cheaper_station_over_closer_expensive_one(self):
        # Trip of 600 miles (> 500 range) needs exactly one stop.
        # Expensive station at mile 100 (reachable immediately) vs. cheap
        # station at mile 450 (still reachable within the first 500-mile
        # tank). Optimal strategy: skip the expensive one, fuel at the cheap
        # one with just enough to finish.
        make_station(100, price="5.00", name="expensive")
        cheap = make_station(450, price="2.00", name="cheap")
        route_points = straight_route_points(600)

        plan = optimizer.plan_fuel_stops(600, route_points)

        self.assertEqual(len(plan.stops), 1)
        self.assertEqual(plan.stops[0].station.pk, cheap.pk)
        # Remaining 150 miles at 10 mpg = 15 gallons at $2.00 = $30.
        # Allow slack for route-sampling discretization: mile markers are
        # resolved from a finite set of route samples, not exact geometry.
        self.assertAlmostEqual(plan.total_cost, 30.0, delta=0.5)
        self.assertAlmostEqual(plan.stops[0].gallons_purchased, 15.0, delta=0.5)

    def test_raises_when_gap_exceeds_range(self):
        # Only station is at mile 550 - unreachable from start (> 500 range)
        # even though it would otherwise cover the rest of the trip.
        make_station(550, price="3.00")
        route_points = straight_route_points(900)

        with self.assertRaises(InfeasibleFuelPlanError):
            optimizer.plan_fuel_stops(900, route_points)

    def test_multi_stop_trip_minimizes_total_cost(self):
        # 1000 miles, stations every ~300 miles with varying prices.
        make_station(290, price="4.00", name="a")
        make_station(490, price="2.50", name="b")
        make_station(600, price="4.50", name="c")
        make_station(980, price="3.00", name="d")
        route_points = straight_route_points(1000)

        plan = optimizer.plan_fuel_stops(1000, route_points)

        used_names = [s.station.name for s in plan.stops]
        # Should prefer "b" (cheap) over nearer "a", and should skip the
        # expensive "c" if it can reach "d" directly from "b" instead.
        self.assertIn("b", used_names)
        self.assertNotIn("c", used_names)
        self.assertGreater(plan.total_cost, 0)
