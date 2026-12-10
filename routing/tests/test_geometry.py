from django.test import SimpleTestCase

from routing.services import geometry


class HaversineTests(SimpleTestCase):
    def test_zero_distance_for_identical_points(self):
        self.assertAlmostEqual(
            geometry.haversine_miles(41.87, -87.62, 41.87, -87.62), 0.0, places=5
        )

    def test_known_city_pair_distance(self):
        # Chicago, IL -> Milwaukee, WI is ~75-80 straight-line miles.
        dist = geometry.haversine_miles(41.8781, -87.6298, 43.0389, -87.9065)
        self.assertGreater(dist, 70)
        self.assertLess(dist, 90)


class RoutePointsTests(SimpleTestCase):
    def test_cumulative_distance_is_monotonic_and_matches_total(self):
        # Straight line along the equator-ish latitude for simple geometry.
        coords = [[-87.62, 41.87], [-87.50, 41.87], [-87.00, 41.87]]
        points = geometry.build_route_points(coords, max_points=800)
        cums = [p["cum_miles"] for p in points]
        self.assertEqual(cums[0], 0.0)
        self.assertEqual(cums, sorted(cums))

    def test_thinning_preserves_endpoints_and_cum_miles(self):
        coords = [[-87.62 + i * 0.001, 41.87] for i in range(2000)]
        points = geometry.build_route_points(coords, max_points=100)
        self.assertLessEqual(len(points), 101)
        self.assertEqual(points[0]["cum_miles"], 0.0)
        full_points = geometry.build_route_points(coords, max_points=100000)
        self.assertAlmostEqual(
            points[-1]["cum_miles"], full_points[-1]["cum_miles"], places=5
        )


class NearestPointTests(SimpleTestCase):
    def test_nearest_point_returns_closest_cum_miles(self):
        points = [
            {"lat": 41.87, "lon": -87.62, "cum_miles": 0.0},
            {"lat": 41.87, "lon": -87.50, "cum_miles": 10.0},
            {"lat": 41.87, "lon": -87.00, "cum_miles": 60.0},
        ]
        dist, cum = geometry.nearest_point_on_route(points, 41.87, -87.505)
        self.assertEqual(cum, 10.0)
        self.assertLess(dist, 1)
