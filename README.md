# Spotter Fuel Route API

A Django + Django REST Framework API that, given a start and finish location
within the USA, returns the driving route and a **cost-minimal fuel stop
plan** for a vehicle with a 500-mile range and 10 mpg fuel economy.

Built for the Spotter Backend Django Engineer coding assessment.

## What it does

`POST /api/route/` with a start and finish location returns:

- The driving route (distance, duration, and full GeoJSON geometry for mapping)
- An ordered list of fuel stops along the route, each with the station's
  name/address/location, price per gallon, and gallons purchased
- Total gallons needed and total dollars spent on fuel for the whole trip

## Quickstart

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python manage.py migrate
python manage.py load_fuel_stations   # loads data/fuel_prices.csv -> DB
python manage.py runserver
```

Then:

```bash
curl -X POST http://127.0.0.1:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "Chicago, IL", "finish": "Dallas, TX"}'
```

A Postman collection is included at [`postman_collection.json`](postman_collection.json)
(import it and set `base_url` if not running on `localhost:8000`).

### Docker

```bash
docker build -t spotter-fuel-route-api .
docker run -p 8000:8000 spotter-fuel-route-api
```

### Example response (trimmed)

```json
{
  "route": {
    "distance_miles": 967.2,
    "duration_hours": 17.17,
    "geometry": { "type": "LineString", "coordinates": [[-87.62, 41.88], "..."] }
  },
  "fuel_plan": {
    "assumptions": { "vehicle_max_range_miles": 500, "vehicle_mpg": 10, "starts_with_a_full_tank": true },
    "stops": [
      {
        "sequence": 1,
        "name": "PILOT TRAVEL CENTERS #442",
        "city": "Hayti", "state": "MO",
        "location": { "lat": 36.232528, "lon": -89.747362 },
        "mile_marker": 440.2,
        "price_per_gallon": 3.256,
        "gallons_purchased": 8.04,
        "cost_usd": 26.19
      }
    ],
    "total_gallons": 96.72,
    "total_fuel_cost_usd": 157.94
  }
}
```

## Architecture

```
request -> geocode(start) -> geocode(finish) -> route(start, finish) -> fuel-stop DP -> response
             (Nominatim)       (Nominatim)         (OSRM)              (in-process, no API calls)
```

Only **3 external API calls per request** (2 geocode + 1 route) - within the
assessment's "two or three calls acceptable" budget. Both are free and
require no API key:

- **Geocoding** - [OpenStreetMap Nominatim](https://nominatim.org/release-docs/latest/api/Search/):
  accepts both "City, ST" and full street addresses, biased to `countrycodes=us`.
- **Routing** - [OSRM](http://project-osrm.org/) public demo server: one call
  returns the full route geometry + distance in a single request.

Fuel price data is **never** geocoded at request time - see "Data pipeline" below.

### Fuel stop selection algorithm

This is the interesting part, in `routing/services/optimizer.py`.

**Assumptions** (stated explicitly since the problem is under-specified without them):

1. The vehicle starts the trip with a full tank (500 miles of range), so the
   first leg never requires a purchase - this mirrors how real trip-cost
   calculators work (you don't pay for fuel you already had before the trip).
2. The tank holds at most 500/10 = 50 gallons, so consecutive stops (and the
   start -> first-stop / last-stop -> finish legs) can never exceed 500 miles.
3. Fuel can be bought in any (continuous) amount. Total dollars spent only
   depends on how many gallons you buy and at what price - not on how full
   the tank is kept - so this assumption costs nothing in realism while
   making the optimization exact.

**Finding candidate stations**: the route geometry from OSRM is converted
into a list of `{lat, lon, cumulative_miles}` samples. Stations are first
filtered by a bounding-box query (fast, uses a DB index on lat/lon), then by
true haversine distance to the nearest route sample ("search corridor",
default 5 miles - truck stops cluster tightly around highway exits). If no
feasible plan exists at the default width, the corridor auto-widens
(1/2/4/8/15/25/50 miles) before giving up, so sparsely-covered stretches
don't fail outright.

**Optimization**: under the assumptions above, the cheapest plan is a
shortest path through a DAG where nodes are the candidate stations (plus
virtual start/finish nodes) ordered by position along the route, and an edge
`i -> j` exists only when the gap is within the 500-mile range, costing
`price_i * gap_miles / mpg`. Because nodes are already sorted by position,
this is solved with a simple **O(n²) forward DP** (n = candidates in the
corridor, typically tens to a few hundred) - fast, provably optimal under the
stated assumptions, and easy to verify by hand (see the worked examples in
`routing/tests/test_optimizer.py`).

If a stretch of the route has no station within range at any corridor width,
the API returns a `422` explaining exactly which stretch is infeasible,
rather than silently producing a wrong answer.

### Data pipeline (fuel prices -> queryable, geocoded stations)

`data/fuel_prices.csv` is the assessment's attached file - it has
truckstop name/address/city/state/price but **no coordinates**. Since the
addresses are highway-exit descriptions ("I-44, EXIT 283 & US-69") rather
than standard mailing addresses, they aren't reliably geocodable via a
street-address API. Instead, each station is geocoded **once, offline, at
city/state granularity**:

1. The ~3,800 unique (city, state) pairs in the CSV were matched against the
   free, public [US Census Bureau Gazetteer Files](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html)
   (Places + County Subdivisions, 2024 vintage) to get each city's centroid
   lat/lon - no API calls, no rate limits, authoritative government data.
2. This produced `data/city_state_coords.json` (committed to the repo), a
   `"CITY|ST": [lat, lon]` lookup covering 96% of the stations in the CSV.
   The remaining ~4% (mostly unincorporated hamlets/townships not present in
   the Gazetteer, plus a handful of Canadian entries in the source CSV) are
   loaded with `latitude`/`longitude` left `null` and are simply excluded
   from route matching - they still exist in the DB for completeness.
3. `python manage.py load_fuel_stations` joins the CSV against this lookup
   and bulk-loads `FuelStation` rows. Safe to re-run.

This keeps the request path free of any per-station network calls and keeps
city-level accuracy, which is what matters for "is this station within N
miles of the highway" - exact street-level precision isn't needed here.

## Testing

```bash
python manage.py test routing
```

13 tests covering the haversine/route-sampling geometry helpers, the DP
optimizer (including a hand-verified "skip the closer expensive station"
case and an infeasible-gap case), and the view layer (external services
mocked, so tests need no network).

## Known limitations / things I'd change for production

- Nominatim's shared demo server has an informal 1 req/sec usage policy;
  fine for a single request's 2 calls, but would need a self-hosted instance
  or a commercial geocoder (Google/Mapbox/Geoapify) under real load.
- Same for the OSRM demo server - self-host for production traffic.
- ~4% of fuel stations have no coordinates (see above) and are invisible to
  the optimizer; a production version would backfill these via a one-time
  paid geocoding batch job.
- The route-to-station distance check uses nearest-sample-point distance
  rather than true point-to-segment distance; accurate enough given OSRM's
  geometry density relative to the corridor width, but a true polyline
  projection would be more precise.
