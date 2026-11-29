
"""Owner-only API for ONYX hourly care packages."""

from aiohttp import web


DEFAULT_MINIMUM = 100
DEFAULT_MAXIMUM = 500
MAX_CREDITS = 2_000_000_000


async def ensure_care_package_tables(conn):
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_economy_care_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            enabled BOOLEAN NOT NULL DEFAULT FALSE,
            minimum BIGINT NOT NULL DEFAULT 100,
            maximum BIGINT NOT NULL DEFAULT 500,
            updated_by BIGINT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await conn.execute("""
        INSERT INTO onyx_economy_care_settings (id)
        VALUES (1)
        ON CONFLICT (id) DO NOTHING
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_economy_care_channels (
            guild_id BIGINT NOT NULL,
            channel_id BIGINT NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            next_drop_at TIMESTAMPTZ NOT NULL
                DEFAULT (CURRENT_TIMESTAMP + INTERVAL '60 minutes'),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, channel_id)
        )
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_economy_care_packages (
            package_id TEXT PRIMARY KEY,
            guild_id BIGINT NOT NULL,
            channel_id BIGINT NOT NULL,
            message_id BIGINT,
            amount BIGINT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            winner_id BIGINT,
            expires_at TIMESTAMPTZ NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)


def register_care_package_routes(app, require_owner):
    """Register owner-only care-package configuration routes."""

    async def get_settings(request):
        await require_owner(request)

        async with request.app["db"].acquire() as conn:
            await ensure_care_package_tables(conn)

            settings = await conn.fetchrow("""
                SELECT enabled, minimum, maximum,
                       updated_by, updated_at
                FROM onyx_economy_care_settings
                WHERE id = 1
            """)

            channels = await conn.fetch("""
                SELECT guild_id, channel_id, enabled,
                       next_drop_at, updated_at
                FROM onyx_economy_care_channels
                ORDER BY guild_id, channel_id
            """)

        return web.json_response({
            "settings": {
                "enabled": bool(settings["enabled"]),
                "minimum": int(settings["minimum"]),
                "maximum": int(settings["maximum"]),
                "updated_by": (
                    str(settings["updated_by"])
                    if settings["updated_by"] is not None else None
                ),
                "updated_at": (
                    settings["updated_at"].isoformat()
                    if settings["updated_at"] else None
                )
            },
            "channels": [
                {
                    "guild_id": str(row["guild_id"]),
                    "channel_id": str(row["channel_id"]),
                    "enabled": bool(row["enabled"]),
                    "next_drop_at": (
                        row["next_drop_at"].isoformat()
                        if row["next_drop_at"] else None
                    ),
                    "updated_at": (
                        row["updated_at"].isoformat()
                        if row["updated_at"] else None
                    )
                }
                for row in channels
            ]
        })

    async def update_settings(request):
        actor_id = await require_owner(request)

        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"error": "Invalid JSON body."},
                status=400
            )

        if not isinstance(body, dict):
            return web.json_response(
                {"error": "Expected a JSON object."},
                status=400
            )

        allowed = {"enabled", "minimum", "maximum"}

        if set(body) - allowed:
            return web.json_response(
                {"error": "Unsupported care-package setting."},
                status=400
            )

        if not body:
            return web.json_response(
                {"error": "No settings were supplied."},
                status=400
            )

        async with request.app["db"].acquire() as conn:
            async with conn.transaction():
                await ensure_care_package_tables(conn)

                current = await conn.fetchrow("""
                    SELECT enabled, minimum, maximum
                    FROM onyx_economy_care_settings
                    WHERE id = 1
                    FOR UPDATE
                """)

                enabled = current["enabled"]
                minimum = int(current["minimum"])
                maximum = int(current["maximum"])

                if "enabled" in body:
                    if not isinstance(body["enabled"], bool):
                        return web.json_response(
                            {"error": "enabled must be true or false."},
                            status=400
                        )

                    enabled = body["enabled"]

                for key in ("minimum", "maximum"):
                    if key not in body:
                        continue

                    value = body[key]

                    if (
                        isinstance(value, bool)
                        or not isinstance(value, int)
                        or not 1 <= value <= MAX_CREDITS
                    ):
                        return web.json_response(
                            {
                                "error": (
                                    f"{key} must be a whole number "
                                    f"between 1 and {MAX_CREDITS:,}."
                                )
                            },
                            status=400
                        )

                    if key == "minimum":
                        minimum = value
                    else:
                        maximum = value

                if minimum > maximum:
                    return web.json_response(
                        {
                            "error": (
                                "Minimum reward cannot exceed "
                                "maximum reward."
                            )
                        },
                        status=400
                    )

                await conn.execute("""
                    UPDATE onyx_economy_care_settings
                    SET enabled = $1,
                        minimum = $2,
                        maximum = $3,
                        updated_by = $4,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = 1
                """, enabled, minimum, maximum, actor_id)

        return web.json_response({
            "ok": True,
            "settings": {
                "enabled": enabled,
                "minimum": minimum,
                "maximum": maximum
            }
        })

    async def add_channel(request):
        await require_owner(request)

        try:
            body = await request.json()

            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")

            guild_id = int(body.get("guild_id"))
            channel_id = int(body.get("channel_id"))

            if guild_id <= 0 or channel_id <= 0:
                raise ValueError("Server and channel IDs must be positive.")

        except (TypeError, ValueError):
            return web.json_response(
                {
                    "error": (
                        "Provide valid numeric guild_id and channel_id values."
                    )
                },
                status=400
            )
        except Exception:
            return web.json_response(
                {"error": "Invalid JSON body."},
                status=400
            )

        async with request.app["db"].acquire() as conn:
            async with conn.transaction():
                await ensure_care_package_tables(conn)

                await conn.execute("""
                    INSERT INTO onyx_economy_care_channels (
                        guild_id, channel_id, enabled, next_drop_at
                    )
                    VALUES (
                        $1, $2, TRUE,
                        CURRENT_TIMESTAMP + INTERVAL '60 minutes'
                    )
                    ON CONFLICT (guild_id, channel_id)
                    DO UPDATE SET
                        enabled = TRUE,
                        next_drop_at = CASE
                            WHEN onyx_economy_care_channels.enabled = FALSE
                            THEN CURRENT_TIMESTAMP + INTERVAL '60 minutes'
                            ELSE onyx_economy_care_channels.next_drop_at
                        END,
                        updated_at = CURRENT_TIMESTAMP
                """, guild_id, channel_id)

        return web.json_response({
            "ok": True,
            "message": "Care-package destination saved.",
            "guild_id": str(guild_id),
            "channel_id": str(channel_id)
        })

    async def update_channel(request):
        await require_owner(request)

        try:
            body = await request.json()
            enabled = body.get("enabled")

            if not isinstance(enabled, bool):
                raise ValueError("enabled must be true or false.")

            guild_id = int(request.match_info["guild_id"])
            channel_id = int(request.match_info["channel_id"])

        except (TypeError, ValueError):
            return web.json_response(
                {"error": "Invalid channel settings."},
                status=400
            )

        async with request.app["db"].acquire() as conn:
            await ensure_care_package_tables(conn)

            result = await conn.execute("""
                UPDATE onyx_economy_care_channels
                SET enabled = $1,
                    next_drop_at = CASE
                        WHEN $1 = TRUE AND enabled = FALSE
                        THEN CURRENT_TIMESTAMP + INTERVAL '60 minutes'
                        ELSE next_drop_at
                    END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = $2 AND channel_id = $3
            """, enabled, guild_id, channel_id)

        if result.endswith("0"):
            return web.json_response(
                {"error": "Care-package destination not found."},
                status=404
            )

        return web.json_response({
            "ok": True,
            "enabled": enabled
        })

    async def remove_channel(request):
        await require_owner(request)

        try:
            guild_id = int(request.match_info["guild_id"])
            channel_id = int(request.match_info["channel_id"])
        except (TypeError, ValueError):
            return web.json_response(
                {"error": "Invalid server or channel ID."},
                status=400
            )

        async with request.app["db"].acquire() as conn:
            await ensure_care_package_tables(conn)

            result = await conn.execute("""
                DELETE FROM onyx_economy_care_channels
                WHERE guild_id = $1 AND channel_id = $2
            """, guild_id, channel_id)

        if result.endswith("0"):
            return web.json_response(
                {"error": "Care-package destination not found."},
                status=404
            )

        return web.json_response({"ok": True})

    app.router.add_get(
        "/api/owner/care-packages",
        get_settings
    )

    app.router.add_patch(
        "/api/owner/care-packages/settings",
        update_settings
    )

    app.router.add_post(
        "/api/owner/care-packages/channels",
        add_channel
    )

    app.router.add_patch(
        "/api/owner/care-packages/channels/{guild_id}/{channel_id}",
        update_channel
    )

    app.router.add_delete(
        "/api/owner/care-packages/channels/{guild_id}/{channel_id}",
        remove_channel
    )
