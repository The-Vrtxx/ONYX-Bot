
"""ONYX Arcade runtime controls.

Enforces per-game enable switches, wager limits, payout limits,
and per-player game cooldowns while preserving existing settings.
"""

import json
import math
from datetime import datetime, timezone

GAME_NAMES = (
    "blackjack", "baccarat", "slots", "dice",
    "betflip", "mines", "roulette", "crash",
    "higher_lower",
)

DEFAULT_GAME_CONFIG = {
    "enabled": True,
    "minimum_wager": 1,
    "maximum_wager": 1_000_000,
    "maximum_payout": 2_000_000,
    "cooldown_seconds": 0,
    "rules": {},
    "odds": {},
}

DEFAULT_CONFIG = {
    "schema_version": 2,
    "enabled": True,
    "games": {name: True for name in GAME_NAMES},
    "game_settings": {
        name: dict(DEFAULT_GAME_CONFIG) for name in GAME_NAMES
    },
    "streaks_enabled": True,
    "streak_games": {
        "blackjack": True,
        "baccarat": True,
        "slots": True,
        "dice": True,
        "betflip": True,
        "mines": True,
        "roulette": True,
        "crash": False,
        "higher_lower": False,
    },
    "minimum_wager": 1,
    "maximum_wager": 1_000_000,
    "maximum_payout": 2_000_000,
    "maximum_streak_wins": 10,
}


def _as_dict(raw):
    if isinstance(raw, dict):
        return dict(raw)

    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def normalize_config(raw):
    """Return schema v2 config while preserving legacy saved settings."""

    stored = _as_dict(raw)

    result = {
        **DEFAULT_CONFIG,
        "games": dict(DEFAULT_CONFIG["games"]),
        "game_settings": {
            name: dict(DEFAULT_GAME_CONFIG) for name in GAME_NAMES
        },
        "streak_games": dict(DEFAULT_CONFIG["streak_games"]),
    }

    for key in (
        "enabled",
        "streaks_enabled",
        "minimum_wager",
        "maximum_wager",
        "maximum_payout",
        "maximum_streak_wins",
    ):
        if key in stored:
            result[key] = stored[key]

    old_games = stored.get("games", {})

    if isinstance(old_games, dict):
        for name in GAME_NAMES:
            if isinstance(old_games.get(name), bool):
                result["games"][name] = old_games[name]

    old_streaks = stored.get("streak_games", {})

    if isinstance(old_streaks, dict):
        for name in GAME_NAMES:
            if isinstance(old_streaks.get(name), bool):
                result["streak_games"][name] = old_streaks[name]

    legacy_limits = {
        "minimum_wager": result["minimum_wager"],
        "maximum_wager": result["maximum_wager"],
        "maximum_payout": result["maximum_payout"],
    }

    for name in GAME_NAMES:
        result["game_settings"][name].update(legacy_limits)

    saved_per_game = stored.get("game_settings", {})

    if isinstance(saved_per_game, dict):
        for name in GAME_NAMES:
            saved = saved_per_game.get(name, {})

            if not isinstance(saved, dict):
                continue

            target = result["game_settings"][name]

            for key in (
                "enabled",
                "minimum_wager",
                "maximum_wager",
                "maximum_payout",
                "cooldown_seconds",
            ):
                if key in saved:
                    target[key] = saved[key]

            for key in ("rules", "odds"):
                if isinstance(saved.get(key), dict):
                    target[key] = dict(saved[key])

    for name in GAME_NAMES:
        result["game_settings"][name]["enabled"] = bool(
            result["games"][name]
            and result["game_settings"][name]["enabled"]
        )

    result["schema_version"] = 2

    # These games must never be eligible for streak mechanics.
    result["streak_games"]["crash"] = False
    result["streak_games"]["higher_lower"] = False

    return result


async def ensure_arcade_control_tables(pool):
    """Ensure the existing shared owner-controlled settings table exists."""

    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_arcade_control (
                id INTEGER PRIMARY KEY CHECK (id=1),
                config JSONB NOT NULL DEFAULT '{}'::jsonb,
                updated_by BIGINT,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            INSERT INTO onyx_arcade_control (id, config)
            VALUES (1, $1::jsonb)
            ON CONFLICT (id) DO NOTHING
        """, json.dumps(DEFAULT_CONFIG))


async def get_arcade_config(bot):
    """Retrieve the latest normalized arcade settings from PostgreSQL."""

    if getattr(bot.db, "backend", None) != "postgres":
        return normalize_config(DEFAULT_CONFIG)

    pool = bot.db.pool

    await ensure_arcade_control_tables(pool)

    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT config
            FROM onyx_arcade_control
            WHERE id=1
        """)

    return normalize_config(
        row["config"] if row else DEFAULT_CONFIG
    )


def get_game_settings(config, game):
    """Get a normalized per-game settings object."""

    config = normalize_config(config)
    name = str(game).casefold()

    if name not in GAME_NAMES:
        raise ValueError(f"Unknown arcade game: {name}")

    return config["game_settings"][name]


async def game_is_enabled(bot, game):
    config = await get_arcade_config(bot)
    name = str(game).casefold()
    settings = config["game_settings"].get(name, {})

    return bool(
        config["enabled"]
        and settings.get("enabled", False)
    )


async def streaks_are_enabled(bot):
    config = await get_arcade_config(bot)

    return bool(
        config["enabled"]
        and config["streaks_enabled"]
    )


async def streak_game_is_enabled(bot, game):
    config = await get_arcade_config(bot)
    name = str(game).casefold()

    return bool(
        name not in ("crash", "higher_lower")
        and config["enabled"]
        and config["streaks_enabled"]
        and config["game_settings"].get(name, {}).get(
            "enabled", False
        )
        and config["streak_games"].get(name, False)
    )


async def validate_wager(bot, amount, game=None):
    """Validate a wager against the selected game's live controls."""

    try:
        if isinstance(amount, bool):
            raise ValueError

        amount = int(amount)

    except (TypeError, ValueError):
        return {
            "ok": False,
            "error": "Enter a valid wager amount.",
        }

    config = await get_arcade_config(bot)

    if not config["enabled"]:
        return {
            "ok": False,
            "error": "The ONYX Arcade is currently disabled.",
        }

    if game is None:
        minimum = int(config["minimum_wager"])
        maximum = int(config["maximum_wager"])
        label = "Arcade"

    else:
        name = str(game).casefold()
        settings = config["game_settings"].get(name)

        if not settings or not settings.get("enabled", False):
            return {
                "ok": False,
                "error": f"ONYX {name.title()} is currently disabled.",
            }

        minimum = int(settings["minimum_wager"])
        maximum = int(settings["maximum_wager"])
        label = name.title()

    if minimum < 1 or maximum < minimum:
        return {
            "ok": False,
            "error": (
                f"{label} wager limits are misconfigured. "
                "Contact an ONYX administrator."
            ),
        }

    if amount < minimum or amount > maximum:
        return {
            "ok": False,
            "error": (
                f"{label} wagers must be between "
                f"{minimum:,} and {maximum:,} Credits."
            ),
        }

    return {
        "ok": True,
        "amount": amount,
        "config": config,
    }


async def get_game_maximum_payout(bot, game):
    """Return the configured payout ceiling for a specific game."""

    name = str(game).casefold()

    if name not in GAME_NAMES:
        return int(
            (await get_arcade_config(bot))["maximum_payout"]
        )

    config = await get_arcade_config(bot)
    settings = config["game_settings"].get(name, {})

    return max(
        0,
        int(
            settings.get(
                "maximum_payout",
                config["maximum_payout"],
            )
        ),
    )


async def claim_game_cooldown(bot, user_id, game):
    """Atomically claim a player's cooldown for a specific arcade game."""

    name = str(game).casefold()

    if name not in GAME_NAMES:
        return False, 0

    config = await get_arcade_config(bot)
    settings = config["game_settings"].get(name, {})

    seconds = max(
        0,
        int(settings.get("cooldown_seconds", 0)),
    )

    if seconds == 0:
        return True, 0

    action = f"arcade_cooldown:{name}"

    async with bot.db.pool.acquire() as conn:
        claimed = await conn.fetchrow("""
            INSERT INTO onyx_economy_cooldowns
                (user_id, action, next_claim_at)
            VALUES (
                $1,
                $2,
                CURRENT_TIMESTAMP + ($3 * INTERVAL '1 second')
            )
            ON CONFLICT (user_id, action) DO UPDATE
            SET next_claim_at =
                CURRENT_TIMESTAMP + ($3 * INTERVAL '1 second')
            WHERE onyx_economy_cooldowns.next_claim_at
                <= CURRENT_TIMESTAMP
            RETURNING next_claim_at
        """, int(user_id), action, seconds)

        if claimed:
            return True, 0

        next_at = await conn.fetchval("""
            SELECT next_claim_at
            FROM onyx_economy_cooldowns
            WHERE user_id=$1 AND action=$2
        """, int(user_id), action)

    if not next_at:
        return True, 0

    remaining = max(
        1,
        math.ceil(
            (
                next_at - datetime.now(timezone.utc)
            ).total_seconds()
        ),
    )

    return False, remaining


async def release_game_cooldown(bot, user_id, game):
    """Remove a newly claimed cooldown if the wager could not be placed."""

    name = str(game).casefold()

    if name not in GAME_NAMES:
        return

    action = f"arcade_cooldown:{name}"

    async with bot.db.pool.acquire() as conn:
        await conn.execute("""
            DELETE FROM onyx_economy_cooldowns
            WHERE user_id=$1 AND action=$2
        """, int(user_id), action)
