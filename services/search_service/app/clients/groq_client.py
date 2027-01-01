"""Groq SDK client for bounded, schema-validated travel ideas."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Protocol
from uuid import uuid4

from groq import AsyncGroq
from pydantic import BaseModel, ValidationError

from ..schemas.search import (
    FlightRecommendationSet,
    HolidayPackageDataSet,
    HolidayPackageResult,
    HolidayPackageResultSet,
    HotelRecommendationSet,
)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_GROQ_PROMPT_BYTES = 4_096
MAX_GROQ_RESPONSE_BYTES = 32_768


def wrap_ai_package(data: dict[str, object]) -> dict[str, object]:
    """Attach a unique demo ID and an immutable package snapshot to AI output."""
    ai_id = f"ai_{uuid4().hex}"
    snapshot = {
        "type": "HOLIDAY",
        "id": ai_id,
        "name": data["name"],
        "price": str(data["price"]),
        "currency": data["currency"],
        "is_demo": True,
        **data,
    }
    return {
        "id": ai_id,
        "source_item_id": ai_id,
        "source": "ai_generated",
        "is_ai_generated": True,
        "is_bookable": True,
        **data,
        "item_snapshot": snapshot,
    }


class HolidayRecommender(Protocol):
    """Generate validated, fully bookable demo holiday packages."""

    async def generate(self, prompt: str) -> HolidayPackageResultSet: ...


class FlightRecommender(Protocol):
    """Generate validated fictional flight details for demo bookings."""

    async def generate_flights(self, prompt: str) -> FlightRecommendationSet: ...


class HotelRecommender(Protocol):
    """Generate validated fictional hotel details for demo bookings."""

    async def generate_hotels(self, prompt: str) -> HotelRecommendationSet: ...


class SearchRecommender(
    HolidayRecommender, FlightRecommender, HotelRecommender, Protocol
):
    """Provider operations required by the Search Service."""


class GroqClient:
    """Use the asynchronous Groq SDK with bounded retries and response validation."""

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        client: AsyncGroq | None = None,
    ) -> None:
        self._model = model
        self._client = client or AsyncGroq(
            api_key=api_key,
            base_url=GROQ_CHAT_COMPLETIONS_URL.split("/openai/v1/", maxsplit=1)[0],
            timeout=timeout_seconds,
            max_retries=max_retries,
        )

    async def generate(self, prompt: str) -> HolidayPackageResultSet:
        """Generate demo packages and normalize booking-critical fields locally."""
        preferences = self._holiday_preferences(prompt)
        today = date.today()
        raw_packages = await self._generate(
            prompt,
            HolidayPackageDataSet,
            (
                "You are a UK-focused travel package generator creating fictional/demo "
                "data only. Generate holiday packages with EXACT JSON "
                "schema:\n"
                "{\"packages\":[{\"name\":string,\"destination\":string,"
                "\"description\":string,\"duration_days\":integer (3–14),"
                "\"price\":decimal (GBP, realistic round number),"
                "\"currency\":\"GBP\",\"rating\":float 3.0–5.0,"
                "\"package_type\":\"Beach\"|\"City Break\"|\"Cultural\"|"
                "\"Adventure\"|\"All-Inclusive\",\"included_items\":"
                "[string × 3–5],\"available_from\":\"YYYY-MM-DD\","
                "\"available_to\":\"YYYY-MM-DD\",\"start_date\":"
                "\"YYYY-MM-DD\",\"end_date\":\"YYYY-MM-DD\"}]}\n"
                f"Today's date is {today.isoformat()}. Match the requested "
                "destination, "
                "start_date and duration_days exactly. Use dates within the next 12 "
                "months, set end_date to start_date plus duration_days, and ensure the "
                "availability window contains the itinerary. Prices must be realistic "
                "for UK travellers and currency must be GBP. Include every field and "
                "never use null. Use only fictional/demo data: no real inventory, "
                "suppliers, or claims of live availability. Return only the requested "
                "JSON object, without markdown."
            ),
            json_mode=False,
            max_tokens=2_000,
        )
        normalized_packages = [
            self._normalize_holiday_package(package, preferences, today)
            for package in raw_packages.packages
        ]
        return HolidayPackageResultSet(
            packages=[
                HolidayPackageResult.model_validate(
                    wrap_ai_package(package)
                )
                for package in normalized_packages
            ]
        )

    async def generate_flights(self, prompt: str) -> FlightRecommendationSet:
        """Generate bounded attributes for self-contained fictional demo flights."""
        return await self._generate(
            prompt,
            FlightRecommendationSet,
            (
                "You are a fictional demo travel-data generator. Suggest up to five "
                "one-way flight itineraries for the requested IATA "
                "route and date. Return a JSON object with a recommendations array; "
                "each item must contain departure_hour_utc (0-23), duration_minutes, "
                "stops, and estimated_price_gbp (whole number per traveller). Prices "
                "and schedules are fictional demo data, not live fares, availability, "
                "or operating flights. Do not return airline names, flight numbers, "
                "seat counts, booking IDs, or claims of real availability; the "
                "application assigns a fictional demo carrier and ID. Respect cabin, "
                "traveller, stop, and budget preferences when provided."
            ),
        )

    async def generate_hotels(self, prompt: str) -> HotelRecommendationSet:
        """Generate self-contained fictional hotel demo data."""
        return await self._generate(
            prompt,
            HotelRecommendationSet,
            (
                "You are a fictional demo travel-data generator. Suggest up to five "
                "hotel concepts for the requested destination and stay criteria. Do "
                "not use real hotel brands or imply that a property exists. Return a "
                "JSON object with a recommendations array; each item must contain "
                "name, description, highlights, and estimated_nightly_price_gbp (a "
                "whole-number demo price per room per night). Prices and features are "
                "fictional test data, never live rates, confirmed real-world "
                "amenities, "
                "ratings, availability, or supplier inventory. The application assigns "
                "the requested stay dates and a self-contained demo ID. Respect budget "
                "and requested "
                "amenities when provided."
            ),
        )

    async def _generate[Recommendation: BaseModel](
        self,
        prompt: str,
        response_schema: type[Recommendation],
        system_prompt: str,
        *,
        json_mode: bool = True,
        max_tokens: int = 1_000,
    ) -> Recommendation:
        """Request bounded JSON output and validate it against a strict schema."""
        if len(prompt.encode("utf-8")) > MAX_GROQ_PROMPT_BYTES:
            raise ValueError("Groq prompt exceeded the size limit.")

        if json_mode:
            response = await self._client.chat.completions.create(
                model=self._model,
                temperature=0.4,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
            )
        else:
            response = await self._client.chat.completions.create(
                model=self._model,
                temperature=0.4,
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
            )

        if not response.choices:
            raise ValueError("Groq returned an invalid response.")
        content = response.choices[0].message.content
        if not isinstance(content, str):
            raise ValueError("Groq returned an invalid response.")
        if len(content.encode("utf-8")) > MAX_GROQ_RESPONSE_BYTES:
            raise ValueError("Groq response exceeded the size limit.")
        try:
            return response_schema.model_validate(
                json.loads(self._strip_markdown_fence(content))
            )
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise ValueError("Groq returned invalid recommendations.") from exc

    @staticmethod
    def _strip_markdown_fence(content: str) -> str:
        """Accept the JSON code fences commonly added by unconstrained models."""
        match = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", content, re.DOTALL)
        return match.group(1) if match else content

    @staticmethod
    def _holiday_preferences(prompt: str) -> dict[str, object]:
        """Read search criteria from the bounded Search-generated prompt."""
        try:
            payload = json.loads(prompt)
        except json.JSONDecodeError:
            return {}
        if not isinstance(payload, dict):
            return {}
        preferences = payload.get("preferences")
        return preferences if isinstance(preferences, dict) else {}

    @staticmethod
    def _normalize_holiday_package(
        package: BaseModel,
        preferences: dict[str, object],
        today: date,
    ) -> dict[str, object]:
        """Use validated search criteria, not provider dates, as booking facts."""
        data = package.model_dump(mode="python")
        requested_start = preferences.get("start_date")
        start_date = (
            date.fromisoformat(requested_start)
            if isinstance(requested_start, str)
            else data.get("start_date")
        )
        if not isinstance(start_date, date) or start_date < today:
            start_date = today + timedelta(days=60)

        requested_duration = preferences.get("duration_days")
        duration = (
            requested_duration
            if isinstance(requested_duration, int)
            else data.get("duration_days")
        )
        if not isinstance(duration, int) or duration < 1 or duration > 60:
            duration = 6
        end_date = start_date + timedelta(days=duration)
        availability_limit = today + timedelta(days=366)
        if end_date > availability_limit:
            raise ValueError(
                "Requested holiday dates exceed the demo availability window."
            )

        available_from = max(
            today,
            min(start_date - timedelta(days=30), today + timedelta(days=30)),
        )
        available_to = min(availability_limit, end_date + timedelta(days=30))
        destination = preferences.get("destination")
        package_type = data.get("package_type")
        allowed_types = {
            "Beach",
            "City Break",
            "Cultural",
            "Adventure",
            "All-Inclusive",
        }
        data.update(
            {
                "destination": destination
                if isinstance(destination, str) and destination
                else data.get("destination", "Unknown destination"),
                "duration_days": duration,
                "currency": "GBP",
                "package_type": package_type
                if package_type in allowed_types
                else "City Break",
                "available_from": available_from,
                "available_to": available_to,
                "start_date": start_date,
                "end_date": end_date,
            }
        )
        return data

    async def aclose(self) -> None:
        """Release the SDK's pooled asynchronous HTTP client."""
        await self._client.close()
