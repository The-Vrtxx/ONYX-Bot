
"""Shared event hooks for ONYX achievement tracking."""

import logging

from cogs.achievements.engine import add_metric, evaluate

log = logging.getLogger(__name__)


async def record_event(
    bot,
    user_id,
    metric,
    amount=1,
    guild=None,
    member=None,
):
    """Increment an event metric and immediately evaluate achievements."""
    try:
        await add_metric(
            bot.db,
            int(user_id),
            metric,
            int(amount),
        )

        await evaluate(
            bot,
            int(user_id),
            guild=guild,
            member=member,
            source=f"event:{metric}",
        )

        return True

    except Exception:
        log.exception(
            "Achievement event tracking failed: metric=%s user=%s",
            metric,
            user_id,
        )
        return False


async def set_event(
    bot,
    user_id,
    metric,
    value,
    guild=None,
    member=None,
):
    """Set a one-time or state-based event metric and evaluate achievements."""
    try:
        from cogs.achievements.engine import set_metric

        await set_metric(
            bot.db,
            int(user_id),
            metric,
            int(value),
        )

        await evaluate(
            bot,
            int(user_id),
            guild=guild,
            member=member,
            source=f"event:{metric}",
        )

        return True

    except Exception:
        log.exception(
            "Achievement state tracking failed: metric=%s user=%s",
            metric,
            user_id,
        )
        return False
