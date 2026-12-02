"""Open-Meteo weather forecast integration for plant care intelligence."""

import time
from datetime import datetime, timezone

import httpx

from app.schemas.plant import WeatherForecastDay, WeatherSummaryResponse

_CACHE_TTL_SECONDS = 900
_weather_cache: dict[str, tuple[float, WeatherSummaryResponse]] = {}

_WMO_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Light rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Light snowfall",
    80: "Rain showers",
    81: "Moderate showers",
    95: "Thunderstorm",
}


def _build_weather_recommendations(
    temp_c: float,
    humidity: int,
    precip_mm: float,
    rain_prob: int,
    forecast_days: list[WeatherForecastDay],
) -> tuple[str, list[str]]:
    recs: list[str] = [
        "Always check soil moisture 3–5 cm below the surface before watering."
    ]
    upcoming_rain = any(d.rain_probability_pct >= 55 or d.precipitation_mm >= 3.0 for d in forecast_days[:2])

    if precip_mm >= 1.0 or rain_prob >= 60 or upcoming_rain:
        primary = "Rain expected or underway — avoid unnecessary outdoor watering and inspect pot drainage."
        recs.append("Skip or delay outdoor watering ahead of forecasted rain.")
    elif temp_c <= 5.0:
        primary = "Cold temperatures — protect tender outdoor and balcony plants from frost or cold drafts."
        recs.append("Reduce watering frequency during cold dormancy and move frost-sensitive pots indoors.")
    elif temp_c >= 31.0:
        primary = "High heat alert — water early in the morning and inspect sun-facing foliage for heat stress."
        recs.append("Provide midday dappled shade for tender leaves during extreme heat.")
    elif humidity <= 38:
        primary = "Dry air detected — group humidity-loving tropicals or use pebble trays."
        recs.append("Check soil moisture sooner for thin-leaved ferns and calatheas.")
    elif humidity >= 78:
        primary = "High ambient humidity — allow topsoil to dry cleanly and keep airflow steady to deter fungal spots."
        recs.append("Ensure healthy spacing and morning-only watering to prevent leaf mold.")
    else:
        primary = "Balanced temperature and humidity — adjust watering by checking soil dryness."

    month = datetime.now(timezone.utc).month
    if month in (12, 1, 2):
        recs.append("Seasonal note: Shorter daylight hours slow root uptake; test soil deeper before watering.")
    elif month in (6, 7, 8):
        recs.append("Seasonal note: Active summer transpiration increases moisture and nutrient demand.")

    return primary, recs


async def get_weather_summary(location: str | None) -> WeatherSummaryResponse:
    """Fetch live weather and 3-day forecast via Open-Meteo without fabricating numbers offline."""
    cleaned = (location or "").strip()
    if not cleaned:
        return WeatherSummaryResponse(
            status="location_unset",
            advice="Set your city or location in Profile Settings to unlock live local weather and rain-aware watering guidance.",
            recommendations=[
                "Check soil moisture by touch before watering rather than following a fixed calendar interval."
            ],
        )

    cache_key = cleaned.lower()
    now_ts = time.monotonic()
    cached = _weather_cache.get(cache_key)
    if cached and (now_ts - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]

    city_query = cleaned.split(",")[0].strip() or cleaned

    try:
        async with httpx.AsyncClient(timeout=3.5) as client:
            geo_res = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city_query, "count": 1, "language": "en", "format": "json"},
            )
            geo_res.raise_for_status()
            results = geo_res.json().get("results") or []
            if not results:
                return WeatherSummaryResponse(
                    status="unavailable",
                    location=cleaned,
                    advice=f"No weather coordinates matched '{cleaned}'. Update your city name in Profile Settings.",
                    recommendations=[
                        "Fallback: inspect topsoil dryness and pot weight before watering."
                    ],
                )

            place = results[0]
            lat = place["latitude"]
            lon = place["longitude"]
            resolved_name = ", ".join(
                p for p in (place.get("name"), place.get("country_code")) if p
            )

            forecast_res = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max",
                    "forecast_days": 3,
                    "timezone": "auto",
                },
            )
            forecast_res.raise_for_status()
            payload = forecast_res.json()
            current = payload.get("current") or {}
            daily = payload.get("daily") or {}

            temp_c = float(current["temperature_2m"])
            humidity = int(current["relative_humidity_2m"])
            precip = float(current.get("precipitation", 0.0))
            code = int(current.get("weather_code", 0))
            condition = _WMO_CODES.get(code, "Mild conditions")

            dates = daily.get("time") or []
            t_mins = daily.get("temperature_2m_min") or []
            t_maxs = daily.get("temperature_2m_max") or []
            r_probs = daily.get("precipitation_probability_max") or []
            p_sums = daily.get("precipitation_sum") or []
            d_codes = daily.get("weather_code") or []

            forecast_days: list[WeatherForecastDay] = []
            for idx, d_str in enumerate(dates[:3]):
                forecast_days.append(
                    WeatherForecastDay(
                        date=str(d_str),
                        temp_min_c=round(float(t_mins[idx]) if idx < len(t_mins) else temp_c, 1),
                        temp_max_c=round(float(t_maxs[idx]) if idx < len(t_maxs) else temp_c, 1),
                        rain_probability_pct=int(r_probs[idx]) if idx < len(r_probs) and r_probs[idx] is not None else 0,
                        precipitation_mm=round(float(p_sums[idx]) if idx < len(p_sums) and p_sums[idx] is not None else 0.0, 1),
                        condition=_WMO_CODES.get(int(d_codes[idx]) if idx < len(d_codes) else code, "Forecast"),
                    )
                )

            today_rain_prob = forecast_days[0].rain_probability_pct if forecast_days else (80 if precip > 0 else 0)
            primary_advice, recs = _build_weather_recommendations(
                temp_c, humidity, precip, today_rain_prob, forecast_days
            )

            summary = WeatherSummaryResponse(
                status="live",
                location=resolved_name or cleaned,
                temperature_c=round(temp_c, 1),
                humidity_pct=humidity,
                rain_probability_pct=today_rain_prob,
                precipitation_mm=round(precip, 1),
                condition=condition,
                advice=primary_advice,
                recommendations=recs,
                forecast_days=forecast_days,
            )
            _weather_cache[cache_key] = (now_ts, summary)
            return summary
    except Exception:
        return WeatherSummaryResponse(
            status="unavailable",
            location=cleaned,
            advice="Weather information is temporarily unavailable. Check topsoil moisture manually before watering.",
            recommendations=[
                "Check top 3–5 cm soil moisture manually before watering.",
                "Monitor leaf firmness and adjust shading during warm afternoons.",
            ],
        )
