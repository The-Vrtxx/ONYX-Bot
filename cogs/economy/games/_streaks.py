
"""ONYX arcade streak engine.

A streak keeps its winnings in PostgreSQL until the player cashes out.
The entire current pot is risked on the next game.

Website arcade settings control whether streaks can be created or
continued, the maximum streak length, and the maximum continued pot.
Existing pots remain available for cashout when settings change.
"""

import uuid

from currency_system import (
    MAX_CREDITS,
    grant_credits,
    update_discord_user_profile,
)
from cogs.economy.games._controls import (
    get_arcade_config,
    get_game_maximum_payout,
    streak_game_is_enabled,
)


async def ensure_streak_tables(pool):
    """Create the persistent arcade streak table."""

    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_arcade_streaks (
                user_id BIGINT PRIMARY KEY,
                streak_id TEXT NOT NULL,
                pot BIGINT NOT NULL,
                streak_wins INTEGER NOT NULL DEFAULT 1,
                next_multiplier INTEGER NOT NULL DEFAULT 3,
                status TEXT NOT NULL DEFAULT 'active',
                current_game TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CHECK (pot >= 0),
                CHECK (streak_wins >= 1),
                CHECK (next_multiplier >= 3),
                CHECK (status IN ('active', 'playing', 'cashed_out', 'lost'))
            )
        """)

        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_onyx_arcade_streak_status
            ON onyx_arcade_streaks(status, updated_at DESC)
        """)


async def recover_interrupted_streaks(bot):
    """Restore unfinished streak rounds after a bot restart."""

    async with bot.db.pool.acquire() as conn:
        rows = await conn.fetch("""
            UPDATE onyx_arcade_streaks
            SET status='active',
                current_game=NULL,
                updated_at=CURRENT_TIMESTAMP
            WHERE status='playing'
            RETURNING user_id
        """)

    return [int(row["user_id"]) for row in rows]


async def get_streak(bot, user_id):
    """Return a player's active streak, if one exists."""

    async with bot.db.pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT *
            FROM onyx_arcade_streaks
            WHERE user_id=$1
              AND status IN ('active', 'playing')
        """, int(user_id))

    return dict(row) if row else None


async def create_streak(bot, user_id, initial_pot, game, reference=None):
    """Create a streak after a player's first game win."""

    if not await streak_game_is_enabled(bot, game):
        return {
            "ok": False,
            "error": "This game is not eligible for arcade streaks.",
        }

    user_id = int(user_id)
    initial_pot = int(initial_pot)

    if initial_pot <= 0 or initial_pot > MAX_CREDITS:
        return {
            "ok": False,
            "error": "That winning amount is outside the Credits limit.",
        }

    config = await get_arcade_config(bot)
    game_maximum = await get_game_maximum_payout(bot, game)
    maximum_payout = min(
        int(config["maximum_payout"]),
        int(game_maximum),
    )

    if initial_pot > maximum_payout:
        return {
            "ok": False,
            "error": "That win exceeds the current arcade payout limit.",
        }

    streak_id = str(reference or uuid.uuid4().hex)

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("""
                INSERT INTO onyx_arcade_streaks (
                    user_id,
                    streak_id,
                    pot,
                    streak_wins,
                    next_multiplier,
                    status,
                    current_game
                )
                VALUES ($1, $2, $3, 1, 3, 'active', $4)
                ON CONFLICT (user_id) DO UPDATE
                SET streak_id=EXCLUDED.streak_id,
                    pot=EXCLUDED.pot,
                    streak_wins=1,
                    next_multiplier=3,
                    status='active',
                    current_game=EXCLUDED.current_game,
                    created_at=CURRENT_TIMESTAMP,
                    updated_at=CURRENT_TIMESTAMP
                WHERE onyx_arcade_streaks.status
                    IN ('cashed_out', 'lost')
                RETURNING *
            """, user_id, streak_id, initial_pot, str(game)[:32])

            if row is None:
                return {
                    "ok": False,
                    "error": "You already have an active arcade streak.",
                }

            return {
                "ok": True,
                "streak": dict(row),
            }


async def begin_streak_round(bot, user_id, game):
    """Lock an active streak while the player plays the next streak-eligible game."""

    if not await streak_game_is_enabled(bot, game):
        return {
            "ok": False,
            "error": (
                "This game is not eligible for arcade streaks. "
                "Your existing pot is safe to cash out."
            ),
        }

    config = await get_arcade_config(bot)
    maximum_wins = int(config["maximum_streak_wins"])

    game_maximum = await get_game_maximum_payout(bot, game)
    maximum_payout = min(
        int(config["maximum_payout"]),
        int(game_maximum),
    )

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("""
                SELECT *
                FROM onyx_arcade_streaks
                WHERE user_id=$1
                FOR UPDATE
            """, int(user_id))

            if not row or row["status"] != "active":
                return {
                    "ok": False,
                    "error": "You do not have a streak ready to continue.",
                }

            current_wins = int(row["streak_wins"])
            current_pot = int(row["pot"])
            multiplier = int(row["next_multiplier"])

            if current_wins >= maximum_wins:
                return {
                    "ok": False,
                    "error": (
                        f"You have reached the maximum of "
                        f"{maximum_wins} streak wins. Cash out your pot."
                    ),
                }

            if current_pot * multiplier > maximum_payout:
                return {
                    "ok": False,
                    "error": (
                        "The next streak payout would exceed the current "
                        "game's payout limit. Your existing pot is safe — "
                        "cash out to collect it."
                    ),
                }

            await conn.execute("""
                UPDATE onyx_arcade_streaks
                SET status='playing',
                    current_game=$2,
                    updated_at=CURRENT_TIMESTAMP
                WHERE user_id=$1
            """, int(user_id), str(game)[:32])

            return {
                "ok": True,
                "streak_id": row["streak_id"],
                "wager": current_pot,
                "streak_wins": current_wins,
                "multiplier": multiplier,
                "game": str(game),
            }


async def record_streak_win(bot, user_id, streak_id):
    """Increase the streak pot after a successful continued round."""

    user_id = int(user_id)
    config = await get_arcade_config(bot)
    maximum_wins = int(config["maximum_streak_wins"])

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("""
                SELECT *
                FROM onyx_arcade_streaks
                WHERE user_id=$1
                FOR UPDATE
            """, user_id)

            if (
                not row
                or row["status"] != "playing"
                or row["streak_id"] != str(streak_id)
            ):
                return {
                    "ok": False,
                    "error": "This streak round is no longer active.",
                }

            old_pot = int(row["pot"])
            multiplier = int(row["next_multiplier"])
            current_wins = int(row["streak_wins"])
            new_pot = old_pot * multiplier

            round_game = str(row["current_game"] or "").casefold()

            if round_game:
                game_maximum = await get_game_maximum_payout(
                    bot,
                    round_game,
                )
            else:
                game_maximum = int(config["maximum_payout"])

            maximum_payout = min(
                int(config["maximum_payout"]),
                int(game_maximum),
            )

            if current_wins >= maximum_wins:
                return {
                    "ok": False,
                    "error": (
                        "The maximum streak win count has been reached. "
                        "Your current pot is preserved."
                    ),
                    "streak": dict(row),
                }

            if new_pot > maximum_payout:
                return {
                    "ok": False,
                    "error": (
                        "The next streak payout exceeds the current "
                        "game's payout limit. Your current pot is preserved."
                    ),
                    "streak": dict(row),
                }

            if new_pot > MAX_CREDITS:
                return {
                    "ok": False,
                    "error": (
                        "The next streak payout would exceed "
                        "the maximum Credits limit. Cash out your "
                        "current streak instead."
                    ),
                    "streak": dict(row),
                }

            updated = await conn.fetchrow("""
                UPDATE onyx_arcade_streaks
                SET pot=$2,
                    streak_wins=streak_wins+1,
                    next_multiplier=next_multiplier+1,
                    status='active',
                    current_game=NULL,
                    updated_at=CURRENT_TIMESTAMP
                WHERE user_id=$1
                RETURNING *
            """, user_id, new_pot)

            return {
                "ok": True,
                "streak": dict(updated),
                "previous_pot": old_pot,
                "multiplier_used": multiplier,
                "new_pot": new_pot,
            }


async def lose_streak(bot, user_id, streak_id):
    """End a streak after the player loses a continued round."""

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("""
                SELECT *
                FROM onyx_arcade_streaks
                WHERE user_id=$1
                FOR UPDATE
            """, int(user_id))

            if (
                not row
                or row["status"] != "playing"
                or row["streak_id"] != str(streak_id)
            ):
                return {
                    "ok": False,
                    "error": "This streak round is no longer active.",
                }

            await conn.execute("""
                UPDATE onyx_arcade_streaks
                SET status='lost',
                    current_game=NULL,
                    updated_at=CURRENT_TIMESTAMP
                WHERE user_id=$1
            """, int(user_id))

            return {
                "ok": True,
                "lost_amount": int(row["pot"]),
                "streak_wins": int(row["streak_wins"]),
            }


async def cancel_streak_round(bot, user_id, streak_id):
    """Return an unfinished round to the active state."""

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            result = await conn.execute("""
                UPDATE onyx_arcade_streaks
                SET status='active',
                    current_game=NULL,
                    updated_at=CURRENT_TIMESTAMP
                WHERE user_id=$1
                  AND streak_id=$2
                  AND status='playing'
            """, int(user_id), str(streak_id))

    return result.endswith("1")


async def cash_out_streak(
    bot,
    user_id,
    display_name=None,
    username=None,
):
    """Transfer the current streak pot to the player's Credits wallet.

    Existing escrowed winnings remain cashable even if the owner later
    lowers the maximum payout or disables streaks.
    """

    user_id = int(user_id)

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("""
                SELECT *
                FROM onyx_arcade_streaks
                WHERE user_id=$1
                FOR UPDATE
            """, user_id)

            if not row or row["status"] != "active":
                return {
                    "ok": False,
                    "error": "There is no streak ready to cash out.",
                }

            amount = int(row["pot"])
            reference = f"{row['streak_id']}:cashout"

            try:
                await update_discord_user_profile(
                    conn,
                    user_id,
                    display_name=display_name,
                    username=username,
                )

                payout = await grant_credits(
                    conn,
                    user_id,
                    amount,
                    source="arcade_streak",
                    description="ONYX arcade streak cashout",
                    reference_id=reference,
                )
            except ValueError as error:
                return {
                    "ok": False,
                    "error": str(error),
                }

            if not payout.get("ok"):
                return {
                    "ok": False,
                    "error": "This streak payout was already processed.",
                }

            await conn.execute("""
                UPDATE onyx_arcade_streaks
                SET status='cashed_out',
                    current_game=NULL,
                    updated_at=CURRENT_TIMESTAMP
                WHERE user_id=$1
            """, user_id)

            return {
                "ok": True,
                "amount": amount,
                "streak_wins": int(row["streak_wins"]),
                "credits": int(payout["credits"]),
            }
