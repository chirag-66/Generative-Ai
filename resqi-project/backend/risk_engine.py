def assess_risk(environment_data):
    weather = environment_data.get("weather", {})
    earthquakes = environment_data.get("earthquakes", [])

    score = 0
    reasons = []

    wind = weather.get("wind_speed", 0) or 0
    rain = weather.get("rain", 0) or 0

    if wind > 40:
        score += 3
        reasons.append(f"High wind speed: {wind} km/h")
    elif wind > 20:
        score += 1
        reasons.append(f"Moderate wind speed: {wind} km/h")

    if rain > 10:
        score += 3
        reasons.append(f"Heavy rain: {rain} mm")
    elif rain > 2:
        score += 1
        reasons.append(f"Light-moderate rain: {rain} mm")

    significant_quakes = [
        eq for eq in earthquakes
        if eq.get("magnitude") is not None and eq["magnitude"] >= 4.5 and eq.get("nearby")
    ]
    if significant_quakes:
        max_mag = max(eq["magnitude"] for eq in significant_quakes)
        score += min(int(max_mag), 6)
        reasons.append(f"{len(significant_quakes)} significant earthquake(s), max M{max_mag}")

    if score >= 6:
        level = "HIGH"
    elif score >= 3:
        level = "MEDIUM"
    else:
        level = "LOW"

    return {"risk_level": level, "risk_score": score, "reasons": reasons}