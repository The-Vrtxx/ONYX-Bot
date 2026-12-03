
"""Owner-only controls and public status for ONYX global leveling."""

from aiohttp import web


DEFAULT_SETTINGS = {
    "min_xp": 15,
    "max_xp": 25,
    "cooldown_seconds": 60,
    "double_xp_enabled": False,
    "rankup_announcements_enabled": True,

    "voice_enabled": True,
    "voice_xp": 25,
    "voice_interval_minutes": 5,
    "voice_daily_cap": 240,

    "reaction_enabled": True,
    "reaction_xp": 10,
    "reaction_daily_cap": 50,

    "daily_enabled": True,
    "daily_xp": 250,

    "weekly_enabled": True,
    "weekly_xp": 800,

    "arcade_enabled": True,
    "arcade_win_xp": 30,
    "arcade_loss_xp": 15,
    "arcade_push_xp": 0,

    "achievement_enabled": True,
    "achievement_bronze_xp": 100,
    "achievement_silver_xp": 200,
    "achievement_gold_xp": 400,
    "achievement_diamond_xp": 700,
}


NUMERIC_LIMITS = {
    "min_xp": (1, 1000),
    "max_xp": (1, 1000),
    "cooldown_seconds": (5, 86400),

    "voice_xp": (0, 10000),
    "voice_interval_minutes": (1, 60),
    "voice_daily_cap": (0, 1000000),

    "reaction_xp": (0, 10000),
    "reaction_daily_cap": (0, 1000000),

    "daily_xp": (0, 1000000),
    "weekly_xp": (0, 1000000),

    "arcade_win_xp": (0, 1000000),
    "arcade_loss_xp": (0, 1000000),
    "arcade_push_xp": (0, 1000000),

    "achievement_bronze_xp": (0, 1000000),
    "achievement_silver_xp": (0, 1000000),
    "achievement_gold_xp": (0, 1000000),
    "achievement_diamond_xp": (0, 1000000),
}


BOOLEAN_FIELDS = {
    "double_xp_enabled",
    "rankup_announcements_enabled",
    "voice_enabled",
    "reaction_enabled",
    "daily_enabled",
    "weekly_enabled",
    "arcade_enabled",
    "achievement_enabled",
}


async def ensure_leveling_settings_table(conn):
    """Create or safely extend settings without changing progression."""

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_global_level_settings (
            id INTEGER PRIMARY KEY,
            min_xp INTEGER NOT NULL DEFAULT 15,
            max_xp INTEGER NOT NULL DEFAULT 25,
            cooldown_seconds INTEGER NOT NULL DEFAULT 60,
            double_xp_enabled BOOLEAN NOT NULL DEFAULT FALSE,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_by BIGINT
        )
    """)

    columns = {
        "rankup_announcements_enabled": "BOOLEAN NOT NULL DEFAULT TRUE",

        "voice_enabled": "BOOLEAN NOT NULL DEFAULT TRUE",
        "voice_xp": "INTEGER NOT NULL DEFAULT 25",
        "voice_interval_minutes": "INTEGER NOT NULL DEFAULT 5",
        "voice_daily_cap": "INTEGER NOT NULL DEFAULT 240",

        "reaction_enabled": "BOOLEAN NOT NULL DEFAULT TRUE",
        "reaction_xp": "INTEGER NOT NULL DEFAULT 10",
        "reaction_daily_cap": "INTEGER NOT NULL DEFAULT 50",

        "daily_enabled": "BOOLEAN NOT NULL DEFAULT TRUE",
        "daily_xp": "INTEGER NOT NULL DEFAULT 250",

        "weekly_enabled": "BOOLEAN NOT NULL DEFAULT TRUE",
        "weekly_xp": "INTEGER NOT NULL DEFAULT 800",

        "arcade_enabled": "BOOLEAN NOT NULL DEFAULT TRUE",
        "arcade_win_xp": "INTEGER NOT NULL DEFAULT 30",
        "arcade_loss_xp": "INTEGER NOT NULL DEFAULT 15",
        "arcade_push_xp": "INTEGER NOT NULL DEFAULT 0",

        "achievement_enabled": "BOOLEAN NOT NULL DEFAULT TRUE",
        "achievement_bronze_xp": "INTEGER NOT NULL DEFAULT 100",
        "achievement_silver_xp": "INTEGER NOT NULL DEFAULT 200",
        "achievement_gold_xp": "INTEGER NOT NULL DEFAULT 400",
        "achievement_diamond_xp": "INTEGER NOT NULL DEFAULT 700",
    }

    await conn.execute("""
        ALTER TABLE onyx_global_level_settings
        ADD COLUMN IF NOT EXISTS double_xp_enabled
        BOOLEAN NOT NULL DEFAULT FALSE
    """)

    for column, definition in columns.items():
        await conn.execute(
            f"""
            ALTER TABLE onyx_global_level_settings
            ADD COLUMN IF NOT EXISTS {column} {definition}
            """
        )

    await conn.execute("""
        INSERT INTO onyx_global_level_settings (
            id, min_xp, max_xp, cooldown_seconds, double_xp_enabled
        )
        VALUES (1, 15, 25, 60, FALSE)
        ON CONFLICT (id) DO NOTHING
    """)


def serialize_settings(row):
    settings = {}

    for field in DEFAULT_SETTINGS:
        value = row[field]

        if field in BOOLEAN_FIELDS:
            settings[field] = bool(value)
        else:
            settings[field] = int(value)

    settings["updated_at"] = (
        row["updated_at"].isoformat()
        if row["updated_at"] else None
    )

    settings["updated_by"] = (
        str(row["updated_by"])
        if row["updated_by"] is not None else None
    )

    return settings


def register_leveling_routes(app, require_user, bot_owner_id):
    """Register owner-only controls and public read-only status."""

    def require_owner(request):
        user_id = require_user(request)

        if not bot_owner_id or str(user_id) != str(bot_owner_id):
            raise web.HTTPForbidden(
                text='{"error":"Only the ONYX owner can manage global leveling."}',
                content_type="application/json",
            )

        return int(user_id)

    async def read_settings(conn):
        await ensure_leveling_settings_table(conn)

        return await conn.fetchrow("""
            SELECT *
            FROM onyx_global_level_settings
            WHERE id=1
        """)

    async def get_public_settings(request):
        """Public read-only global leveling information."""

        async with request.app["db"].acquire() as conn:
            row = await read_settings(conn)

        settings = serialize_settings(row)

        # Preserve the existing homepage response structure.
        return web.json_response({
            "settings": {
                "min_xp": settings["min_xp"],
                "max_xp": settings["max_xp"],
                "cooldown_seconds": settings["cooldown_seconds"],
                "double_xp_enabled": settings["double_xp_enabled"],
                "multiplier": (
                    2 if settings["double_xp_enabled"] else 1
                ),
                "updated_at": settings["updated_at"],
            }
        })

    async def get_settings(request):
        require_owner(request)

        async with request.app["db"].acquire() as conn:
            row = await read_settings(conn)

        return web.json_response({
            "settings": serialize_settings(row)
        })

    async def update_settings(request):
        owner_id = require_owner(request)

        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"error": "Invalid request body."},
                status=400,
            )

        if not isinstance(body, dict) or not body:
            return web.json_response(
                {"error": "Request body must be a non-empty JSON object."},
                status=400,
            )

        unknown = set(body) - set(DEFAULT_SETTINGS)

        if unknown:
            return web.json_response(
                {
                    "error": (
                        "Unknown settings: "
                        + ", ".join(sorted(unknown))
                    )
                },
                status=400,
            )

        values = {}

        for field, value in body.items():
            if field in BOOLEAN_FIELDS:
                if not isinstance(value, bool):
                    return web.json_response(
                        {"error": f"{field} must be true or false."},
                        status=400,
                    )

                values[field] = value
                continue

            minimum, maximum = NUMERIC_LIMITS[field]

            if isinstance(value, bool) or not isinstance(value, int):
                return web.json_response(
                    {"error": f"{field} must be a whole number."},
                    status=400,
                )

            if not minimum <= value <= maximum:
                return web.json_response(
                    {
                        "error": (
                            f"{field} must be between "
                            f"{minimum} and {maximum}."
                        )
                    },
                    status=400,
                )

            values[field] = value

        # Validate the combined values, including fields not submitted
        # in a partial update.
        async with request.app["db"].acquire() as conn:
            await ensure_leveling_settings_table(conn)

            current = await conn.fetchrow("""
                SELECT *
                FROM onyx_global_level_settings
                WHERE id=1
            """)

            combined = serialize_settings(current)
            combined.update(values)

            if combined["min_xp"] > combined["max_xp"]:
                return web.json_response(
                    {"error": "Minimum XP cannot exceed maximum XP."},
                    status=400,
                )

            assignments = []
            parameters = []

            for field, value in values.items():
                parameters.append(value)
                assignments.append(
                    f"{field}=${len(parameters)}"
                )

            parameters.append(owner_id)

            row = await conn.fetchrow(
                f"""
                UPDATE onyx_global_level_settings
                SET {", ".join(assignments)},
                    updated_at=CURRENT_TIMESTAMP,
                    updated_by=${len(parameters)}
                WHERE id=1
                RETURNING *
                """,
                *parameters,
            )

        return web.json_response({
            "ok": True,
            "message": "Global leveling settings saved.",
            "settings": serialize_settings(row),
        })

    app.router.add_get(
        "/api/public/leveling",
        get_public_settings,
    )

    app.router.add_get(
        "/api/owner/leveling/settings",
        get_settings,
    )

    app.router.add_put(
        "/api/owner/leveling/settings",
        update_settings,
    )
