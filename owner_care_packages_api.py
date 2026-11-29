
"""Owner-only API for ONYX care packages and per-server schedules."""

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiohttp import web


DEFAULT_MINIMUM = 100
DEFAULT_MAXIMUM = 500
DEFAULT_INTERVAL = 60
MAX_CREDITS = 2_000_000_000

ALLOWED_INTERVALS = [15, 30, 60, 120, 360, 720, 1440]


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
            schedule_mode TEXT NOT NULL DEFAULT 'interval',
            interval_minutes INTEGER NOT NULL DEFAULT 60,
            daily_times TEXT[] NOT NULL DEFAULT ARRAY['12:00'],
            timezone TEXT NOT NULL DEFAULT 'America/New_York',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, channel_id)
        )
    """)

    # Migrate existing installations without deleting destinations.
    await conn.execute("""
        ALTER TABLE onyx_economy_care_channels
        ADD COLUMN IF NOT EXISTS schedule_mode TEXT
            NOT NULL DEFAULT 'interval'
    """)

    await conn.execute("""
        ALTER TABLE onyx_economy_care_channels
        ADD COLUMN IF NOT EXISTS interval_minutes INTEGER
            NOT NULL DEFAULT 60
    """)

    await conn.execute("""
        ALTER TABLE onyx_economy_care_channels
        ADD COLUMN IF NOT EXISTS daily_times TEXT[]
            NOT NULL DEFAULT ARRAY['12:00']
    """)

    await conn.execute("""
        ALTER TABLE onyx_economy_care_channels
        ADD COLUMN IF NOT EXISTS timezone TEXT
            NOT NULL DEFAULT 'America/New_York'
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


def validate_schedule(body):
    mode = body.get("schedule_mode", "interval")

    if mode not in ("interval", "daily"):
        raise ValueError("Schedule mode must be interval or daily.")

    interval = body.get("interval_minutes", DEFAULT_INTERVAL)

    if (
        isinstance(interval, bool)
        or not isinstance(interval, int)
        or interval not in ALLOWED_INTERVALS
    ):
        raise ValueError(
            "Choose a valid interval: 15, 30, 60, 120, 360, 720, or 1440 minutes."
        )

    times = body.get("daily_times", ["12:00"])

    if not isinstance(times, list) or not times:
        raise ValueError("Add at least one daily drop time.")

    if len(times) > 24:
        raise ValueError("You can configure up to 24 daily drop times.")

    normalized_times = []

    for value in times:
        if not isinstance(value, str) or not re.fullmatch(
            r"(?:[01]\d|2[0-3]):[0-5]\d", value
        ):
            raise ValueError("Daily times must use 24-hour HH:MM format.")

        if value not in normalized_times:
            normalized_times.append(value)

    timezone_name = body.get("timezone", "America/New_York")

    if not isinstance(timezone_name, str) or len(timezone_name) > 64:
        raise ValueError("Enter a valid time zone.")

    try:
        ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("That time zone is not recognized.")

    return mode, interval, sorted(normalized_times), timezone_name


def calculate_next_care_drop(mode, interval, times, timezone_name):
    """
    Calculate the next scheduled drop.

    Interval mode:
        Runs after the selected number of minutes.

    Daily mode:
        Runs at the next configured local time in the selected timezone.
    """

    now_utc = datetime.now(timezone.utc)

    if mode == "interval":
        return now_utc + timedelta(minutes=interval)

    local_zone = ZoneInfo(timezone_name)
    local_now = now_utc.astimezone(local_zone)

    upcoming_times = []

    # Check today and the next two days.
    for day_offset in range(3):
        target_date = local_now.date() + timedelta(days=day_offset)

        for time_string in times:
            hour, minute = map(int, time_string.split(":"))

            candidate = datetime(
                target_date.year,
                target_date.month,
                target_date.day,
                hour,
                minute,
                tzinfo=local_zone
            )

            if candidate > local_now:
                upcoming_times.append(candidate)

    if not upcoming_times:
        raise ValueError("Could not calculate the next daily drop time.")

    next_local = min(upcoming_times)

    return next_local.astimezone(timezone.utc)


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
                       next_drop_at, schedule_mode,
                       interval_minutes, daily_times,
                       timezone, updated_at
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
                    "schedule_mode": row["schedule_mode"],
                    "interval_minutes": int(row["interval_minutes"]),
                    "daily_times": list(row["daily_times"] or []),
                    "timezone": row["timezone"],
                    "updated_at": (
                        row["updated_at"].isoformat()
                        if row["updated_at"] else None
                    )
                }
                for row in channels
            ],
            "allowed_intervals": ALLOWED_INTERVALS
        })

    async def update_settings(request):
        actor_id = await require_owner(request)

        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"error": "Invalid JSON body."}, status=400
            )

        if not isinstance(body, dict):
            return web.json_response(
                {"error": "Expected a JSON object."}, status=400
            )

        allowed = {"enabled", "minimum", "maximum"}

        if set(body) - allowed or not body:
            return web.json_response(
                {"error": "Unsupported or missing care-package setting."},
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
                                    f"{key} must be between 1 "
                                    f"and {MAX_CREDITS:,}."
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
                raise ValueError("IDs must be positive.")

        except (TypeError, ValueError):
            return web.json_response(
                {
                    "error": (
                        "Provide valid numeric server and channel IDs."
                    )
                },
                status=400
            )
        except Exception:
            return web.json_response(
                {"error": "Invalid JSON body."}, status=400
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

            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")

            guild_id = int(request.match_info["guild_id"])
            channel_id = int(request.match_info["channel_id"])

            allowed = {
                "enabled",
                "schedule_mode",
                "interval_minutes",
                "daily_times",
                "timezone"
            }

            if set(body) - allowed or not body:
                raise ValueError("Unsupported or missing channel setting.")

            mode, interval, times, timezone_name = validate_schedule(body)

            enabled = body.get("enabled")

            if enabled is not None and not isinstance(enabled, bool):
                raise ValueError("enabled must be true or false.")

            next_drop_at = calculate_next_care_drop(
                mode,
                interval,
                times,
                timezone_name
            )

        except (TypeError, ValueError) as error:
            return web.json_response(
                {"error": str(error)},
                status=400
            )

        async with request.app["db"].acquire() as conn:
            async with conn.transaction():
                await ensure_care_package_tables(conn)

                current = await conn.fetchrow("""
                    SELECT enabled
                    FROM onyx_economy_care_channels
                    WHERE guild_id = $1 AND channel_id = $2
                    FOR UPDATE
                """, guild_id, channel_id)

                if not current:
                    return web.json_response(
                        {"error": "Care-package destination not found."},
                        status=404
                    )

                new_enabled = (
                    current["enabled"] if enabled is None else enabled
                )

                await conn.execute("""
                    UPDATE onyx_economy_care_channels
                    SET enabled = $1,
                        schedule_mode = $2,
                        interval_minutes = $3,
                        daily_times = $4,
                        timezone = $5,
                        next_drop_at = $6,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE guild_id = $7 AND channel_id = $8
                """,
                    new_enabled,
                    mode,
                    interval,
                    times,
                    timezone_name,
                    next_drop_at,
                    guild_id,
                    channel_id,
                )

        return web.json_response({
            "ok": True,
            "enabled": new_enabled,
            "schedule_mode": mode,
            "interval_minutes": interval,
            "daily_times": times,
            "timezone": timezone_name,
            "next_drop_at": next_drop_at.isoformat()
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
