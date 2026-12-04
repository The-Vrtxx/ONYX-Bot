
"""ONYX Achievement #101: The Absolute.

Unlocks only after all 75 current regular achievements and all 25
current secret achievements have been earned.
"""

import logging

from cogs.achievements.definitions import ACHIEVEMENTS
from cogs.achievements.secret_definitions import SECRET_ACHIEVEMENTS

log = logging.getLogger(__name__)

ABSOLUTE_ID = "absolute_101"
ABSOLUTE_TITLE = "The Eternal Sovereign"
ACHIEVEMENTS_URL = "https://onyxdiscord.com/achievements/"

ABSOLUTE_ASSETS = (
    ("emblem", "absolute_emblem"),
    ("effect", "absolute_aura"),
    ("badge", "absolute_badge"),
)


async def evaluate_absolute(
    bot,
    user_id,
    member=None,
    source="automatic",
):
    """Check eligibility and safely grant every #101 reward."""

    user_id = int(user_id)
    db = bot.db

    # Read the user's existing regular achievement unlocks.
    regular_rows = await db.fetchall(
        """
        SELECT achievement_id
        FROM onyx_achievement_unlocks
        WHERE user_id = ?
        """,
        (user_id,),
    )

    regular_unlocked = {
        row["achievement_id"]
        for row in regular_rows
    }

    # Count only IDs that exist in the current catalog.
    regular_count = len(
        regular_unlocked.intersection(ACHIEVEMENTS.keys())
    )

    # Read the user's existing secret achievement unlocks.
    secret_rows = await db.fetchall(
        """
        SELECT secret_id
        FROM onyx_achievement_secret_unlocks
        WHERE user_id = ?
        """,
        (user_id,),
    )

    secret_unlocked = {
        row["secret_id"]
        for row in secret_rows
    }

    # Ignore obsolete or removed secret achievement IDs.
    secret_count = len(
        secret_unlocked.intersection(SECRET_ACHIEVEMENTS.keys())
    )

    # All 100 current achievements are required.
    if regular_count < len(ACHIEVEMENTS):
        return False

    if secret_count < len(SECRET_ACHIEVEMENTS):
        return False

    newly_unlocked = False

    # Keep the unlock record and all rewards in one transaction.
    async with db.transaction() as tx:

        inserted = await tx.fetchone(
            """
            INSERT INTO onyx_achievement_unlocks (
                user_id,
                achievement_id,
                reward_paid,
                source
            )
            VALUES (?, ?, 0, ?)
            ON CONFLICT(user_id, achievement_id) DO NOTHING
            RETURNING achievement_id
            """,
            (user_id, ABSOLUTE_ID, source),
        )

        newly_unlocked = inserted is not None

        # Permanent title. Safe to run repeatedly.
        await tx.execute(
            """
            INSERT INTO onyx_achievement_titles (
                user_id,
                title,
                source_achievement
            )
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, title) DO NOTHING
            """,
            (user_id, ABSOLUTE_TITLE, ABSOLUTE_ID),
        )

        # Grant all three exclusive cosmetic rewards.
        # Repeated evaluations cannot duplicate ownership.
        for category, item_id in ABSOLUTE_ASSETS:
            await tx.execute(
                """
                INSERT INTO onyx_prestige_owned (
                    user_id,
                    category,
                    item_id
                )
                VALUES (?, ?, ?)
                ON CONFLICT(user_id, category, item_id) DO NOTHING
                """,
                (user_id, category, item_id),
            )

    # Notify only on the first successful #101 unlock.
    if newly_unlocked:
        if member is None:
            try:
                member = bot.get_user(user_id)

                if member is None:
                    member = await bot.fetch_user(user_id)

            except Exception:
                member = None

        if member is not None:
            try:
                await member.send(
                    "👑 **ONYX: THE ABSOLUTE**\n\n"
                    "You have completed all 100 ONYX achievements.\n\n"
                    f"Your permanent title is **{ABSOLUTE_TITLE}**.\n"
                    "You have also received the exclusive Absolute "
                    "Emblem, Absolute Aura, and Absolute Badge.\n\n"
                    f"View your collection:\n{ACHIEVEMENTS_URL}"
                )
            except Exception:
                log.warning(
                    "Could not DM #101 unlock notification to user %s.",
                    user_id,
                )

        log.info(
            "ONYX Achievement #101 unlocked for user %s.",
            user_id,
        )

    return newly_unlocked
