
"""Portable global achievement storage using ONYX's bot.db abstraction."""

import logging
from datetime import datetime, timezone

from cogs.achievements.definitions import ACHIEVEMENTS


log = logging.getLogger(__name__)

ACHIEVEMENTS_URL = "https://onyxdiscord.com/achievements/"

TIER_XP_SETTINGS = {
    "bronze": "achievement_bronze_xp",
    "silver": "achievement_silver_xp",
    "gold": "achievement_gold_xp",
    "diamond": "achievement_diamond_xp",
}


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


async def ensure_tables(db):
    ddl = [
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_metrics(
            user_id BIGINT NOT NULL,
            metric TEXT NOT NULL,
            value BIGINT NOT NULL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id,metric)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_unlocks(
            user_id BIGINT NOT NULL,
            achievement_id TEXT NOT NULL,
            unlocked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            reward_paid BIGINT NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'automatic',
            PRIMARY KEY(user_id,achievement_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_titles(
            user_id BIGINT NOT NULL,
            title TEXT NOT NULL,
            source_achievement TEXT NOT NULL,
            unlocked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id,title)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_equipped(
            user_id BIGINT PRIMARY KEY,
            title TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_seen_commands(
            user_id BIGINT NOT NULL,
            command_name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'other',
            PRIMARY KEY(user_id,command_name)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_seen_guilds(
            user_id BIGINT NOT NULL,
            guild_id BIGINT NOT NULL,
            PRIMARY KEY(user_id,guild_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_seen_days(
            user_id BIGINT NOT NULL,
            active_day TEXT NOT NULL,
            PRIMARY KEY(user_id,active_day)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_secret_unlocks(
            user_id BIGINT NOT NULL,
            secret_id TEXT NOT NULL,
            unlocked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            source TEXT NOT NULL DEFAULT 'discovery',
            PRIMARY KEY(user_id,secret_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_secret_state(
            user_id BIGINT PRIMARY KEY,
            last_activity_at BIGINT,
            last_command TEXT,
            repeat_count INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_arcade_games(
            user_id BIGINT NOT NULL,
            game TEXT NOT NULL,
            won INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(user_id,game)
        )
        """,
    ]

    for sql in ddl:
        await db.execute(sql)


async def get_metric(db, uid, key):
    row = await db.fetchone(
        """
        SELECT value
        FROM onyx_achievement_metrics
        WHERE user_id=? AND metric=?
        """,
        (int(uid), key),
    )
    return int(row["value"]) if row else 0


async def set_metric(db, uid, key, value):
    await db.execute(
        """
        INSERT INTO onyx_achievement_metrics
            (user_id, metric, value, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, metric)
        DO UPDATE SET
            value=excluded.value,
            updated_at=CURRENT_TIMESTAMP
        """,
        (int(uid), key, int(value)),
    )


async def add_metric(db, uid, key, amount=1):
    """Atomically increment a metric without losing concurrent updates."""
    await db.execute(
        """
        INSERT INTO onyx_achievement_metrics
            (user_id, metric, value, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id, metric)
        DO UPDATE SET
            value=onyx_achievement_metrics.value + excluded.value,
            updated_at=CURRENT_TIMESTAMP
        """,
        (int(uid), key, int(amount)),
    )


async def get_unlocks(db, uid):
    return await db.fetchall(
        """
        SELECT achievement_id, unlocked_at, reward_paid, source
        FROM onyx_achievement_unlocks
        WHERE user_id=?
        ORDER BY unlocked_at DESC
        """,
        (int(uid),),
    )


async def get_titles(db, uid):
    rows = await db.fetchall(
        """
        SELECT title
        FROM onyx_achievement_titles
        WHERE user_id=?
        ORDER BY unlocked_at
        """,
        (int(uid),),
    )
    return [row["title"] for row in rows]


async def get_equipped_title(db, uid):
    row = await db.fetchone(
        """
        SELECT title
        FROM onyx_achievement_equipped
        WHERE user_id=?
        """,
        (int(uid),),
    )
    return row["title"] if row else None


async def _award_achievement_xp(bot, uid, achievement_id, definition):
    """Attempt an idempotent XP reward for an achievement."""
    try:
        levels = bot.get_cog("Levels")
        xp_rewards = bot.get_cog("XPRewards")

        if levels is None or xp_rewards is None:
            return

        settings = await levels.get_leveling_settings()

        if not settings.get("achievement_enabled", True):
            return

        tier = str(definition.get("tier", "Bronze")).casefold()
        setting_key = TIER_XP_SETTINGS.get(
            tier,
            "achievement_bronze_xp",
        )

        amount = int(settings.get(setting_key, 0) or 0)

        if amount <= 0:
            return

        await xp_rewards.award_activity(
            user_id=int(uid),
            reward_key="achievement_unlock",
            base_amount=amount,
            event_key=f"achievement:{int(uid)}:{achievement_id}",
        )

    except Exception:
        log.exception(
            "Could not award achievement XP for user %s, achievement %s",
            uid,
            achievement_id,
        )


async def _award_achievement_credits(
    db,
    uid,
    achievement_id,
    definition,
    reward_paid,
):
    """Pay or recover a credit reward using its unique transaction reference."""
    reward = int(definition.get("reward", 0) or 0)

    if reward <= 0 or reward_paid >= reward:
        return

    if (
        getattr(db, "backend", None) != "postgres"
        or not getattr(db, "pool", None)
    ):
        log.warning(
            "Achievement %s for user %s has a credit reward of %s, "
            "but the active database does not support the ONYX Credits "
            "payout connection. The reward remains pending.",
            achievement_id,
            uid,
            reward,
        )
        return

    try:
        from currency_system import grant_credits

        async with db.pool.acquire() as conn:
            async with conn.transaction():
                result = await grant_credits(
                    conn,
                    int(uid),
                    reward,
                    source="achievement_reward",
                    description=(
                        f"ONYX Achievement: {definition['name']}"
                    ),
                    reference_id=f"achievement:{achievement_id}",
                )

                if result.get("ok") or result.get("duplicate"):
                    await conn.execute(
                        """
                        UPDATE onyx_achievement_unlocks
                        SET reward_paid=$1
                        WHERE user_id=$2 AND achievement_id=$3
                        """,
                        reward,
                        int(uid),
                        achievement_id,
                    )
                else:
                    log.error(
                        "Achievement credit payout returned an unexpected "
                        "result for user %s, achievement %s: %s",
                        uid,
                        achievement_id,
                        result,
                    )

    except Exception:
        log.exception(
            "Could not award achievement credits for user %s, achievement %s",
            uid,
            achievement_id,
        )


async def _ensure_achievement_title(db, uid, achievement_id, definition):
    """Restore a missing title record for an unlocked achievement."""
    title = definition.get("title")

    if not title:
        return

    try:
        await db.execute(
            """
            INSERT INTO onyx_achievement_titles
                (user_id, title, source_achievement)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, title) DO NOTHING
            """,
            (int(uid), title, achievement_id),
        )
    except Exception:
        log.exception(
            "Could not ensure title for user %s, achievement %s",
            uid,
            achievement_id,
        )


async def evaluate(bot, uid, guild=None, member=None, source="automatic"):
    """
    Evaluate visible achievements and recover pending rewards.

    Existing unlocks are deliberately checked again for incomplete rewards.
    Unlock notifications are sent only when a new unlock is recorded.
    """
    db = bot.db
    uid = int(uid)

    existing_rows = await get_unlocks(db, uid)
    existing = {
        row["achievement_id"]: row
        for row in existing_rows
    }

    new = []

    for achievement_id, definition in ACHIEVEMENTS.items():
        unlock_row = existing.get(achievement_id)

        if unlock_row is None:
            primary_value = await get_metric(
                db,
                uid,
                definition["metric"],
            )

            if primary_value < int(definition["target"]):
                continue

            extra_metric = definition.get("extra_metric")

            if extra_metric:
                extra_value = await get_metric(
                    db,
                    uid,
                    extra_metric,
                )

                if extra_value < int(
                    definition.get("extra_target", 0)
                ):
                    continue

            inserted = await db.fetchone(
                """
                INSERT INTO onyx_achievement_unlocks
                    (user_id, achievement_id, reward_paid, source)
                VALUES (?, ?, 0, ?)
                ON CONFLICT(user_id, achievement_id) DO NOTHING
                RETURNING achievement_id
                """,
                (uid, achievement_id, source),
            )

            if not inserted:
                unlock_row = await db.fetchone(
                    """
                    SELECT achievement_id, unlocked_at, reward_paid, source
                    FROM onyx_achievement_unlocks
                    WHERE user_id=? AND achievement_id=?
                    """,
                    (uid, achievement_id),
                )

                if not unlock_row:
                    continue
            else:
                unlock_row = {
                    "achievement_id": achievement_id,
                    "reward_paid": 0,
                    "source": source,
                }
                new.append((achievement_id, definition))

        await _award_achievement_xp(
            bot,
            uid,
            achievement_id,
            definition,
        )

        await _award_achievement_credits(
            db,
            uid,
            achievement_id,
            definition,
            int(unlock_row.get("reward_paid", 0) or 0),
        )

        await _ensure_achievement_title(
            db,
            uid,
            achievement_id,
            definition,
        )

    if new:
        await notify(bot, uid, member, new)

    # Evaluate special achievement #101 after regular achievements.
    try:
        from cogs.achievements.absolute import evaluate_absolute

        await evaluate_absolute(
            bot,
            uid,
            member=member,
            source=source,
        )
    except Exception:
        log.exception(
            "Could not evaluate Achievement #101 for user %s",
            uid,
        )

    return new


async def notify(bot, uid, member, new):
    """DM exact details for newly unlocked achievements."""

    if member is None:
        try:
            member = bot.get_user(int(uid))
            if member is None:
                member = await bot.fetch_user(int(uid))
        except Exception:
            log.warning(
                "Could not find user %s for achievement DM.",
                uid,
            )
            return

    levels = bot.get_cog("Levels")
    xp_rewards = bot.get_cog("XPRewards")
    xp_settings = {}

    if levels is not None and xp_rewards is not None:
        try:
            xp_settings = await levels.get_leveling_settings() or {}
        except Exception:
            log.exception(
                "Could not load achievement XP settings for user %s.",
                uid,
            )

    messages = ["🏆 **ONYX ACHIEVEMENT UNLOCKED!**"]

    for achievement_id, definition in new:
        name = definition.get("name") or achievement_id
        description = definition.get("description") or (
            "A new achievement has been added to your collection."
        )
        category = str(
            definition.get("category") or "Achievement"
        ).replace("_", " ").title()

        tier = str(
            definition.get("tier") or "Bronze"
        ).title()

        messages.append(
            f"\n🏆 **{name}**\n"
            f"{description}\n"
            f"**Category:** {category}\n"
            f"**Tier:** {tier}"
        )

        tier_key = TIER_XP_SETTINGS.get(
            tier.casefold(),
            "achievement_bronze_xp",
        )

        base_xp = int(
            xp_settings.get(tier_key, 0) or 0
        )

        if (
            xp_settings.get("achievement_enabled", True)
            and base_xp > 0
        ):
            messages.append(
                f"• **XP Reward:** {base_xp:,} base XP"
            )

        credits = int(
            definition.get("reward", 0) or 0
        )

        if credits > 0:
            messages.append(
                f"• **ONYX Credits:** {credits:,}"
            )

        title = definition.get("title")

        if title:
            messages.append(
                f"• **Title Unlocked:** {title}"
            )

    messages.append(
        f"\nView your achievements and progress:\n{ACHIEVEMENTS_URL}"
    )

    try:
        await member.send("\n".join(messages))
    except Exception:
        log.warning(
            "Could not DM achievement details to user %s.",
            uid,
        )


async def record_command(bot, ctx):
    uid = ctx.author.id
    db = bot.db

    await add_metric(db, uid, "commands")

    command_name = ctx.command.qualified_name.casefold()
    category = (ctx.command.cog_name or "other").casefold()

    await db.execute(
        """
        INSERT INTO onyx_achievement_seen_commands
            (user_id, command_name, category)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id,command_name) DO NOTHING
        """,
        (uid, command_name, category),
    )

    if ctx.guild:
        await db.execute(
            """
            INSERT INTO onyx_achievement_seen_guilds
                (user_id, guild_id)
            VALUES (?, ?)
            ON CONFLICT(user_id,guild_id) DO NOTHING
            """,
            (uid, ctx.guild.id),
        )

    await db.execute(
        """
        INSERT INTO onyx_achievement_seen_days
            (user_id, active_day)
        VALUES (?, ?)
        ON CONFLICT(user_id,active_day) DO NOTHING
        """,
        (uid, utc_day()),
    )

    metrics = [
        (
            "unique_commands",
            """
            SELECT COUNT(*) AS n
            FROM onyx_achievement_seen_commands
            WHERE user_id=?
            """,
        ),
        (
            "unique_utility_commands",
            """
            SELECT COUNT(*) AS n
            FROM onyx_achievement_seen_commands
            WHERE user_id=? AND category IN ('utility','fun')
            """,
        ),
        (
            "active_guilds",
            """
            SELECT COUNT(*) AS n
            FROM onyx_achievement_seen_guilds
            WHERE user_id=?
            """,
        ),
        (
            "active_days",
            """
            SELECT COUNT(*) AS n
            FROM onyx_achievement_seen_days
            WHERE user_id=?
            """,
        ),
    ]

    for metric, sql in metrics:
        row = await db.fetchone(sql, (uid,))
        await set_metric(db, uid, metric, row["n"])

    await evaluate(
        bot,
        uid,
        guild=ctx.guild,
        member=ctx.author,
    )


async def record_message(bot, message):
    uid = message.author.id
    db = bot.db

    await add_metric(db, uid, "messages")

    await db.execute(
        """
        INSERT INTO onyx_achievement_seen_guilds
            (user_id, guild_id)
        VALUES (?, ?)
        ON CONFLICT(user_id,guild_id) DO NOTHING
        """,
        (uid, message.guild.id),
    )

    await db.execute(
        """
        INSERT INTO onyx_achievement_seen_days
            (user_id, active_day)
        VALUES (?, ?)
        ON CONFLICT(user_id,active_day) DO NOTHING
        """,
        (uid, utc_day()),
    )

    metrics = [
        (
            "active_guilds",
            """
            SELECT COUNT(*) AS n
            FROM onyx_achievement_seen_guilds
            WHERE user_id=?
            """,
        ),
        (
            "active_days",
            """
            SELECT COUNT(*) AS n
            FROM onyx_achievement_seen_days
            WHERE user_id=?
            """,
        ),
    ]

    for metric, sql in metrics:
        row = await db.fetchone(sql, (uid,))
        await set_metric(db, uid, metric, row["n"])

    await evaluate(
        bot,
        uid,
        guild=message.guild,
        member=message.author,
    )


async def record_level(
    bot,
    user_id,
    level,
    prestige=0,
    guild=None,
    member=None,
):
    await set_metric(bot.db, user_id, "level", level)
    await set_metric(bot.db, user_id, "prestige", prestige)

    await evaluate(
        bot,
        user_id,
        guild=guild,
        member=member,
    )
