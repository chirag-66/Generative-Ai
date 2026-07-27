import os
import math
import requests
from dotenv import load_dotenv

load_dotenv()

ORS_API_KEY = os.getenv("ORS_API_KEY")
ORS_DIRECTIONS_URL = "https://api.openrouteservice.org/v2/directions/driving-car/geojson"


def calculate_bearing(lat1, lon1, lat2, lon2):
    """Bearing (degrees) from point 1 to point 2."""
    lat1_r, lat2_r = math.radians(lat1), math.radians(lat2)
    d_lon = math.radians(lon2 - lon1)
    x = math.sin(d_lon) * math.cos(lat2_r)
    y = math.cos(lat1_r) * math.sin(lat2_r) - math.sin(lat1_r) * math.cos(lat2_r) * math.cos(d_lon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def offset_point(lat, lon, bearing_deg, distance_km):
    """Given a start point, bearing, and distance, returns a new lat/lon."""
    R = 6371.0
    bearing = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)

    lat2 = math.asin(
        math.sin(lat1) * math.cos(distance_km / R)
        + math.cos(lat1) * math.sin(distance_km / R) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(distance_km / R) * math.cos(lat1),
        math.cos(distance_km / R) - math.sin(lat1) * math.sin(lat2)
    )
    return math.degrees(lat2), math.degrees(lon2)


def get_evacuation_route(user_lat, user_lon, hazard_lat=None, hazard_lon=None, distance_km=5):
    """
    Computes a route heading away from a hazard point. If no hazard point is
    given, picks a default safe-distance point (fallback only).
    Returns route geometry + distance/duration, or an error dict.
    """
    if not ORS_API_KEY:
        return {"error": "Routing service not configured (missing ORS_API_KEY)."}

    if hazard_lat is not None and hazard_lon is not None:
        bearing_from_hazard = calculate_bearing(hazard_lat, hazard_lon, user_lat, user_lon)
        safe_lat, safe_lon = offset_point(user_lat, user_lon, bearing_from_hazard, distance_km)
    else:
        safe_lat, safe_lon = offset_point(user_lat, user_lon, 0, distance_km)

    try:
        response = requests.post(
            ORS_DIRECTIONS_URL,
            json={"coordinates": [[user_lon, user_lat], [safe_lon, safe_lat]]},
            headers={"Authorization": ORS_API_KEY, "Content-Type": "application/json"},
            timeout=10
        )
        response.raise_for_status()
        data = response.json()

        feature = data["features"][0]
        coordinates = feature["geometry"]["coordinates"]
        route_latlon = [[c[1], c[0]] for c in coordinates]
        summary = feature["properties"]["summary"]

        return {
            "route": route_latlon,
            "distance_km": round(summary["distance"] / 1000, 2),
            "duration_min": round(summary["duration"] / 60, 1),
            "destination": {"latitude": safe_lat, "longitude": safe_lon}
        }

    except Exception as error:
        print("Routing API error:", error)
        return {"error": str(error)}