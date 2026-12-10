import csv
import json

from django.conf import settings
from django.core.management.base import BaseCommand

from routing.models import FuelStation


class Command(BaseCommand):
    help = (
        "Load the assessment's fuel-price CSV into the database, attaching "
        "lat/lon to each station from the bundled city/state coordinate "
        "table (data/city_state_coords.json). Safe to re-run: it wipes and "
        "reloads FuelStation each time."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv-path",
            default=str(settings.FUEL_PRICES_CSV_PATH),
            help="Path to the fuel prices CSV.",
        )
        parser.add_argument(
            "--coords-path",
            default=str(settings.CITY_STATE_COORDS_PATH),
            help="Path to the city/state -> [lat, lon] JSON lookup.",
        )

    def handle(self, *args, **options):
        with open(options["coords_path"]) as f:
            coords = json.load(f)

        stations = []
        missing_coords = 0

        with open(options["csv_path"], newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                city = row["City"].strip()
                state = row["State"].strip()
                key = f"{city.upper()}|{state}"
                latlon = coords.get(key)
                if latlon is None:
                    missing_coords += 1
                else:
                    missing_coords += 0

                stations.append(
                    FuelStation(
                        opis_truckstop_id=int(row["OPIS Truckstop ID"]),
                        name=row["Truckstop Name"].strip(),
                        address=row["Address"].strip(),
                        city=city,
                        state=state,
                        rack_id=int(row["Rack ID"]) if row["Rack ID"] else None,
                        retail_price=row["Retail Price"],
                        latitude=latlon[0] if latlon else None,
                        longitude=latlon[1] if latlon else None,
                    )
                )

        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(stations, batch_size=1000)

        total = len(stations)
        self.stdout.write(
            self.style.SUCCESS(
                f"Loaded {total} fuel stations "
                f"({total - missing_coords} geocoded, {missing_coords} without "
                "coordinates and therefore excluded from route matching)."
            )
        )
