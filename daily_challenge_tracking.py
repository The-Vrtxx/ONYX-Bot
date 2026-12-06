
"""Bot-side Daily Challenge activity tracking helpers."""

from daily_challenges_api import (
    ensure_daily_challenge_progress_tables,
    get_challenge_date,
)
from owner_daily_challenges_api import (
    DEFAULT_SETTINGS,
    ensure_daily_challenge_tables,
    normalize_settings,
)


async def record_daily_command_usage(bot, user_id, command_name):
    """Record one successfully completed command and distinct command use.

    A command counts once toward commands_used every time it completes.
    A command name counts once toward unique_commands per member per day.
    """
    if getattr(bot.db, "backend", None) != "postgres":
        return False

    user_id = int(user_id)
    command_name = str(command_name or "").strip().casefold()

    if user_id <= 0 or not command_name:
        return False

    pool = bot.db.pool

    async with pool.acquire() as conn:
        async with conn.transaction():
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

            if not settings["enabled"]:
                return False

            challenge_date = get_challenge_date(settings)

            await conn.execute("""
                INSERT INTO onyx_daily_challenge_progress (
                    user_id,
                    challenge_date,
                    metric,
                    progress
                )
                VALUES ($1, $2, 'commands_used', 1)
                ON CONFLICT (user_id, challenge_date, metric)
                DO UPDATE SET
                    progress =
                        onyx_daily_challenge_progress.progress + 1,
                    updated_at = CURRENT_TIMESTAMP
            """, user_id, challenge_date)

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
                await conn.execute("""
                    INSERT INTO onyx_daily_challenge_progress (
                        user_id,
                        challenge_date,
                        metric,
                        progress
                    )
                    VALUES ($1, $2, 'unique_commands', 1)
                    ON CONFLICT (user_id, challenge_date, metric)
                    DO UPDATE SET
                        progress =
                            onyx_daily_challenge_progress.progress + 1,
                        updated_at = CURRENT_TIMESTAMP
                """, user_id, challenge_date)

    return True
