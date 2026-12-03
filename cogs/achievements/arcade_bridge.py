
"""Connect settled arcade rounds to ONYX background achievements.

Crash is deliberately excluded from streak mechanics:
- Crash rounds never increase win or loss streaks.
- A Crash round resets the current eligible-game streak.
- Crash rounds never count toward comeback streak requirements.
- Crash rounds still count toward normal arcade statistics and achievements.
"""

import logging

from cogs.achievements.engine import (
    add_metric,
    get_metric,
    set_metric,
    evaluate,
)

log = logging.getLogger(__name__)

STREAK_EXCLUDED_GAMES = {"crash"}


async def resolve_user(bot, user_id):
    """Find the Discord user needed for private unlock notifications."""

    user = bot.get_user(int(user_id))

    if user is not None:
        return user

    try:
        return await bot.fetch_user(int(user_id))
    except Exception:
        log.debug(
            "Could not resolve Discord user %s for arcade achievement notification.",
            user_id,
            exc_info=True,
        )
        return None


async def record_arcade_result(
    bot,
    user_id,
    game,
    wager,
    outcome,
    payout,
    reference=None,
):
    """Record a completed arcade round and evaluate achievements."""

    db = bot.db
    uid = int(user_id)
    game = str(game or "").casefold().strip()
    outcome = str(outcome or "").casefold().strip()
    wager = int(wager or 0)
    payout = int(payout or 0)

    is_crash = game in STREAK_EXCLUDED_GAMES
    is_win = outcome == "win"
    is_loss = outcome == "loss"

    # General arcade statistics always include Crash.
    await add_metric(db, uid, "arcade_games")
    await add_metric(db, uid, "arcade_wagered", wager)
    await add_metric(db, uid, "arcade_total_payout", payout)

    current_biggest = await get_metric(
        db, uid, "arcade_biggest_return"
    )
    await set_metric(
        db,
        uid,
        "arcade_biggest_return",
        max(current_biggest, payout),
    )

    # Track unique games and whether the player has ever won each game.
    await db.execute(
        """
        INSERT INTO onyx_achievement_arcade_games
            (user_id, game, won)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, game)
        DO UPDATE SET won=CASE
            WHEN onyx_achievement_arcade_games.won < excluded.won
            THEN excluded.won
            ELSE onyx_achievement_arcade_games.won
        END
        """,
        (uid, game, 1 if is_win else 0),
    )

    row = await db.fetchone(
        """
        SELECT COUNT(*) AS n
        FROM onyx_achievement_arcade_games
        WHERE user_id=?
        """,
        (uid,),
    )
    await set_metric(
        db, uid, "arcade_unique_games", int(row["n"] or 0)
    )

    row = await db.fetchone(
        """
        SELECT COUNT(*) AS n
        FROM onyx_achievement_arcade_games
        WHERE user_id=? AND won=1
        """,
        (uid,),
    )
    await set_metric(
        db, uid, "arcade_unique_won_games", int(row["n"] or 0)
    )

    # All wins count toward the general win total, including Crash.
    if is_win:
        await add_metric(db, uid, "arcade_wins")

    # Crash never participates in streak or comeback mechanics.
    if is_crash:
        await set_metric(db, uid, "arcade_current_win_streak", 0)
        await set_metric(db, uid, "arcade_current_loss_streak", 0)

    elif is_win:
        streak = await get_metric(
            db, uid, "arcade_current_win_streak"
        ) + 1

        await set_metric(db, uid, "arcade_current_win_streak", streak)

        best_streak = await get_metric(
            db, uid, "arcade_best_win_streak"
        )
        await set_metric(
            db,
            uid,
            "arcade_best_win_streak",
            max(streak, best_streak),
        )

        previous_losses = await get_metric(
            db, uid, "arcade_current_loss_streak"
        )

        if previous_losses >= 5:
            await add_metric(db, uid, "arcade_comeback_wins")

        await set_metric(db, uid, "arcade_current_loss_streak", 0)

    elif is_loss:
        await add_metric(db, uid, "arcade_current_loss_streak")
        await set_metric(db, uid, "arcade_current_win_streak", 0)

    # Track payout ratio only. This does not modify payouts or grant
    # streak bonuses.
    if wager > 0 and payout >= wager * 2:
        current_multiplier = await get_metric(
            db, uid, "arcade_best_payout_multiplier_x100"
        )
        new_multiplier = int(payout * 100 / wager)

        await set_metric(
            db,
            uid,
            "arcade_best_payout_multiplier_x100",
            max(current_multiplier, new_multiplier),
        )

    user = await resolve_user(bot, uid)

    # Evaluate regular achievements.
    await evaluate(
        bot,
        uid,
        member=user,
        source="arcade",
    )

    # Evaluate hidden arcade milestones after all metrics are updated.
    if user is not None:
        try:
            from cogs.achievements.secrets import (
                evaluate_secret_metrics,
            )

            await evaluate_secret_metrics(
                bot,
                user,
                source="arcade",
            )
        except Exception:
            log.exception(
                "Could not evaluate ONYX hidden arcade achievements."
            )
