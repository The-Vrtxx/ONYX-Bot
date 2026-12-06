
"""Owner-only Daily Challenges configuration API for ONYX."""

import json
import re

from aiohttp import web


MAX_REWARD = 2_000_000_000
MAX_CUSTOM_CHALLENGES = 50
MAX_CHALLENGE_GOAL = 1_000_000

BUILTIN_CHALLENGE_IDS = {
    "use_commands_10",
    "use_commands_20",
    "different_commands_3",
    "different_commands_5",
    "send_messages_20",
    "send_messages_40",
    "earn_credits_250",
    "earn_credits_500",
    "play_arcade_3",
    "play_arcade_5",
    "win_arcade_2",
    "win_arcade_3",
    "fish_3",
    "fish_5",
    "hunt_2",
    "hunt_3",
    "search_3",
    "search_5",
    "earn_xp_250",
    "earn_xp_500",
}

VALID_METRICS = {
    "commands_used",
    "unique_commands",
    "messages_sent",
    "credits_earned",
    "arcade_games",
    "arcade_wins",
    "fish_success",
    "hunt_success",
    "search_success",
    "xp_earned",
}

CUSTOM_ID_PATTERN = re.compile(r"^custom_[a-z0-9_]{3,48}$")

DEFAULT_SETTINGS = {
    "enabled": True,
    "challenges_per_day": 3,
    "reset_timezone": "UTC",
    "challenge_xp_reward": 150,
    "challenge_credit_reward": 100,
    "completion_bonus_xp": 400,
    "completion_bonus_credits": 500,
    "disabled_challenges": [],
    "custom_challenges": [],
    "challenge_overrides": {},
}

INTEGER_BOUNDS = {
    "challenges_per_day": (1, 10),
    "challenge_xp_reward": (0, MAX_REWARD),
    "challenge_credit_reward": (0, MAX_REWARD),
    "completion_bonus_xp": (0, MAX_REWARD),
    "completion_bonus_credits": (0, MAX_REWARD),
}


def _raw_dict(raw):
    if isinstance(raw, dict):
        return dict(raw)

    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _normalize_custom_challenges(raw):
    """Return only valid custom challenge definitions."""
    if not isinstance(raw, list):
        return []

    result = []
    seen_ids = set()

    for item in raw[:MAX_CUSTOM_CHALLENGES]:
        if not isinstance(item, dict):
            continue

        challenge_id = item.get("id")
        title = item.get("title")
        description = item.get("description")
        metric = item.get("metric")
        goal = item.get("goal")
        category = item.get("category", "Custom")
        icon = item.get("icon", "🎯")

        if (
            not isinstance(challenge_id, str)
            or not CUSTOM_ID_PATTERN.fullmatch(challenge_id)
            or challenge_id in seen_ids
            or challenge_id in BUILTIN_CHALLENGE_IDS
        ):
            continue

        if (
            not isinstance(title, str)
            or not title.strip()
            or len(title.strip()) > 60
        ):
            continue

        if (
            not isinstance(description, str)
            or not description.strip()
            or len(description.strip()) > 180
        ):
            continue

        if not isinstance(metric, str) or metric not in VALID_METRICS:
            continue

        if (
            isinstance(goal, bool)
            or not isinstance(goal, int)
            or not 1 <= goal <= MAX_CHALLENGE_GOAL
        ):
            continue

        if (
            not isinstance(category, str)
            or not category.strip()
            or len(category.strip()) > 30
        ):
            continue

        if (
            not isinstance(icon, str)
            or not icon.strip()
            or len(icon) > 16
        ):
            continue

        seen_ids.add(challenge_id)

        result.append({
            "id": challenge_id,
            "title": title.strip(),
            "description": description.strip(),
            "metric": metric,
            "goal": goal,
            "category": category.strip(),
            "icon": icon.strip(),
        })

    return result


def _normalize_challenge_overrides(raw):
    """Return safe edits for existing built-in challenges."""
    if not isinstance(raw, dict):
        return {}

    allowed_fields = {
        "title",
        "description",
        "goal",
        "category",
        "icon",
    }

    result = {}

    for challenge_id, overrides in raw.items():
        if (
            not isinstance(challenge_id, str)
            or challenge_id not in BUILTIN_CHALLENGE_IDS
            or not isinstance(overrides, dict)
        ):
            continue

        cleaned = {}

        for field, value in overrides.items():
            if field not in allowed_fields:
                continue

            if field == "title":
                if (
                    isinstance(value, str)
                    and value.strip()
                    and len(value.strip()) <= 60
                ):
                    cleaned[field] = value.strip()

            elif field == "description":
                if (
                    isinstance(value, str)
                    and value.strip()
                    and len(value.strip()) <= 180
                ):
                    cleaned[field] = value.strip()

            elif field == "goal":
                if (
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and 1 <= value <= MAX_CHALLENGE_GOAL
                ):
                    cleaned[field] = value

            elif field == "category":
                if (
                    isinstance(value, str)
                    and value.strip()
                    and len(value.strip()) <= 30
                ):
                    cleaned[field] = value.strip()

            elif field == "icon":
                if (
                    isinstance(value, str)
                    and value.strip()
                    and len(value) <= 16
                ):
                    cleaned[field] = value.strip()

        if cleaned:
            result[challenge_id] = cleaned

    return result


def _validate_challenge_overrides(raw):
    """Reject invalid owner edits instead of silently discarding them."""
    if not isinstance(raw, dict):
        raise ValueError("challenge_overrides must be an object.")

    allowed_fields = {
        "title",
        "description",
        "goal",
        "category",
        "icon",
    }

    for challenge_id, overrides in raw.items():
        if (
            not isinstance(challenge_id, str)
            or challenge_id not in BUILTIN_CHALLENGE_IDS
        ):
            raise ValueError(
                f"Unknown built-in challenge ID: {challenge_id}"
            )

        if not isinstance(overrides, dict):
            raise ValueError(
                f"Overrides for {challenge_id} must be an object."
            )

        unsupported = set(overrides) - allowed_fields

        if unsupported:
            raise ValueError(
                f"Unsupported fields for {challenge_id}: "
                + ", ".join(sorted(unsupported))
            )

        normalized = _normalize_challenge_overrides({
            challenge_id: overrides
        })

        if overrides and challenge_id not in normalized:
            raise ValueError(
                f"Invalid overrides for challenge {challenge_id}."
            )

        if (
            challenge_id in normalized
            and len(normalized[challenge_id]) != len(overrides)
        ):
            raise ValueError(
                f"One or more override values are invalid for {challenge_id}."
            )

    return _normalize_challenge_overrides(raw)


def _normalize_disabled_challenges(raw, custom_challenges):
    """Keep disabled IDs limited to known challenges."""
    if not isinstance(raw, list):
        return []

    valid_ids = BUILTIN_CHALLENGE_IDS | {
        item["id"] for item in custom_challenges
    }

    result = []

    for challenge_id in raw:
        if (
            isinstance(challenge_id, str)
            and challenge_id in valid_ids
            and challenge_id not in result
        ):
            result.append(challenge_id)

    return result


def normalize_settings(raw):
    """Return a complete, safe settings object."""
    saved = _raw_dict(raw)
    settings = dict(DEFAULT_SETTINGS)

    if isinstance(saved.get("enabled"), bool):
        settings["enabled"] = saved["enabled"]

    timezone_name = saved.get("reset_timezone")

    if (
        isinstance(timezone_name, str)
        and timezone_name in {"UTC", "America/New_York"}
    ):
        settings["reset_timezone"] = timezone_name

    for key, (minimum, maximum) in INTEGER_BOUNDS.items():
        value = saved.get(key)

        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and minimum <= value <= maximum
        ):
            settings[key] = value

    custom_challenges = _normalize_custom_challenges(
        saved.get("custom_challenges", [])
    )

    settings["custom_challenges"] = custom_challenges
    settings["disabled_challenges"] = (
        _normalize_disabled_challenges(
            saved.get("disabled_challenges", []),
            custom_challenges,
        )
    )
    settings["challenge_overrides"] = (
        _normalize_challenge_overrides(
            saved.get("challenge_overrides", {})
        )
    )

    return settings


def validate_settings(body, current):
    """Validate and merge an owner settings update."""
    if not isinstance(body, dict) or not body:
        raise ValueError("Provide at least one setting to update.")

    allowed = set(DEFAULT_SETTINGS)
    unsupported = set(body) - allowed

    if unsupported:
        raise ValueError(
            "Unsupported settings: " + ", ".join(sorted(unsupported))
        )

    updated = dict(current)

    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise ValueError("enabled must be true or false.")

        updated["enabled"] = body["enabled"]

    if "reset_timezone" in body:
        timezone_name = body["reset_timezone"]

        if (
            not isinstance(timezone_name, str)
            or timezone_name not in {"UTC", "America/New_York"}
        ):
            raise ValueError(
                "Reset timezone must be UTC or America/New_York."
            )

        updated["reset_timezone"] = timezone_name

    for key, (minimum, maximum) in INTEGER_BOUNDS.items():
        if key not in body:
            continue

        value = body[key]

        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not minimum <= value <= maximum
        ):
            raise ValueError(
                f"{key} must be a whole number from "
                f"{minimum:,} to {maximum:,}."
            )

        updated[key] = value

    if "custom_challenges" in body:
        if not isinstance(body["custom_challenges"], list):
            raise ValueError("custom_challenges must be a list.")

        if len(body["custom_challenges"]) > MAX_CUSTOM_CHALLENGES:
            raise ValueError(
                f"You can create up to {MAX_CUSTOM_CHALLENGES} custom challenges."
            )

        normalized = _normalize_custom_challenges(
            body["custom_challenges"]
        )

        if len(normalized) != len(body["custom_challenges"]):
            raise ValueError(
                "One or more custom challenges are invalid. "
                "Check IDs, names, descriptions, metrics, goals, "
                "categories, and icons."
            )

        updated["custom_challenges"] = normalized

    if "challenge_overrides" in body:
        updated["challenge_overrides"] = (
            _validate_challenge_overrides(
                body["challenge_overrides"]
            )
        )

    if "disabled_challenges" in body:
        if not isinstance(body["disabled_challenges"], list):
            raise ValueError("disabled_challenges must be a list.")

        custom = updated.get("custom_challenges", [])
        valid_ids = BUILTIN_CHALLENGE_IDS | {
            item["id"] for item in custom
        }

        disabled = body["disabled_challenges"]

        if any(
            not isinstance(challenge_id, str)
            or challenge_id not in valid_ids
            for challenge_id in disabled
        ):
            raise ValueError(
                "The disabled challenge list contains an unknown challenge ID."
            )

        updated["disabled_challenges"] = list(dict.fromkeys(disabled))

    custom_ids = {
        item["id"]
        for item in updated.get("custom_challenges", [])
    }

    valid_ids = BUILTIN_CHALLENGE_IDS | custom_ids

    updated["disabled_challenges"] = [
        challenge_id
        for challenge_id in updated.get("disabled_challenges", [])
        if challenge_id in valid_ids
    ]

    active_builtin_ids = (
        BUILTIN_CHALLENGE_IDS
        - set(updated.get("disabled_challenges", []))
    )

    active_custom_ids = (
        custom_ids
        - set(updated.get("disabled_challenges", []))
    )

    if not active_builtin_ids and not active_custom_ids:
        raise ValueError(
            "At least one challenge must remain enabled."
        )

    return updated


async def ensure_daily_challenge_tables(conn):
    """Create the persistent owner configuration table."""
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_daily_challenge_settings (
            id SMALLINT PRIMARY KEY CHECK (id = 1),
            settings JSONB NOT NULL DEFAULT '{}'::jsonb,
            updated_by BIGINT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await conn.execute("""
        INSERT INTO onyx_daily_challenge_settings (id, settings)
        VALUES (1, $1::jsonb)
        ON CONFLICT (id) DO NOTHING
    """, json.dumps(DEFAULT_SETTINGS))


def register_daily_challenge_owner_routes(
    app,
    require_user,
    bot_owner_id,
):
    """Register owner-only Daily Challenges settings routes."""

    def require_owner(request):
        user_id = require_user(request)

        if (
            not bot_owner_id
            or str(user_id) != str(bot_owner_id)
        ):
            raise web.HTTPForbidden(
                text=(
                    '{"error":"Only the ONYX owner can manage '
                    'Daily Challenges."}'
                ),
                content_type="application/json",
            )

        try:
            return int(user_id)
        except (TypeError, ValueError):
            raise web.HTTPForbidden(
                text='{"error":"Owner identity could not be verified."}',
                content_type="application/json",
            )

    async def get_settings(request):
        require_owner(request)

        pool = request.app["db"]

        async with pool.acquire() as conn:
            await ensure_daily_challenge_tables(conn)

            row = await conn.fetchrow("""
                SELECT settings, updated_by, updated_at
                FROM onyx_daily_challenge_settings
                WHERE id = 1
            """)

        return web.json_response({
            "settings": normalize_settings(row["settings"]),
            "updated_by": (
                str(row["updated_by"])
                if row["updated_by"] is not None else None
            ),
            "updated_at": (
                row["updated_at"].isoformat()
                if row["updated_at"] else None
            ),
        })

    async def update_settings(request):
        actor_id = require_owner(request)

        try:
            body = await request.json()

            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")

        except ValueError as error:
            return web.json_response(
                {"error": str(error)},
                status=400,
            )

        except Exception:
            return web.json_response(
                {"error": "Invalid JSON request body."},
                status=400,
            )

        pool = request.app["db"]

        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await ensure_daily_challenge_tables(conn)

                    row = await conn.fetchrow("""
                        SELECT settings
                        FROM onyx_daily_challenge_settings
                        WHERE id = 1
                        FOR UPDATE
                    """)

                    current = normalize_settings(
                        row["settings"] if row else {}
                    )

                    updated = validate_settings(body, current)

                    await conn.execute("""
                        UPDATE onyx_daily_challenge_settings
                        SET settings = $1::jsonb,
                            updated_by = $2,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = 1
                    """, json.dumps(updated), actor_id)

        except ValueError as error:
            return web.json_response(
                {"error": str(error)},
                status=400,
            )

        return web.json_response({
            "ok": True,
            "message": "Daily Challenge settings saved.",
            "settings": updated,
        })

    app.router.add_get(
        "/api/owner/daily-challenges",
        get_settings,
    )

    app.router.add_put(
        "/api/owner/daily-challenges",
        update_settings,
    )
