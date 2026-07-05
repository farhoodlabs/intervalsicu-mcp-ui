"""Validate a user's Intervals.icu credentials by calling the API."""

from __future__ import annotations

import httpx


async def validate_credentials(base_url: str, athlete_id: str, api_key: str) -> tuple[bool, str]:
    """Return ``(ok, message)`` after hitting Intervals.icu with the given creds.

    Uses the same HTTP Basic scheme the MCP server uses (username ``API_KEY``).
    """
    athlete_id = athlete_id.strip()
    api_key = api_key.strip()
    if not athlete_id or not api_key:
        return False, "Both athlete ID and API key are required."

    url = f"{base_url}/athlete/{athlete_id}"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                url,
                auth=httpx.BasicAuth("API_KEY", api_key),
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError as exc:
        return False, f"Could not reach Intervals.icu: {exc}"

    if resp.status_code == 200:
        try:
            name = resp.json().get("name") or athlete_id
        except ValueError:
            name = athlete_id
        return True, f"Connected as {name}."
    if resp.status_code in (401, 403):
        return False, "Invalid API key, or it doesn't have access to that athlete."
    if resp.status_code == 404:
        return False, f"Athlete {athlete_id} not found."
    return False, f"Intervals.icu returned HTTP {resp.status_code}."
