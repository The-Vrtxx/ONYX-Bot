
"""Shared owner-controlled settings for ONYX economy activities."""

import json

from owner_economy_settings_api import (
    default_settings,
    ensure_economy_settings_tables,
    normalize_settings,
)


async def get_owner_economy_settings(pool):
    """Return the complete saved owner economy configuration."""

    await ensure_economy_settings_tables(pool)

    async with pool.acquire() as conn:
        raw = await conn.fetchval("""
            SELECT settings
            FROM onyx_economy_owner_settings
            WHERE id = 1
        """)

    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raw = {}

    return normalize_settings(raw)


async def get_activity_settings(pool, activity):
    """Return settings for one earning activity."""

    settings = await get_owner_economy_settings(pool)
    return settings["activities"].get(activity)


async def economy_is_enabled(pool):
    """Check the owner-controlled global economy switch."""

    settings = await get_owner_economy_settings(pool)
    return bool(settings["enabled"])


async def activity_is_enabled(pool, activity):
    """Check the global switch and an individual activity switch."""

    settings = await get_owner_economy_settings(pool)

    if not settings["enabled"]:
        return False

    activity_settings = settings["activities"].get(activity)

    return bool(
        activity_settings
        and activity_settings.get("enabled", True)
    )
