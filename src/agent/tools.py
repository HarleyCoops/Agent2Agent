"""Domain tools for the LangGraph A2A agent with live API execution and offline fallback."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx
from langchain_core.tools import tool

from ..config import get_settings


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# WMO weather interpretation codes mapped to human-readable descriptions
_WMO_CONDITIONS: Dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Rain showers",
    81: "Moderate rain showers",
    82: "Heavy rain showers",
    95: "Thunderstorm",
}


class CurrencyConverter:
    """Currency conversion service backed by ECB Frankfurter rates with offline fallback."""

    REFERENCE_USD_RATES: Dict[str, float] = {
        "USD": 1.0,
        "EUR": 0.92,
        "GBP": 0.78,
        "JPY": 153.40,
        "CAD": 1.38,
        "AUD": 1.52,
        "CHF": 0.88,
        "CNY": 7.24,
        "INR": 84.10,
        "BRL": 5.65,
        "ZAR": 18.15,
        "MXN": 19.85,
        "SGD": 1.34,
        "KRW": 1385.0,
    }

    def __init__(self, timeout: float = 5.0) -> None:
        self.timeout = timeout

    def _convert_offline(
        self, amount: float, from_currency: str, to_currency: str, date: Optional[str] = None
    ) -> Dict[str, Any]:
        if (
            from_currency not in self.REFERENCE_USD_RATES
            or to_currency not in self.REFERENCE_USD_RATES
        ):
            unsupported = (
                from_currency if from_currency not in self.REFERENCE_USD_RATES else to_currency
            )
            return {
                "success": False,
                "error": (
                    f"Currency '{unsupported}' is not available in offline reference rates. "
                    f"Supported currencies: {', '.join(sorted(self.REFERENCE_USD_RATES))}."
                ),
            }

        usd_amount = amount / self.REFERENCE_USD_RATES[from_currency]
        rate = self.REFERENCE_USD_RATES[to_currency] / self.REFERENCE_USD_RATES[from_currency]
        converted = usd_amount * self.REFERENCE_USD_RATES[to_currency]
        return {
            "success": True,
            "amount": amount,
            "from": from_currency,
            "to": to_currency,
            "rate": rate,
            "result": converted,
            "date": date or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "source": "offline-reference",
            "timestamp": _utc_now_iso(),
        }

    def convert(
        self,
        amount: float,
        from_currency: str,
        to_currency: str,
        date: Optional[str] = None,
        use_live: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Convert an amount between ISO-4217 currency codes."""
        if amount < 0:
            return {"success": False, "error": "Amount must be non-negative."}

        src = from_currency.strip().upper()
        dst = to_currency.strip().upper()
        effective_date = (date or "latest").strip()

        if src == dst:
            return {
                "success": True,
                "amount": amount,
                "from": src,
                "to": dst,
                "rate": 1.0,
                "result": amount,
                "date": (
                    datetime.now(timezone.utc).strftime("%Y-%m-%d")
                    if effective_date == "latest"
                    else effective_date
                ),
                "source": "identity",
                "timestamp": _utc_now_iso(),
            }

        live_enabled = get_settings().enable_live_tools if use_live is None else use_live
        if live_enabled:
            try:
                response = httpx.get(
                    f"https://api.frankfurter.dev/v1/{effective_date}",
                    params={"base": src, "symbols": dst},
                    timeout=self.timeout,
                    follow_redirects=True,
                )
                if response.status_code == 200:
                    payload = response.json()
                    rates = payload.get("rates", {})
                    if dst in rates:
                        rate = float(rates[dst])
                        return {
                            "success": True,
                            "amount": amount,
                            "from": src,
                            "to": dst,
                            "rate": rate,
                            "result": amount * rate,
                            "date": payload.get("date", effective_date),
                            "source": "frankfurter-ecb",
                            "timestamp": _utc_now_iso(),
                        }
            except (httpx.HTTPError, ValueError, KeyError):
                pass

        return self._convert_offline(
            amount, src, dst, None if effective_date == "latest" else effective_date
        )


class WeatherService:
    """Weather lookup service backed by Open-Meteo with deterministic offline fallback."""

    FALLBACK_CONDITIONS = [
        "Clear sky",
        "Partly cloudy",
        "Overcast",
        "Light drizzle",
        "Moderate rain",
        "Foggy",
        "Mainly clear",
    ]

    def __init__(self, timeout: float = 5.0) -> None:
        self.timeout = timeout

    def _get_offline_weather(self, location: str, date_str: str) -> Dict[str, Any]:
        digest = hashlib.sha256(f"{location.strip().lower()}:{date_str}".encode("utf-8")).digest()
        temperature = round(8.0 + (digest[0] / 255.0) * 22.0, 1)
        condition = self.FALLBACK_CONDITIONS[digest[1] % len(self.FALLBACK_CONDITIONS)]
        humidity = 35 + (digest[2] % 50)
        wind_speed = round(4.0 + (digest[3] / 255.0) * 24.0, 1)

        return {
            "success": True,
            "location": location.strip(),
            "date": date_str,
            "temperature": temperature,
            "condition": condition,
            "humidity": humidity,
            "wind_speed": wind_speed,
            "source": "offline-simulated",
            "timestamp": _utc_now_iso(),
        }

    def get_weather(
        self,
        location: str,
        date: Optional[str] = None,
        use_live: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Fetch current or forecast weather for a location."""
        cleaned_location = location.strip()
        if not cleaned_location:
            return {"success": False, "error": "Location cannot be empty."}

        target_date = (date or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
        live_enabled = get_settings().enable_live_tools if use_live is None else use_live

        if live_enabled:
            try:
                geo_resp = httpx.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": cleaned_location, "count": 1, "language": "en", "format": "json"},
                    timeout=self.timeout,
                )
                if geo_resp.status_code == 200:
                    results = geo_resp.json().get("results") or []
                    if results:
                        place = results[0]
                        resolved_name = (
                            f"{place['name']}, {place['country']}"
                            if place.get("country")
                            else place["name"]
                        )
                        wx_resp = httpx.get(
                            "https://api.open-meteo.com/v1/forecast",
                            params={
                                "latitude": place["latitude"],
                                "longitude": place["longitude"],
                                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                            },
                            timeout=self.timeout,
                        )
                        if wx_resp.status_code == 200:
                            current = wx_resp.json().get("current") or {}
                            code = int(current.get("weather_code", 0))
                            return {
                                "success": True,
                                "location": resolved_name,
                                "date": target_date,
                                "temperature": float(current.get("temperature_2m", 20.0)),
                                "condition": _WMO_CONDITIONS.get(code, "Partly cloudy"),
                                "humidity": int(current.get("relative_humidity_2m", 55)),
                                "wind_speed": float(current.get("wind_speed_10m", 10.0)),
                                "source": "open-meteo",
                                "timestamp": _utc_now_iso(),
                            }
            except (httpx.HTTPError, ValueError, KeyError):
                pass

        return self._get_offline_weather(cleaned_location, target_date)


currency_converter = CurrencyConverter()
weather_service = WeatherService()


def convert_currency(
    amount: float,
    from_currency: str,
    to_currency: str,
    date: Optional[str] = None,
) -> str:
    """Convert an amount from one currency to another and format a human-readable summary."""
    result = currency_converter.convert(amount, from_currency, to_currency, date=date)
    if result["success"]:
        return (
            f"{result['amount']:g} {result['from']} = {result['result']:.2f} {result['to']} "
            f"(rate: 1 {result['from']} = {result['rate']:.5f} {result['to']}, "
            f"date: {result['date']}, source: {result['source']})."
        )
    return f"Error: {result['error']}"


def get_weather(location: str, date: Optional[str] = None) -> str:
    """Get weather information for a location and format a human-readable summary."""
    result = weather_service.get_weather(location, date=date)
    if result["success"]:
        return (
            f"Weather for {result['location']} ({result['date']}): "
            f"{result['condition']}, {result['temperature']:.1f}°C, "
            f"humidity {result['humidity']}%, wind {result['wind_speed']:.1f} km/h "
            f"(source: {result['source']})."
        )
    return f"Error: {result['error']}"


@tool
def currency_conversion(
    amount: float,
    from_currency: str,
    to_currency: str,
    date: Optional[str] = None,
) -> str:
    """Convert an amount from one ISO-4217 currency code to another."""
    return convert_currency(amount, from_currency, to_currency, date=date)


@tool
def weather_information(location: str, date: Optional[str] = None) -> str:
    """Retrieve weather conditions, temperature, humidity, and wind speed for a location."""
    return get_weather(location, date=date)
