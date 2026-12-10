from django.db import models


class FuelStation(models.Model):
    """A single truck-stop fuel price record from the assessment's CSV.

    Coordinates are resolved once at load time (see
    management/commands/load_fuel_stations.py) from a bundled city/state ->
    lat/lon table, so the request/response path never needs to geocode
    station data - only the user-supplied start/finish addresses are geocoded
    live.
    """

    opis_truckstop_id = models.IntegerField(db_index=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=128)
    state = models.CharField(max_length=2)
    rack_id = models.IntegerField(null=True, blank=True)
    retail_price = models.DecimalField(max_digits=8, decimal_places=5)

    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["latitude", "longitude"]),
            models.Index(fields=["state"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state}) - ${self.retail_price}/gal"

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None
