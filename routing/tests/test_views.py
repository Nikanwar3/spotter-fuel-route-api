from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from routing.models import FuelStation
from routing.services.exceptions import GeocodingError, RoutingError

MILES_PER_DEGREE_AT_EQUATOR = 69.17


def equator_route(total_miles, num_samples=200):
    total_deg = total_miles / MILES_PER_DEGREE_AT_EQUATOR
    return {
        "distance_miles": total_miles,
        "duration_hours": total_miles / 60,
        "geometry_coordinates": [
            [i * total_deg / (num_samples - 1), 0.0] for i in range(num_samples)
        ],
    }


@override_settings(VEHICLE_MAX_RANGE_MILES=500, VEHICLE_MPG=10, ROUTE_CORRIDOR_WIDTH_MILES=2)
class RoutePlanViewTests(TestCase):
    def setUp(self):
        self.url = reverse("plan-route")
        FuelStation.objects.create(
            opis_truckstop_id=1,
            name="Mid-Trip Fuel",
            address="",
            city="Testville",
            state="TX",
            retail_price="2.50",
            latitude=0.0,
            longitude=250 / MILES_PER_DEGREE_AT_EQUATOR,
        )

    @patch("routing.views.osrm.get_route")
    @patch("routing.views.geocode_location")
    def test_happy_path_returns_route_and_fuel_plan(self, mock_geocode, mock_route):
        mock_geocode.side_effect = [(0.0, 0.0), (0.0, 600 / MILES_PER_DEGREE_AT_EQUATOR)]
        mock_route.return_value = equator_route(600)

        response = self.client.post(
            self.url,
            data={"start": "A, TX", "finish": "B, TX"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["route"]["distance_miles"], 600)
        self.assertEqual(len(body["fuel_plan"]["stops"]), 1)
        self.assertEqual(body["fuel_plan"]["stops"][0]["name"], "Mid-Trip Fuel")
        self.assertGreater(body["fuel_plan"]["total_fuel_cost_usd"], 0)

    def test_missing_fields_returns_400(self):
        response = self.client.post(
            self.url, data={"start": "A, TX"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)

    @patch("routing.views.geocode_location")
    def test_geocoding_failure_returns_error_body(self, mock_geocode):
        mock_geocode.side_effect = GeocodingError("not found")
        response = self.client.post(
            self.url,
            data={"start": "Nowhere", "finish": "B, TX"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "not found"})

    @patch("routing.views.osrm.get_route")
    @patch("routing.views.geocode_location")
    def test_routing_failure_returns_502(self, mock_geocode, mock_route):
        mock_geocode.side_effect = [(0.0, 0.0), (0.0, 1.0)]
        mock_route.side_effect = RoutingError("no route", status_code=502)
        response = self.client.post(
            self.url,
            data={"start": "A, TX", "finish": "B, TX"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 502)
