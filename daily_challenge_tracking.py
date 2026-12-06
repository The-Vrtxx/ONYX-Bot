
"""Bot-side Daily Challenge activity tracking helpers."""

import logging

from daily_challenges_api import (
    ensure_daily_challenge_progress_tables,
    get_challenge_date,
)
from owner_daily_challenges_api import (
    DEFAULT_SETTINGS,
    ensure_daily_challenge_tables,
    normalize_settings,
)

log = logging.getLogger(__name__)


ACTIVITY_METRICS = {
    "fish": "fish_success",
    "hunt": "hunt_success",
    "search": "search_success",
}


async def get_daily_challenge_settings(conn):
    """Load current Daily Challenge settings and reset date."""
    await ensure_daily_challenge_tables(conn)
    await ensure_daily_challenge_progress_tables(conn)

    settings_row = await conn.fetchrow("""
        SELECT settings
        FROM onyx_daily_challenge_settings
        WHERE id = 1
    """)

    settings = normalize_settings(
        settings_row["settings"]
        if settings_row else DEFAULT_SETTINGS
    )

    return settings, get_challenge_date(settings)


async def increment_daily_metric(
    conn,
    user_id,
    challenge_date,
    metric,
    amount=1,
):
    """Increment one member's daily challenge metric."""
    await conn.execute("""
        INSERT INTO onyx_daily_challenge_progress (
            user_id,
            challenge_date,
            metric,
            progress
        )
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (user_id, challenge_date, metric)
        DO UPDATE SET
            progress =
                onyx_daily_challenge_progress.progress
                + EXCLUDED.progress,
            updated_at = CURRENT_TIMESTAMP
    """, user_id, challenge_date, metric, amount)


async def record_daily_command_usage(bot, user_id, command_name):
    """Record successful command use and distinct command use."""
    if getattr(bot.db, "backend", None) != "postgres":
        return False

    user_id = int(user_id)
    command_name = str(command_name or "").strip().casefold()

    if user_id <= 0 or not command_name:
        return False

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            settings, challenge_date = (
                await get_daily_challenge_settings(conn)
            )

            if not settings["enabled"]:
                return False

            await increment_daily_metric(
                conn,
                user_id,
                challenge_date,
                "commands_used",
            )

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS onyx_daily_challenge_commands (
                    user_id BIGINT NOT NULL,
                    challenge_date DATE NOT NULL,
                    command_name TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (
                        user_id,
                        challenge_date,
                        command_name
                    )
                )
            """)

            inserted = await conn.fetchval("""
                INSERT INTO onyx_daily_challenge_commands (
                    user_id,
                    challenge_date,
                    command_name
                )
                VALUES ($1, $2, $3)
                ON CONFLICT (
                    user_id,
                    challenge_date,
                    command_name
                ) DO NOTHING
                RETURNING command_name
            """, user_id, challenge_date, command_name)

            if inserted:
                await increment_daily_metric(
                    conn,
                    user_id,
                    challenge_date,
                    "unique_commands",
                )

    return True


async def record_daily_activity_success(bot, user_id, activity):
    """Record a successful fish, hunt, or search activity."""
    if getattr(bot.db, "backend", None) != "postgres":
        return False

    user_id = int(user_id)
    activity = str(activity or "").strip().casefold()

    if user_id <= 0:
        return False

    metric = ACTIVITY_METRICS.get(activity)

    if not metric:
        log.warning(
            "Unknown Daily Challenge activity: %s",
            activity,
        )
        return False

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            settings, challenge_date = (
                await get_daily_challenge_settings(conn)
            )

            if not settings["enabled"]:
                return False

            await increment_daily_metric(
                conn,
                user_id,
                challenge_date,
                metric,
            )

    return True


async def record_daily_arcade_result(
    bot,
    user_id,
    outcome,
):
    """Record one newly settled arcade round and any win."""
    if getattr(bot.db, "backend", None) != "postgres":
        return False

    user_id = int(user_id)
    outcome = str(outcome or "").strip().casefold()

    if user_id <= 0:
        return False

    if outcome not in {"win", "loss", "push", "challenge"}:
        return False

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            settings, challenge_date = (
                await get_daily_challenge_settings(conn)
            )

            if not settings["enabled"]:
                return False

            await increment_daily_metric(
                conn,
                user_id,
                challenge_date,
                "arcade_games",
            )

            if outcome == "win":
                await increment_daily_metric(
                    conn,
                    user_id,
                    challenge_date,
                    "arcade_wins",
                )

    return True


async def record_daily_message(bot, user_id):
    """Record one human member message toward daily challenges."""
    if getattr(bot.db, "backend", None) != "postgres":
        return False

    user_id = int(user_id)

    if user_id <= 0:
        return False

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            settings, challenge_date = (
                await get_daily_challenge_settings(conn)
            )

            if not settings["enabled"]:
                return False

            await increment_daily_metric(
                conn,
                user_id,
                challenge_date,
                "messages_sent",
            )

    return True


async def record_daily_xp_earned(bot, user_id, amount):
    """Record the actual amount of XP successfully awarded."""
    if getattr(bot.db, "backend", None) != "postgres":
        return False

    user_id = int(user_id)
    amount = int(amount)

    if user_id <= 0 or amount <= 0:
        return False

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            settings, challenge_date = (
                await get_daily_challenge_settings(conn)
            )

            if not settings["enabled"]:
                return False

            await increment_daily_metric(
                conn,
                user_id,
                challenge_date,
                "xp_earned",
                amount,
            )

    return True
