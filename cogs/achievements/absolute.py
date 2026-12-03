"""Special achievement #101: ONYX: THE ABSOLUTE."""

import logging

from cogs.achievements.definitions import ACHIEVEMENTS
from cogs.achievements.secret_definitions import SECRET_ACHIEVEMENTS

log = logging.getLogger(__name__)

ABSOLUTE_ID = "absolute_101"
ABSOLUTE_TITLE = "The Eternal Sovereign"

ABSOLUTE_ASSETS = (
    {
        "asset_id": "achievement_absolute_emblem",
        "category": "emblem",
        "item_id": "absolute_emblem",
        "display_name": "The Absolute Emblem",
        "description": "Exclusive emblem awarded for completing all 100 ONYX achievements.",
    },
    {
        "asset_id": "achievement_absolute_aura",
        "category": "effect",
        "item_id": "absolute_aura",
        "display_name": "The Absolute Aura",
        "description": "Exclusive effect awarded for completing all 100 ONYX achievements.",
    },
    {
        "asset_id": "achievement_absolute_badge",
        "category": "badge",
        "item_id": "absolute_badge",
        "display_name": "The Absolute Badge",
        "description": "Exclusive badge awarded for completing all 100 ONYX achievements.",
    },
)


async def evaluate_absolute(bot, user, source="achievement_completion"):
    """Award #101 once all 75 visible and 25 secret achievements are unlocked.

    Every reward insert is idempotent. If a reward write fails, a later
    evaluation can safely repair it without duplicating ownership.
    """

    if user is None or getattr(user, "bot", False):
        return False

    db = bot.db
    user_id = int(user.id)

    regular_row = await db.fetchone(
        """
        SELECT COUNT(*) AS total
        FROM onyx_achievement_unlocks
        WHERE user_id=? AND achievement_id<>?
        """,
        (user_id, ABSOLUTE_ID),
    )

    secret_row = await db.fetchone(
        """
        SELECT COUNT(*) AS total
        FROM onyx_achievement_secret_unlocks
        WHERE user_id=?
        """,
        (user_id,),
    )

    regular_total = int(regular_row["total"] or 0)
    secret_total = int(secret_row["total"] or 0)

    if (
        regular_total < len(ACHIEVEMENTS)
        or secret_total < len(SECRET_ACHIEVEMENTS)
    ):
        return False

    # Record #101. Its own row is excluded from the 75-achievement count.
    inserted = await db.fetchone(
        """
        INSERT INTO onyx_achievement_unlocks
            (user_id, achievement_id, reward_paid, source)
        VALUES (?, ?, 0, ?)
        ON CONFLICT(user_id, achievement_id) DO NOTHING
        RETURNING achievement_id
        """,
        (user_id, ABSOLUTE_ID, source),
    )

    # Restore the title even if a previous attempt only partially completed.
    await db.execute(
        """
        INSERT INTO onyx_achievement_titles
            (user_id, title, source_achievement)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, title) DO NOTHING
        """,
        (user_id, ABSOLUTE_TITLE, ABSOLUTE_ID),
    )

    # Register each asset as active but permanently unavailable for purchase.
    # Existing catalog records are left untouched so uploaded artwork survives.
    for asset in ABSOLUTE_ASSETS:
        await db.execute(
            """
            INSERT INTO onyx_asset_catalog (
                asset_id,
                category,
                item_id,
                display_name,
                description,
                price_tokens,
                rarity,
                image_url,
                is_active,
                is_shop_item,
                sort_order,
                version,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?, 0, 'Mythic', NULL, 1, 0, 0, 1, ?)
            ON CONFLICT(category, item_id) DO NOTHING
            """,
            (
                asset["asset_id"],
                asset["category"],
                asset["item_id"],
                asset["display_name"],
                asset["description"],
                '{"achievement_id":"absolute_101","purchasable":false}',
            ),
        )

        await db.execute(
            """
            INSERT INTO onyx_prestige_owned
                (user_id, category, item_id)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, category, item_id) DO NOTHING
            """,
            (user_id, asset["category"], asset["item_id"]),
        )

    if inserted:
        try:
            await user.send(
                "👑 **ONYX: THE ABSOLUTE — Achievement #101 Unlocked!**\n\n"
                "You have completed all 75 regular achievements and all "
                "25 secret achievements.\n\n"
                f"Your permanent title **{ABSOLUTE_TITLE}**, exclusive "
                "emblem, effect, and badge have been added to your account.\n\n"
                "View your collection:\n"
                "https://onyxdiscord.com/achievements/"
            )
        except Exception:
            log.debug(
                "Could not DM achievement #101 unlock to user %s.",
                user_id,
            )

        log.info(
            "Achievement #101 unlocked for user %s.",
            user_id,
        )

    return True
