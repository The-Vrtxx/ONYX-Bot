
"""ONYX Blackjack rules.

Loads owner-configured Blackjack rules from the existing
onyx_arcade_control PostgreSQL configuration.

Settings are read from:
game_settings.blackjack.rules

Changes apply when a new Blackjack round starts.
"""

import math

from ._controls import get_arcade_config


DEFAULT_BLACKJACK_RULES = {
    # Payout multipliers represent the TOTAL amount returned.
    "natural_blackjack_return": 2.5,
    "regular_win_return": 2.0,
    "push_return": 1.0,
    "surrender_return": 0.5,
    "insurance_return": 3.0,

    # Dealer behavior
    "dealer_hits_soft_17": False,

    # Player options
    "insurance_enabled": True,
    "double_enabled": True,
    "split_enabled": True,
    "surrender_enabled": True,

    # Hand restrictions
    "max_hands": 4,
    "double_after_split": True,
    "resplit_aces": False,
    "hit_split_aces": False,
}


def _valid_multiplier(value, default):
    """Validate a payout multiplier."""
    if isinstance(value, bool):
        return default

    try:
        value = float(value)
    except (TypeError, ValueError):
        return default

    if not math.isfinite(value) or not 0 <= value <= 10:
        return default

    return value


def _valid_boolean(value, default):
    """Accept actual booleans only."""
    return value if isinstance(value, bool) else default


def _valid_max_hands(value, default):
    """Validate the maximum number of hands."""
    if isinstance(value, bool):
        return default

    try:
        value = int(value)
    except (TypeError, ValueError):
        return default

    if value < 1 or value > 8:
        return default

    return value


def normalize_blackjack_rules(raw_rules):
    """Return a complete, validated Blackjack rules dictionary."""
    if not isinstance(raw_rules, dict):
        raw_rules = {}

    rules = dict(DEFAULT_BLACKJACK_RULES)

    multiplier_keys = (
        "natural_blackjack_return",
        "regular_win_return",
        "push_return",
        "surrender_return",
        "insurance_return",
    )

    boolean_keys = (
        "dealer_hits_soft_17",
        "insurance_enabled",
        "double_enabled",
        "split_enabled",
        "surrender_enabled",
        "double_after_split",
        "resplit_aces",
        "hit_split_aces",
    )

    for key in multiplier_keys:
        rules[key] = _valid_multiplier(
            raw_rules.get(key),
            DEFAULT_BLACKJACK_RULES[key],
        )

    for key in boolean_keys:
        rules[key] = _valid_boolean(
            raw_rules.get(key),
            DEFAULT_BLACKJACK_RULES[key],
        )

    rules["max_hands"] = _valid_max_hands(
        raw_rules.get("max_hands"),
        DEFAULT_BLACKJACK_RULES["max_hands"],
    )

    return rules


async def load_blackjack_rules(bot):
    """Load the current Blackjack rules from the shared arcade config."""
    try:
        config = await get_arcade_config(bot)

        game_settings = config.get("game_settings", {})
        if not isinstance(game_settings, dict):
            game_settings = {}

        blackjack_settings = game_settings.get("blackjack", {})
        if not isinstance(blackjack_settings, dict):
            blackjack_settings = {}

        raw_rules = blackjack_settings.get("rules", {})

        return normalize_blackjack_rules(raw_rules)

    except Exception:
        # Keep Blackjack playable if the settings database is unavailable.
        return dict(DEFAULT_BLACKJACK_RULES)
