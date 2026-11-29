
"""Owner-only ONYX economy earning settings API."""

import json

from aiohttp import web


MAX_CREDITS = 2_000_000_000
MAX_COOLDOWN = 2_592_000  # 30 days

ACTIVITY_DEFAULTS = {
    "daily": {
        "enabled": True,
        "reward": 500,
        "cooldown": 86400,
    },
    "weekly": {
        "enabled": True,
        "reward": 2500,
        "cooldown": 604800,
    },
    "work": {
        "enabled": True,
        "minimum": 100,
        "maximum": 300,
        "cooldown": 3600,
    },
    "beg": {
        "enabled": True,
        "minimum": 10,
        "maximum": 100,
        "cooldown": 1800,
        "success_chance": 65,
    },
    "fish": {
        "enabled": True,
        "minimum": 20,
        "maximum": 100,
        "cooldown": 300,
    },
    "hunt": {
        "enabled": True,
        "minimum": 40,
        "maximum": 180,
        "cooldown": 600,
    },
    "search": {
        "enabled": True,
        "minimum": 10,
        "maximum": 90,
        "cooldown": 180,
    },
    "crime": {
        "enabled": True,
        "minimum": 80,
        "maximum": 300,
        "cooldown": 900,
        "success_chance": 60,
        "fine_minimum": 20,
        "fine_maximum": 100,
    },
}


def default_settings():
    return {
        "enabled": True,
        "activities": {
            key: dict(value)
            for key, value in ACTIVITY_DEFAULTS.items()
        },
    }


async def ensure_economy_settings_tables(pool):
    """Create the persistent economy configuration table."""

    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_economy_owner_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                settings JSONB NOT NULL DEFAULT '{}'::jsonb,
                updated_by BIGINT,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            INSERT INTO onyx_economy_owner_settings (id, settings)
            VALUES (1, $1::jsonb)
            ON CONFLICT (id) DO NOTHING
        """, json.dumps(default_settings()))


def normalize_settings(raw):
    """Fill missing settings with defaults without discarding saved values."""

    defaults = default_settings()

    try:
        if isinstance(raw, dict):
            saved = raw
        else:
            saved = json.loads(raw or "{}")
    except (TypeError, ValueError):
        saved = {}

    if not isinstance(saved, dict):
        saved = {}

    result = {
        "enabled": saved.get("enabled", defaults["enabled"]),
        "activities": {},
    }

    if not isinstance(result["enabled"], bool):
        result["enabled"] = True

    saved_activities = saved.get("activities", {})

    if not isinstance(saved_activities, dict):
        saved_activities = {}

    for activity, defaults_for_activity in ACTIVITY_DEFAULTS.items():
        values = dict(defaults_for_activity)
        supplied = saved_activities.get(activity, {})

        if isinstance(supplied, dict):
            for field in defaults_for_activity:
                if field in supplied:
                    values[field] = supplied[field]

        result["activities"][activity] = values

    return result


def validate_settings(body, current):
    """Validate partial owner changes and return the complete new settings."""

    if not isinstance(body, dict):
        raise ValueError("Expected a JSON object.")

    allowed_top = {"enabled", "activities"}
    unknown = set(body) - allowed_top

    if unknown:
        raise ValueError(
            "Unsupported settings: " + ", ".join(sorted(unknown))
        )

    updated = normalize_settings(current)

    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise ValueError("Economy enabled must be true or false.")
        updated["enabled"] = body["enabled"]

    activities = body.get("activities", {})

    if not isinstance(activities, dict):
        raise ValueError("Activities must be a JSON object.")

    unknown_activities = set(activities) - set(ACTIVITY_DEFAULTS)

    if unknown_activities:
        raise ValueError(
            "Unknown activities: " + ", ".join(sorted(unknown_activities))
        )

    for activity, changes in activities.items():
        if not isinstance(changes, dict):
            raise ValueError(f"{activity} settings must be an object.")

        allowed_fields = set(ACTIVITY_DEFAULTS[activity])
        unknown_fields = set(changes) - allowed_fields

        if unknown_fields:
            raise ValueError(
                f"Unsupported {activity} settings: "
                + ", ".join(sorted(unknown_fields))
            )

        target = updated["activities"][activity]

        for field, value in changes.items():
            if field == "enabled":
                if not isinstance(value, bool):
                    raise ValueError(
                        f"{activity}.{field} must be true or false."
                    )

            elif field == "success_chance":
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or not 0 <= value <= 100
                ):
                    raise ValueError(
                        f"{activity} success chance must be from 0 to 100."
                    )

            elif field == "cooldown":
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or not 1 <= value <= MAX_COOLDOWN
                ):
                    raise ValueError(
                        f"{activity} cooldown must be from 1 to "
                        f"{MAX_COOLDOWN} seconds."
                    )

            else:
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or not 0 <= value <= MAX_CREDITS
                ):
                    raise ValueError(
                        f"{activity}.{field} must be a whole number "
                        f"between 0 and {MAX_CREDITS}."
                    )

            target[field] = value

        if "minimum" in target and "maximum" in target:
            if target["minimum"] > target["maximum"]:
                raise ValueError(
                    f"{activity} minimum reward cannot exceed maximum reward."
                )

        if "fine_minimum" in target and "fine_maximum" in target:
            if target["fine_minimum"] > target["fine_maximum"]:
                raise ValueError(
                    "Crime minimum fine cannot exceed maximum fine."
                )

    return updated


def register_economy_settings_routes(app, require_user, bot_owner_id):
    """Register private owner-only economy settings endpoints."""

    async def require_owner(request):
        user_id = require_user(request)

        if not bot_owner_id or str(user_id) != str(bot_owner_id):
            raise web.HTTPForbidden(
                text=json.dumps({
                    "error": "Only the ONYX owner can manage economy settings."
                }),
                content_type="application/json",
            )

        return int(user_id)

    async def get_settings(request):
        await require_owner(request)

        pool = request.app["db"]
        await ensure_economy_settings_tables(pool)

        async with pool.acquire() as conn:
            row = await conn.fetchrow("""
                SELECT settings, updated_by, updated_at
                FROM onyx_economy_owner_settings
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
        actor_id = await require_owner(request)

        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
        except ValueError as exc:
            return web.json_response(
                {"error": str(exc)},
                status=400,
            )
        except Exception:
            return web.json_response(
                {"error": "Invalid JSON request body."},
                status=400,
            )

        pool = request.app["db"]
        await ensure_economy_settings_tables(pool)

        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    row = await conn.fetchrow("""
                        SELECT settings
                        FROM onyx_economy_owner_settings
                        WHERE id = 1
                        FOR UPDATE
                    """)

                    updated = validate_settings(
                        body,
                        row["settings"] if row else {},
                    )

                    await conn.execute("""
                        UPDATE onyx_economy_owner_settings
                        SET settings = $1::jsonb,
                            updated_by = $2,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = 1
                    """, json.dumps(updated), actor_id)

        except ValueError as exc:
            return web.json_response(
                {"error": str(exc)},
                status=400,
            )

        return web.json_response({
            "ok": True,
            "message": "ONYX economy settings saved.",
            "settings": updated,
        })

    app.router.add_get(
        "/api/owner/economy-settings",
        get_settings,
    )

    app.router.add_put(
        "/api/owner/economy-settings",
        update_settings,
    )
