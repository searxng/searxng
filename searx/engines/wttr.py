# SPDX-License-Identifier: AGPL-3.0-or-later
"""wttr.in (weather forecast service)"""

import typing as t
from datetime import datetime
from urllib.parse import quote

from searx import weather
from searx.result_types import EngineResults, WeatherAnswer

if t.TYPE_CHECKING:
    from searx.extended_types import SXNG_Response
    from searx.search.processors import OnlineParams


about = {
    "website": "https://wttr.in",
    "wikidata_id": "Q107586666",
    "official_api_documentation": "https://github.com/chubin/wttr.in#json-output",
    "use_official_api": True,
    "require_api_key": False,
    "results": "JSON",
}

categories = ["weather"]

url = "https://wttr.in/{query}?format=j1&lang={lang}"

# adapted from https://www.worldweatheronline.com/feed/wwoConditionCodes.txt
WWO_TO_CONDITION: dict[str, tuple[str, weather.WeatherConditionType]] = {
    # If no exact match to type alias, the closest approximate match was used
    # weather code ( weather cond desc, weather cond type alias )
    "113": ("Clear/Sunny", "clear sky"),
    "116": ("Partly Cloudy", "partly cloudy"),
    "119": ("Cloudy", "cloudy"),
    "122": ("Overcast", "cloudy"),
    "125": ("Haze", "fog"),
    "128": ("Dust haze", "fog"),
    "131": ("Blowing dust", "fog"),
    "134": ("Dust storm", "fog"),
    "137": ("Sandstorm", "fog"),
    "140": ("Severe sandstorm", "fog"),
    "143": ("Mist", "fog"),
    "146": ("Smoke", "fog"),
    "149": ("Smoky haze", "fog"),
    "152": ("Smog", "fog"),
    "155": ("Severe smog", "fog"),
    "158": ("Saharan dust", "fog"),
    "161": ("Dust", "fog"),
    "176": ("Patchy rain nearby", "rain showers"),
    "179": ("Patchy snow nearby", "snow showers"),
    "182": ("Patchy sleet nearby", "sleet showers"),
    "185": ("Patchy freezing drizzle nearby", "sleet showers"),
    "200": ("Thundery outbreaks in nearby", "rain showers and thunder"),
    "227": ("Blowing snow", "heavy snow showers"),
    "230": ("Blizzard", "heavy snow"),
    "248": ("Fog", "fog"),
    "260": ("Freezing fog", "fog"),
    "263": ("Patchy light drizzle", "light rain showers"),
    "266": ("Light drizzle", "light rain"),
    "281": ("Freezing drizzle", "sleet"),
    "284": ("Heavy freezing drizzle", "heavy sleet"),
    "293": ("Patchy light rain", "light rain showers"),
    "296": ("Light rain", "light rain"),
    "299": ("Moderate rain at times", "rain showers"),
    "302": ("Moderate rain", "rain"),
    "305": ("Heavy rain at times", "heavy rain showers"),
    "308": ("Heavy rain", "heavy rain"),
    "311": ("Light freezing rain", "light sleet"),
    "314": ("Moderate or heavy freezing rain", "sleet"),
    "317": ("Light sleet", "light sleet"),
    "320": ("Moderate or heavy sleet", "sleet"),
    "323": ("Patchy light snow", "light snow showers"),
    "326": ("Light snow", "light snow"),
    "329": ("Patchy moderate snow", "snow showers"),
    "332": ("Moderate snow", "snow"),
    "335": ("Patchy heavy snow", "heavy snow showers"),
    "338": ("Heavy snow", "heavy snow"),
    "350": ("Ice pellets", "sleet"),
    "353": ("Light rain shower", "light rain showers"),
    "356": ("Moderate or heavy rain shower", "rain showers"),
    "359": ("Torrential rain shower", "heavy rain showers"),
    "362": ("Light sleet showers", "light sleet showers"),
    "365": ("Moderate or heavy sleet showers", "sleet showers"),
    "368": ("Light snow showers", "light snow showers"),
    "371": ("Moderate or heavy snow showers", "snow showers"),
    "374": ("Light showers of ice pellets", "light sleet showers"),
    "377": ("Moderate or heavy showers of ice pellets", "sleet showers"),
    "386": ("Patchy light rain in area with thunder", "light rain showers and thunder"),
    "389": ("Moderate or heavy rain in area with thunder", "rain showers and thunder"),
    "392": ("Patchy light snow in area with thunder", "light snow showers and thunder"),
    "395": ("Moderate or heavy snow in area with thunder", "snow and thunder"),
}

# https://github.com/chubin/wttr.in/blob/master/share/defs/options/options.yaml#L131-L212
# fmt: off
WTTR_SUPPORTED_LANGUAGES = [
    # full support
    "am","ar","af","be","bn","ca","da","de",
    "el","et","en","fr","fa","gl","hi","hu",
    "ia","id","it","lt","mg","nb","nl","oc",
    "pa","pl","pt-br","ro","ru","ta","tr",
    "th","uk","vi","zh-cn","zh-tw",
    # partial support
    "az","ba","bg","cy","bs","by","cs","eo",
    "es","eu","fi","ga","hr","hy","is","ja",
    "jv","ka","kk","ko","ky","lv","mk","ml",
    "mr","fy","nn","pt","sk","sl","sr","sr-lat",
    "sv","sw","te","ts","zu","he","zh"
]
# fmt: on


def resolve_language(lang: str) -> str:
    # Best effort mapping of SearXNG locales to supported languages
    lang = lang.lower().replace("_", "-").replace("-hans-", "-").replace("-hant-", "-")
    if lang in WTTR_SUPPORTED_LANGUAGES:
        return lang
    if (abbrev := lang.split("-")[0]) in WTTR_SUPPORTED_LANGUAGES:
        return abbrev
    return "en"


def request(query: str, params: "OnlineParams") -> None:
    lang = resolve_language(params.get("searxng_locale", "en"))
    params["url"] = url.format(query=quote(query), lang=lang)
    params["raise_for_httperror"] = False


def _weather_data(location: weather.GeoLocation, data: dict[str, t.Any], lang: str) -> WeatherAnswer.Item:
    # the naming between different data objects is inconsitent, thus temp_C and
    # tempC are possible
    tempC: float = data.get("temp_C") or data.get("tempC")  # pyright: ignore[reportAssignmentType]
    cond_desc, cond_alias = WWO_TO_CONDITION.get(data["weatherCode"], (None, None))
    if cond_alias is None:
        raise LookupError(f"Unable to resolve weather condition for {data['weatherCode']}")
    translated: list[dict[str, str]] | None = data.get(f"lang_{lang}") or data.get("lang_xx")
    if translated:
        summary: str | None = translated[0].get("value")
    else:
        # English request or missing lang_* keys
        summary = data.get("weatherDesc", [{}])[0].get("value") or cond_desc
    return WeatherAnswer.Item(
        location=location,
        temperature=weather.Temperature(val=tempC, unit="°C"),
        condition=cond_alias,
        summary=summary.rstrip() if summary else None,
        feels_like=weather.Temperature(val=data["FeelsLikeC"], unit="°C"),
        wind_from=weather.Compass(int(data["winddirDegree"])),
        wind_speed=weather.WindSpeed(val=data["windspeedKmph"], unit="km/h"),
        pressure=weather.Pressure(val=data["pressure"], unit="hPa"),
        humidity=weather.RelativeHumidity(data["humidity"]),
        cloud_cover=data.get("cloudcover"),
    )


def response(resp: "SXNG_Response"):
    res = EngineResults()

    if resp.status_code == 404:
        return res

    json_data = resp.json()
    geoloc = weather.GeoLocation.by_query(resp.search_params["query"])
    lang = resolve_language(resp.search_params.get("searxng_locale", "en"))

    weather_answer = WeatherAnswer(
        current=_weather_data(geoloc, json_data["current_condition"][0], lang),
        service="wttr.in",
    )

    for day in json_data["weather"]:
        date = datetime.fromisoformat(day["date"])
        time_slot_len = 24 // len(day["hourly"])
        for index, forecast in enumerate(day["hourly"]):
            forecast_data = _weather_data(geoloc, forecast, lang)
            forecast_data.datetime = weather.DateTime(date.replace(hour=index * time_slot_len + 1))
            weather_answer.forecasts.append(forecast_data)

    res.add(weather_answer)
    return res
