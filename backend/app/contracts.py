"""Small boundaries shared by the simulator, HTTPS providers and AWS adapters."""

import json
import os
import time
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
CLOUD = bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
if not CLOUD and not os.getenv("DEMO_ONLY"):
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
IST = ZoneInfo("Asia/Kolkata")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
AI = os.getenv("AI_PROVIDER", "gemini")
SCENARIOS = [
    "Severe early fog",
    "Improving visibility",
    "Better alternative",
    "Sudden deterioration",
    "Missing forecast",
    "AI unavailable",
    "Family reminder",
]


def now():
    return int(time.time())


@lru_cache
def secrets():
    if os.getenv("DEMO_ONLY"):
        return {}
    if CLOUD:
        import boto3

        return json.loads(
            boto3.client("secretsmanager").get_secret_value(
                SecretId=os.environ["SECRET_ARN"]
            )["SecretString"]
        )
    return {k: os.getenv(k) for k in ("GEMINI_API_KEY", "ORS_API_KEY")}


class Input(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )


class Plan(Input):
    source: str = Field(min_length=2, max_length=160)
    destination: str = Field(min_length=2, max_length=160)
    departure: AwareDatetime
    deadline: AwareDatetime | None = None
    delay: int = Field(4, ge=0, le=6)
    language: Literal["en", "te", "hi"] = "en"
    vehicle: Literal["Car"] = "Car"
    scenario: int = Field(0, ge=0, lt=len(SCENARIOS))

    @model_validator(mode="after")
    def valid(self):
        self.departure = self.departure.astimezone(UTC)
        if self.source.casefold() == self.destination.casefold():
            raise ValueError("Choose distinct locations")
        if self.deadline:
            self.deadline = self.deadline.astimezone(UTC)
            if self.deadline <= self.departure:
                raise ValueError("Arrival must follow departure")
        if (
            not datetime.now(UTC) - timedelta(minutes=1)
            <= self.departure
            < datetime.now(UTC) + timedelta(days=6)
        ):
            raise ValueError("Choose a future departure within six days")
        return self


class GeocodingProvider(Protocol):
    def search(self, text: str) -> dict: ...


class RoutingProvider(Protocol):
    def routes(self, source: str, destination: str) -> list[dict]: ...


class WeatherProvider(Protocol):
    def forecast(self, points: list, departure: int, route: int) -> tuple: ...


class AIProvider(Protocol):
    def turn(self, results: list) -> tuple: ...


class NotificationProvider(Protocol):
    def publish(self, event: dict) -> str: ...


class JourneyRepository(Protocol):
    def get(self, owner: str, key: str) -> dict: ...
    def save(self, owner: str, item: dict) -> None: ...
    def items(self, owner: str) -> list: ...
    def due(self, stamp: int) -> list: ...
    def delete(self, owner: str, key: str) -> None: ...
