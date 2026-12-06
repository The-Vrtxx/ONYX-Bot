
"""Owner-only Daily Challenges configuration API for ONYX."""

import json

from aiohttp import web


MAX_REWARD = 2_000_000_000

DEFAULT_SETTINGS = {
    "enabled": True,
    "challenges_per_day": 3,
    "reset_timezone": "UTC",
    "challenge_xp_reward": 150,
    "challenge_credit_reward": 100,
    "completion_bonus_xp": 400,
    "completion_bonus_credits": 500,
}


INTEGER_BOUNDS = {
    "challenges_per_day": (1, 10),
    "challenge_xp_reward": (0, MAX_REWARD),
    "challenge_credit_reward": (0, MAX_REWARD),
    "completion_bonus_xp": (0, MAX_REWARD),
    "completion_bonus_credits": (0, MAX_REWARD),
}


def _raw_dict(raw):
    if isinstance(raw, dict):
        return dict(raw)

    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def normalize_settings(raw):
    """Return a complete, safe settings object."""
    saved = _raw_dict(raw)
    settings = dict(DEFAULT_SETTINGS)

    if isinstance(saved.get("enabled"), bool):
        settings["enabled"] = saved["enabled"]

    timezone_name = saved.get("reset_timezone")

    if isinstance(timezone_name, str) and timezone_name in {
        "UTC",
        "America/New_York",
    }:
        settings["reset_timezone"] = timezone_name

    for key, (minimum, maximum) in INTEGER_BOUNDS.items():
        value = saved.get(key)

        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and minimum <= value <= maximum
        ):
            settings[key] = value

    return settings


def validate_settings(body, current):
    """Validate and merge an owner settings update."""
    if not isinstance(body, dict) or not body:
        raise ValueError("Provide at least one setting to update.")

    allowed = set(DEFAULT_SETTINGS)

    unsupported = set(body) - allowed

    if unsupported:
        raise ValueError(
            "Unsupported settings: " + ", ".join(sorted(unsupported))
        )

    updated = dict(current)

    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise ValueError("enabled must be true or false.")

        updated["enabled"] = body["enabled"]

    if "reset_timezone" in body:
        timezone_name = body["reset_timezone"]

        if timezone_name not in {"UTC", "America/New_York"}:
            raise ValueError(
                "Reset timezone must be UTC or America/New_York."
            )

        updated["reset_timezone"] = timezone_name

    for key, (minimum, maximum) in INTEGER_BOUNDS.items():
        if key not in body:
            continue

        value = body[key]

        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not minimum <= value <= maximum
        ):
            raise ValueError(
                f"{key} must be a whole number from "
                f"{minimum:,} to {maximum:,}."
            )

        updated[key] = value

    return updated


async def ensure_daily_challenge_tables(conn):
    """Create the persistent owner configuration table."""
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_daily_challenge_settings (
            id SMALLINT PRIMARY KEY CHECK (id = 1),
            settings JSONB NOT NULL DEFAULT '{}'::jsonb,
            updated_by BIGINT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await conn.execute("""
        INSERT INTO onyx_daily_challenge_settings (id, settings)
        VALUES (1, $1::jsonb)
        ON CONFLICT (id) DO NOTHING
    """, json.dumps(DEFAULT_SETTINGS))


def register_daily_challenge_owner_routes(
    app,
    require_user,
    bot_owner_id,
):
    """Register owner-only Daily Challenges settings routes."""

    def require_owner(request):
        user_id = require_user(request)

        if (
            not bot_owner_id
            or str(user_id) != str(bot_owner_id)
        ):
            raise web.HTTPForbidden(
                text=(
                    '{"error":"Only the ONYX owner can manage '
                    'Daily Challenges."}'
                ),
                content_type="application/json",
            )

        try:
            return int(user_id)
        except (TypeError, ValueError):
            raise web.HTTPForbidden(
                text='{"error":"Owner identity could not be verified."}',
                content_type="application/json",
            )

    async def get_settings(request):
        require_owner(request)

        pool = request.app["db"]

        async with pool.acquire() as conn:
            await ensure_daily_challenge_tables(conn)

            row = await conn.fetchrow("""
                SELECT settings, updated_by, updated_at
                FROM onyx_daily_challenge_settings
                WHERE id = 1
            """)

        return web.json_response({
            "settings": normalize_settings(row["settings"]),
            "updated_by": (
                str(row["updated_by"])
                if row["updated_by"] is not None else None
            ),
            "updated_at": (
                row["updated_at"].isoformat()
                if row["updated_at"] else None
            ),
        })

    async def update_settings(request):
        actor_id = require_owner(request)

        try:
            body = await request.json()

            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")

        except ValueError as error:
            return web.json_response(
                {"error": str(error)},
                status=400,
            )

        except Exception:
            return web.json_response(
                {"error": "Invalid JSON request body."},
                status=400,
            )

        pool = request.app["db"]

        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await ensure_daily_challenge_tables(conn)

                    row = await conn.fetchrow("""
                        SELECT settings
                        FROM onyx_daily_challenge_settings
                        WHERE id = 1
                        FOR UPDATE
                    """)

                    current = normalize_settings(
                        row["settings"] if row else {}
                    )

                    updated = validate_settings(body, current)

                    await conn.execute("""
                        UPDATE onyx_daily_challenge_settings
                        SET settings = $1::jsonb,
                            updated_by = $2,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = 1
                    """, json.dumps(updated), actor_id)

        except ValueError as error:
            return web.json_response(
                {"error": str(error)},
                status=400,
            )

        return web.json_response({
            "ok": True,
            "message": "Daily Challenge settings saved.",
            "settings": updated,
        })

    app.router.add_get(
        "/api/owner/daily-challenges",
        get_settings,
    )

    app.router.add_put(
        "/api/owner/daily-challenges",
        update_settings,
    )
