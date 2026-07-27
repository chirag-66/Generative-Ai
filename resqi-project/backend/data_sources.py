import math
import requests
from datetime import datetime, timezone


def calculate_distance_km(lat1, lon1, lat2, lon2):
    R = 6371
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def get_weather(latitude=28.6139, longitude=77.2090):
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": (
            "temperature_2m,relative_humidity_2m,apparent_temperature,"
            "precipitation,rain,showers,snowfall,weather_code,wind_speed_10m"
        ),
        "timezone": "auto"
    }

    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()

        return {
            "source": "Open-Meteo",
            "temperature": data["current"]["temperature_2m"],
            "humidity": data["current"]["relative_humidity_2m"],
            "precipitation": data["current"]["precipitation"],
            "rain": data["current"]["rain"],
            "showers": data["current"]["showers"],
            "wind_speed": data["current"]["wind_speed_10m"],
            "weather_code": data["current"]["weather_code"],
            "timestamp": data["current"]["time"]
        }
    except Exception as error:
        print("Weather API error:", error)
        return {"source": "Open-Meteo", "error": str(error)}


def get_earthquakes(user_lat=None, user_lon=None):
    url = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"

    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()

        earthquakes = []

        for event in data["features"]:
            properties = event["properties"]
            coords = event["geometry"]["coordinates"]
            quake_lon, quake_lat = coords[0], coords[1]

            entry = {
                "magnitude": properties["mag"],
                "place": properties["place"],
                "time": datetime.fromtimestamp(properties["time"] / 1000, tz=timezone.utc).isoformat(),
                "url": properties["url"],
                "latitude": quake_lat,
                "longitude": quake_lon,
            }

            if user_lat is not None and user_lon is not None:
                distance = calculate_distance_km(user_lat, user_lon, quake_lat, quake_lon)
                entry["distance_km"] = round(distance, 1)
                entry["nearby"] = distance <= 500
            else:
                entry["distance_km"] = None
                entry["nearby"] = False

            earthquakes.append(entry)

        if user_lat is not None and user_lon is not None:
            earthquakes.sort(key=lambda eq: (not eq["nearby"], eq["distance_km"]))

        return earthquakes

    except Exception as error:
        print("Earthquake API error:", error)
        return []


def collect_environment_data(latitude=28.6139, longitude=77.2090):
    weather = get_weather(latitude, longitude)
    earthquakes = get_earthquakes(latitude, longitude)

    return {
        "weather": weather,
        "earthquakes": earthquakes,
        "location": {"latitude": latitude, "longitude": longitude},
        "collected_at": datetime.now(timezone.utc).isoformat()
    }