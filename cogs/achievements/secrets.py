
"""ONYX hidden achievement tracking engine.

Secret achievements are tracked silently in the background.
Members discover their secrets and hints on the ONYX website.
No member-facing secret commands are exposed in Discord.
"""

import logging
import random
import time

from discord.ext import commands

from cogs.achievements.secret_definitions import SECRET_ACHIEVEMENTS

log = logging.getLogger(__name__)

ACHIEVEMENTS_URL = "https://onyxdiscord.com/achievements/"

METRIC_TRIGGERS = {
    "arcade_games": "arcade_games",
    "arcade_unique_games": "arcade_unique_games",
    "arcade_biggest_return": "arcade_biggest_return",
    "arcade_wagered": "arcade_wagered",
    "arcade_comeback_wins": "arcade_comeback_wins",
    "arcade_best_win_streak": "arcade_best_win_streak",
    "arcade_best_payout_multiplier_x100": "arcade_best_payout_multiplier_x100",
    "arcade_unique_won_games": "arcade_unique_won_games",
    "level": "level",
    "prestige": "prestige",
    "messages": "messages",
    "commands": "commands",
    "active_guilds": "active_guilds",
    "active_days": "active_days",
}


async def ensure_secret_tables(db):
    """Create persistent tracking tables without deleting existing data."""

    statements = [
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_secret_categories (
            user_id BIGINT NOT NULL,
            category TEXT NOT NULL,
            PRIMARY KEY (user_id, category)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_secret_hints (
            user_id BIGINT NOT NULL,
            secret_id TEXT NOT NULL,
            hint_level INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, secret_id)
        )
        """,
    ]

    for statement in statements:
        await db.execute(statement)


async def unlock_secret(bot, user, secret_id, guild=None, source="discovery"):
    """Unlock a secret once, award its title, and privately notify the member."""

    definition = SECRET_ACHIEVEMENTS.get(secret_id)

    if not definition or user is None:
        return False

    inserted = await bot.db.fetchone(
        """
        INSERT INTO onyx_achievement_secret_unlocks
            (user_id, secret_id, source)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, secret_id) DO NOTHING
        RETURNING secret_id
        """,
        (int(user.id), secret_id, source),
    )

    if not inserted:
        return False

    title = definition.get("title")

    if title:
        await bot.db.execute(
            """
            INSERT INTO onyx_achievement_titles
                (user_id, title, source_achievement)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, title) DO NOTHING
            """,
            (int(user.id), title, "secret:" + secret_id),
        )

    # Check Achievement #101 immediately after a new secret unlock.
    # This covers the case where this secret is the user's 100th achievement.
    try:
        from cogs.achievements.absolute import evaluate_absolute

        await evaluate_absolute(
            bot,
            user.id,
            member=user,
            source="secret_unlock",
        )
    except Exception:
        log.exception(
            "Could not evaluate Achievement #101 after secret %s "
            "unlocked for user %s",
            secret_id,
            user.id,
        )

    # Reveal the secret's actual details only after it is unlocked.
    secret_name = definition.get("name") or (
        secret_id.replace("_", " ").title()
    )

    secret_description = definition.get("description") or (
        "A hidden discovery has been added to your collection."
    )

    secret_icon = definition.get("icon") or "🕵️"
    secret_title = definition.get("title")

    message = (
        f"{secret_icon} **SECRET ACHIEVEMENT UNLOCKED!**\n\n"
        f"**{secret_name}**\n"
        f"{secret_description}\n"
        "**Category:** Secret Achievement"
    )

    if secret_title:
        message += f"\n• **Title Unlocked:** {secret_title}"

    message += (
        f"\n\nView your secret discoveries:\n{ACHIEVEMENTS_URL}"
    )

    try:
        await user.send(message)
    except Exception:
        log.debug(
            "Could not DM secret unlock to user %s.",
            user.id,
        )

    log.info(
        "Secret achievement %s unlocked for user %s.",
        secret_id,
        user.id,
    )

    return True


async def evaluate_secret_metrics(bot, user, guild=None, source="activity"):
    """Check every metric-based secret against the current global metrics."""

    from cogs.achievements.engine import get_metric

    if user is None:
        return []

    unlocked = []

    for secret_id, definition in SECRET_ACHIEVEMENTS.items():
        trigger = definition.get("trigger")
        metric = METRIC_TRIGGERS.get(trigger)

        if not metric:
            continue

        target = int(definition.get("threshold", 0))

        if target <= 0:
            continue

        current = await get_metric(bot.db, user.id, metric)

        if current >= target:
            if await unlock_secret(
                bot,
                user,
                secret_id,
                guild=guild,
                source=source,
            ):
                unlocked.append(secret_id)

    return unlocked


async def sync_level_progress(
    bot,
    user,
    guild=None,
    source="level_progress",
):
    """
    Synchronize real global level and Prestige values into achievement metrics.

    Both visible progression achievements and hidden progression achievements
    are evaluated after reading the actual global leveling record.
    """

    if user is None:
        return []

    row = await bot.db.fetchone(
        """
        SELECT level, prestige
        FROM onyx_global_levels
        WHERE user_id=?
        """,
        (int(user.id),),
    )

    if row is None:
        return []

    level = int(row["level"] or 0)
    prestige = int(row["prestige"] or 0)

    # record_level updates both metrics and evaluates visible achievements.
    from cogs.achievements.engine import record_level

    await record_level(
        bot,
        user.id,
        level,
        prestige=prestige,
        guild=guild,
        member=user,
    )

    # Hidden progression achievements use the same synchronized values.
    return await evaluate_secret_metrics(
        bot,
        user,
        guild=guild,
        source=source,
    )


async def record_command_category(bot, user, category, guild=None):
    """Track distinct cogs used for The Collector."""

    if not category:
        return []

    category = str(category).strip().casefold()

    if not category:
        return []

    await bot.db.execute(
        """
        INSERT INTO onyx_achievement_secret_categories
            (user_id, category)
        VALUES (?, ?)
        ON CONFLICT(user_id, category) DO NOTHING
        """,
        (int(user.id), category),
    )

    row = await bot.db.fetchone(
        """
        SELECT COUNT(*) AS total
        FROM onyx_achievement_secret_categories
        WHERE user_id=?
        """,
        (int(user.id),),
    )

    if int(row["total"] or 0) >= int(
        SECRET_ACHIEVEMENTS["the_collector"]["threshold"]
    ):
        if await unlock_secret(
            bot,
            user,
            "the_collector",
            guild=guild,
            source="command_categories",
        ):
            return ["the_collector"]

    return []


async def secret_event(
    bot,
    user,
    event,
    guild=None,
    command=None,
    category=None,
):
    """Evaluate command/message discoveries and activity milestones."""

    if user is None or getattr(user, "bot", False):
        return []

    uid = int(user.id)
    now = int(time.time())
    unlocked = []

    row = await bot.db.fetchone(
        """
        SELECT last_activity_at, last_command, repeat_count
        FROM onyx_achievement_secret_state
        WHERE user_id=?
        """,
        (uid,),
    )

    previous = dict(row) if row else {}
    last_activity = int(previous.get("last_activity_at") or 0)

    # Detect a return before updating the last-activity timestamp.
    if last_activity and now - last_activity >= 30 * 86400:
        if await unlock_secret(
            bot,
            user,
            "the_long_game",
            guild=guild,
            source="return_after_absence",
        ):
            unlocked.append("the_long_game")

    await bot.db.execute(
        """
        INSERT INTO onyx_achievement_secret_state
            (user_id, last_activity_at, last_command, repeat_count)
        VALUES (?, ?, NULL, 0)
        ON CONFLICT(user_id) DO UPDATE SET
            last_activity_at=excluded.last_activity_at
        """,
        (uid, now),
    )

    if event == "message":
        if (
            guild
            and guild.member_count is not None
            and guild.member_count <= 10
        ):
            if await unlock_secret(
                bot,
                user,
                "ghost",
                guild=guild,
                source="quiet_message",
            ):
                unlocked.append("ghost")

    elif event == "command" and command:
        command = str(command).strip().casefold()

        repeat_count = (
            int(previous.get("repeat_count") or 0) + 1
            if previous.get("last_command") == command
            else 1
        )

        await bot.db.execute(
            """
            UPDATE onyx_achievement_secret_state
            SET last_command=?, repeat_count=?
            WHERE user_id=?
            """,
            (command, repeat_count, uid),
        )

        if repeat_count >= int(
            SECRET_ACHIEVEMENTS["deja_vu"]["threshold"]
        ):
            if await unlock_secret(
                bot,
                user,
                "deja_vu",
                guild=guild,
                source="repeat_command",
            ):
                unlocked.append("deja_vu")

        # UTC midnight window: 00:00 inclusive through 04:00 exclusive.
        if time.gmtime(now).tm_hour < 4:
            if await unlock_secret(
                bot,
                user,
                "midnight_club",
                guild=guild,
                source="midnight",
            ):
                unlocked.append("midnight_club")

        if category:
            unlocked.extend(
                await record_command_category(
                    bot,
                    user,
                    category,
                    guild=guild,
                )
            )

        # Random discoveries are checked once per completed command.
        random_secrets = (
            ("lucky_break", "random_break"),
            ("the_chosen_one", "random_rare"),
            ("one_in_a_million", "ultra_rare"),
        )

        for secret_id, trigger in random_secrets:
            chance = float(
                SECRET_ACHIEVEMENTS[secret_id].get("chance", 0)
            )

            if chance > 0 and random.random() < chance:
                if await unlock_secret(
                    bot,
                    user,
                    secret_id,
                    guild=guild,
                    source=trigger,
                ):
                    unlocked.append(secret_id)

    # Synchronize visible and hidden progression from the actual level table.
    unlocked.extend(
        await sync_level_progress(
            bot,
            user,
            guild=guild,
            source="level_progress_sync",
        )
    )

    # Evaluate all other metric-based secrets after activity updates.
    unlocked.extend(
        await evaluate_secret_metrics(
            bot,
            user,
            guild=guild,
            source=event,
        )
    )

    return list(dict.fromkeys(unlocked))


class Secrets(commands.Cog):
    """Background-only secret achievement extension."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        await ensure_secret_tables(self.bot.db)


async def setup(bot):
    from cogs.achievements.engine import ensure_tables

    await ensure_tables(bot.db)
    await ensure_secret_tables(bot.db)
    await bot.add_cog(Secrets(bot))
