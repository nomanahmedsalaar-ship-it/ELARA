import json
import urllib.error
import urllib.request
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


WTTR_API = "https://wttr.in/{location}?format=j1"


class WeatherTool(Tool):
    name = "weather"
    description = "Get current weather and forecast for a location using wttr.in (free, no API key required)."

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="location",
                    type="string",
                    description="City name or location (e.g., 'Karachi', 'London', 'New York').",
                    required=True,
                ),
            ),
        )

    def execute(self, location: str = "", **arguments: Any) -> ToolResult:
        if not location.strip():
            return ToolResult(
                success=False,
                output="",
                error="Location cannot be empty",
            )

        url = WTTR_API.format(location=location.replace(" ", "+"))

        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw)
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Weather request failed: {exc}")

        # Extract current condition and forecast
        current = data.get("current_condition", [{}])[0]
        weather_desc = current.get("weatherDesc", [{}])[0].get("value", "Unknown")
        temp_c = current.get("temp_C", "?")
        feels_like_c = current.get("FeelsLikeC", "?")
        humidity = current.get("humidity", "?")
        wind_kph = current.get("windspeedKmph", "?")
        wind_dir = current.get("winddir16Point", "?")

        # Forecast (next 3 days)
        forecast = data.get("weather", [])[:3]
        forecast_lines = []
        for day in forecast:
            date = day.get("date", "")
            max_temp = day.get("maxtempC", "?")
            min_temp = day.get("mintempC", "?")
            daily_cond = day.get("hourly", [{}])[0].get("weatherDesc", [{}])[0].get("value", "")
            forecast_lines.append(f"{date}: {min_temp}°C–{max_temp}°C, {daily_cond}")

        output = {
            "location": location,
            "current": {
                "condition": weather_desc,
                "temperature_c": temp_c,
                "feels_like_c": feels_like_c,
                "humidity": humidity,
                "wind_kph": wind_kph,
                "wind_direction": wind_dir,
            },
            "forecast": forecast_lines,
        }

        return ToolResult(success=True, output=json.dumps(output, indent=2))