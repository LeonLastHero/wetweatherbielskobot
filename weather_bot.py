import os
import requests
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# ==========================================
# CONFIGURATION
# ==========================================

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

CITY = "Bielsko-Biała"
LATITUDE = 49.8224
LONGITUDE = 19.0584

TIMEZONE = ZoneInfo("Europe/Warsaw")

# Minimum probability for notification
MIN_PROBABILITY = 20

# Weather codes for wet conditions
WET_CODES = {
    51, 53, 55,       # Drizzle
    56, 57,           # Freezing drizzle
    61, 63, 65,       # Rain
    66, 67,           # Freezing rain
    71, 73, 75, 77,   # Snow
    80, 81, 82,       # Rain showers
    85, 86,           # Snow showers
    95, 96, 99        # Thunderstorms and hail
}

WEATHER_NAMES = {
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    56: "Freezing drizzle",
    57: "Heavy freezing drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Heavy freezing rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Rain showers",
    81: "Rain showers",
    82: "Heavy rain showers",
    85: "Snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Severe thunderstorm with hail"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


# ==========================================
# TELEGRAM
# ==========================================

def send_telegram(message):

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    response = requests.post(
        url,
        data={
            "chat_id": CHAT_ID,
            "text": message
        },
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError("Telegram message failed")

    logging.info("Telegram notification sent")


# ==========================================
# GET WEATHER FORECAST
# ==========================================

def get_forecast():

    tomorrow = (
        datetime.now(TIMEZONE).date()
        + timedelta(days=1)
    )

    url = "https://api.open-meteo.com/v1/forecast"

    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "hourly": (
            "precipitation_probability,"
            "precipitation,"
            "weather_code,"
            "snowfall"
        ),
        "timezone": "Europe/Warsaw",
        "forecast_days": 2
    }

    response = requests.get(
        url,
        params=params,
        timeout=30
    )

    response.raise_for_status()

    data = response.json()
    hourly = data["hourly"]

    wet_hours = []

    for i, timestamp in enumerate(hourly["time"]):

        forecast_time = datetime.fromisoformat(timestamp)

        if forecast_time.date() != tomorrow:
            continue

        probability = hourly["precipitation_probability"][i]
        precipitation = hourly["precipitation"][i]
        code = hourly["weather_code"][i]
        snowfall = hourly["snowfall"][i]

        probability = probability or 0
        precipitation = precipitation or 0
        snowfall = snowfall or 0

        is_wet = (
            code in WET_CODES
            or precipitation > 0
            or snowfall > 0
        )

        if is_wet and probability >= MIN_PROBABILITY:

            wet_hours.append({
                "time": forecast_time.strftime("%H:%M"),
                "weather": WEATHER_NAMES.get(
                    code, "Wet weather"
                ),
                "probability": probability,
                "precipitation": precipitation,
                "snowfall": snowfall
            })

    return tomorrow, wet_hours


# ==========================================
# GROUP CONSECUTIVE WET HOURS
# ==========================================

def group_wet_hours(wet_hours):

    groups = []

    for hour in wet_hours:

        if not groups:

            groups.append({
                "start": hour["time"],
                "end": hour["time"],
                "weather": hour["weather"],
                "probabilities": [hour["probability"]],
                "precipitation": hour["precipitation"],
                "snowfall": hour["snowfall"]
            })

            continue

        previous = groups[-1]

        previous_end = datetime.strptime(
            previous["end"], "%H:%M"
        )

        current_time = datetime.strptime(
            hour["time"], "%H:%M"
        )

        # Merge all consecutive wet hours,
        # even if the precipitation type changes.
        if current_time - previous_end == timedelta(hours=1):

            previous["end"] = hour["time"]

            previous["probabilities"].append(
                hour["probability"]
            )

            previous["precipitation"] += hour["precipitation"]
            previous["snowfall"] += hour["snowfall"]

            if hour["weather"] not in previous["weather"].split(", "):
                previous["weather"] += ", " + hour["weather"]

        else:

            groups.append({
                "start": hour["time"],
                "end": hour["time"],
                "weather": hour["weather"],
                "probabilities": [hour["probability"]],
                "precipitation": hour["precipitation"],
                "snowfall": hour["snowfall"]
            })

    return groups


# ==========================================
# CREATE TELEGRAM MESSAGE
# ==========================================

def create_message(date, wet_hours):

    if not wet_hours:
        return None

    groups = group_wet_hours(wet_hours)

    message = (
        "🌧️ WET WEATHER ALERT!\n\n"
        f"📍 {CITY}\n"
        f"📅 {date.strftime('%d.%m.%Y')}\n\n"
        "Expected wet weather:\n\n"
    )

    for group in groups:

        start = group["start"]
        end_dt = datetime.strptime(
            group["end"], "%H:%M"
        ) + timedelta(hours=1)

        end = end_dt.strftime("%H:%M")

        probability = max(group["probabilities"])

        message += (
            f"🕒 {start} – {end}\n"
            f"🌦️ {group['weather']}\n"
            f"☔ Max probability: {probability}%\n"
            f"💧 Total precipitation: "
            f"{group['precipitation']:.1f} mm\n"
        )

        if group["snowfall"] > 0:
            message += (
                f"❄️ Snowfall: "
                f"{group['snowfall']:.1f} cm\n"
            )

        message += "\n"

    message += "☂️ Remember your umbrella!"

    return message


# ==========================================
# MAIN WEATHER CHECK
# ==========================================

def check_weather():

    logging.info("Checking tomorrow's weather...")

    tomorrow, wet_hours = get_forecast()

    if wet_hours:

        message = create_message(
            tomorrow,
            wet_hours
        )

        send_telegram(message)

        logging.info(
            f"Found {len(wet_hours)} wet hours "
            f"in {len(group_wet_hours(wet_hours))} periods"
        )

    else:

        send_telegram(
            f"☀️ No wet weather expected tomorrow "
            f"({tomorrow.strftime('%d.%m.%Y')}) in {CITY}."
        )

        logging.info(
            "No wet weather expected tomorrow."
        )


# ==========================================
# RUN ONCE
# ==========================================

if __name__ == "__main__":

    try:

        check_weather()

    except Exception as error:

        logging.exception("Weather bot failed")

        try:
            send_telegram(
                f"⚠️ Weather bot error:\n{error}"
            )

        except Exception:
            logging.exception(
                "Could not send Telegram error message"
            )
