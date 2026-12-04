
"""Owner-only ONYX arcade control API.

Schema v2 stores per-game controls in the existing JSONB configuration row.
The migration is additive: it does not alter player wallets, inventory,
levels, prestige, achievements, titles, or streak pots.
"""
import json
from aiohttp import web

from owner_credit_ledger_api import register_credit_ledger_routes

GAME_NAMES = (
    "blackjack", "baccarat", "slots", "dice",
    "betflip", "mines", "roulette", "crash",
    "higher_lower",
)

DEFAULT_GAME = {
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
        name: dict(DEFAULT_GAME) for name in GAME_NAMES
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

INTEGER_BOUNDS = {
    "minimum_wager": (1, 2_000_000_000),
    "maximum_wager": (1, 2_000_000_000),
    "maximum_payout": (1, 2_000_000_000),
    "cooldown_seconds": (0, 86_400),
    "maximum_streak_wins": (1, 100),
}


def _raw_dict(raw):
    if isinstance(raw, dict):
        return dict(raw)

    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _config(raw):
    """Normalize both legacy and schema-v2 saved configurations."""
    value = _raw_dict(raw)

    result = {
        **DEFAULT_CONFIG,
        "games": dict(DEFAULT_CONFIG["games"]),
        "game_settings": {
            name: dict(DEFAULT_GAME) for name in GAME_NAMES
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
        if key in value:
            result[key] = value[key]

    saved_games = value.get("games", {})

    if isinstance(saved_games, dict):
        for name in GAME_NAMES:
            if isinstance(saved_games.get(name), bool):
                result["games"][name] = saved_games[name]

    saved_streaks = value.get("streak_games", {})

    if isinstance(saved_streaks, dict):
        for name in GAME_NAMES:
            if isinstance(saved_streaks.get(name), bool):
                result["streak_games"][name] = saved_streaks[name]

    legacy = {
        key: result[key]
        for key in (
            "minimum_wager",
            "maximum_wager",
            "maximum_payout",
        )
    }

    for name in GAME_NAMES:
        result["game_settings"][name].update(legacy)

    saved_settings = value.get("game_settings", {})

    if isinstance(saved_settings, dict):
        for name in GAME_NAMES:
            item = saved_settings.get(name, {})

            if not isinstance(item, dict):
                continue

            target = result["game_settings"][name]

            for key in (
                "enabled",
                "minimum_wager",
                "maximum_wager",
                "maximum_payout",
                "cooldown_seconds",
            ):
                if key in item:
                    target[key] = item[key]

            for key in ("rules", "odds"):
                if isinstance(item.get(key), dict):
                    target[key] = dict(item[key])

    for name in GAME_NAMES:
        result["game_settings"][name]["enabled"] = bool(
            result["games"][name]
            and result["game_settings"][name]["enabled"]
        )

    result["schema_version"] = 2

    # These games are permanently excluded from streak mechanics.
    result["streak_games"]["crash"] = False
    result["streak_games"]["higher_lower"] = False

    return result


def _validate_integer(key, value):
    low, high = INTEGER_BOUNDS[key]

    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not low <= value <= high
    ):
        raise ValueError(
            f"{key} must be a whole number from {low} to {high}."
        )

    return value


def _merge_patch(current, body):
    allowed = {
        "enabled",
        "games",
        "game_settings",
        "streaks_enabled",
        "streak_games",
        "minimum_wager",
        "maximum_wager",
        "maximum_payout",
        "maximum_streak_wins",
    }

    unknown = set(body) - allowed

    if unknown:
        raise ValueError(
            "Unknown settings: " + ", ".join(sorted(unknown))
        )

    updated = _config(current)

    for key in ("enabled", "streaks_enabled"):
        if key in body:
            if not isinstance(body[key], bool):
                raise ValueError(f"{key} must be true or false.")

            updated[key] = body[key]

    for legacy_key in (
        "minimum_wager",
        "maximum_wager",
        "maximum_payout",
        "maximum_streak_wins",
    ):
        if legacy_key in body:
            updated[legacy_key] = _validate_integer(
                legacy_key,
                body[legacy_key],
            )

    for mapping_key in ("games", "streak_games"):
        if mapping_key not in body:
            continue

        mapping = body[mapping_key]

        if (
            not isinstance(mapping, dict)
            or set(mapping) - set(GAME_NAMES)
        ):
            raise ValueError(f"Invalid {mapping_key} object.")

        for name, enabled in mapping.items():
            if not isinstance(enabled, bool):
                raise ValueError(
                    f"{mapping_key}.{name} must be true or false."
                )

            updated[mapping_key][name] = enabled

    if "game_settings" in body:
        incoming = body["game_settings"]

        if (
            not isinstance(incoming, dict)
            or set(incoming) - set(GAME_NAMES)
        ):
            raise ValueError("Invalid game_settings object.")

        for name, patch in incoming.items():
            if not isinstance(patch, dict):
                raise ValueError(
                    f"game_settings.{name} must be an object."
                )

            allowed_game = {
                "enabled",
                "minimum_wager",
                "maximum_wager",
                "maximum_payout",
                "cooldown_seconds",
                "rules",
                "odds",
            }

            if set(patch) - allowed_game:
                raise ValueError(
                    f"Unknown setting for {name}."
                )

            target = updated["game_settings"][name]

            for key, value in patch.items():
                if key == "enabled":
                    if not isinstance(value, bool):
                        raise ValueError(
                            f"{name}.enabled must be true or false."
                        )

                elif key in INTEGER_BOUNDS:
                    value = _validate_integer(key, value)

                elif key in ("rules", "odds"):
                    if not isinstance(value, dict):
                        raise ValueError(
                            f"{name}.{key} must be an object."
                        )

                target[key] = value

    # Ensure each game's values are internally consistent.
    for name in GAME_NAMES:
        item = updated["game_settings"][name]

        if item["minimum_wager"] > item["maximum_wager"]:
            raise ValueError(
                f"{name}: minimum wager cannot exceed maximum wager."
            )

        if item["maximum_payout"] < 1:
            raise ValueError(
                f"{name}: maximum payout must be positive."
            )

        item["enabled"] = bool(
            updated["games"][name] and item["enabled"]
        )

    # Never allow these games into the streak system.
    updated["streak_games"]["crash"] = False
    updated["streak_games"]["higher_lower"] = False

    return updated


async def ensure_arcade_tables(conn):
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

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_arcade_admin_log (
            id BIGSERIAL PRIMARY KEY,
            actor_id BIGINT NOT NULL,
            action TEXT NOT NULL,
            details JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_onyx_arcade_admin_log_created
        ON onyx_arcade_admin_log(created_at DESC)
    """)


def register_arcade_routes(app, require_user, bot_owner_id):

    async def owner_id(request):
        uid = require_user(request)

        if not bot_owner_id or str(uid) != str(bot_owner_id):
            raise web.HTTPForbidden(
                text='{"error":"Only the ONYX owner can manage arcade controls."}',
                content_type="application/json",
            )

        return int(uid)

    async def get_config(request):
        await owner_id(request)

        async with request.app["db"].acquire() as conn:
            await ensure_arcade_tables(conn)

            row = await conn.fetchrow("""
                SELECT config, updated_by, updated_at
                FROM onyx_arcade_control
                WHERE id=1
            """)

        return web.json_response({
            "config": _config(row["config"]),
            "updated_by": (
                str(row["updated_by"])
                if row["updated_by"] else None
            ),
            "updated_at": (
                row["updated_at"].isoformat()
                if row["updated_at"] else None
            ),
        })

    async def update_config(request):
        actor = await owner_id(request)

        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"error": "Invalid JSON body."},
                status=400,
            )

        if not isinstance(body, dict):
            return web.json_response(
                {"error": "Expected a JSON object."},
                status=400,
            )

        try:
            async with request.app["db"].acquire() as conn:
                async with conn.transaction():
                    await ensure_arcade_tables(conn)

                    row = await conn.fetchrow("""
                        SELECT config
                        FROM onyx_arcade_control
                        WHERE id=1
                        FOR UPDATE
                    """)

                    updated = _merge_patch(
                        row["config"],
                        body,
                    )

                    await conn.execute("""
                        UPDATE onyx_arcade_control
                        SET config=$1::jsonb,
                            updated_by=$2,
                            updated_at=CURRENT_TIMESTAMP
                        WHERE id=1
                    """, json.dumps(updated), actor)

                    await conn.execute("""
                        INSERT INTO onyx_arcade_admin_log(
                            actor_id,
                            action,
                            details
                        )
                        VALUES (
                            $1,
                            'settings_updated',
                            $2::jsonb
                        )
                    """, actor, json.dumps({
                        "changed": body,
                        "schema_version": 2,
                    }))

        except ValueError as exc:
            return web.json_response(
                {"error": str(exc)},
                status=400,
            )

        return web.json_response({
            "ok": True,
            "config": updated,
        })

    async def active_streaks(request):
        await owner_id(request)

        async with request.app["db"].acquire() as conn:
            await ensure_arcade_tables(conn)

            rows = await conn.fetch("""
                SELECT
                    user_id,
                    streak_id,
                    pot,
                    streak_wins,
                    next_multiplier,
                    status,
                    current_game,
                    created_at,
                    updated_at
                FROM onyx_arcade_streaks
                WHERE status IN ('active', 'playing')
                ORDER BY updated_at DESC
                LIMIT 200
            """)

        return web.json_response({
            "streaks": [{
                "user_id": str(r["user_id"]),
                "streak_id": r["streak_id"],
                "pot": int(r["pot"]),
                "streak_wins": int(r["streak_wins"]),
                "next_multiplier": int(r["next_multiplier"]),
                "status": r["status"],
                "current_game": r["current_game"],
                "created_at": (
                    r["created_at"].isoformat()
                    if r["created_at"] else None
                ),
                "updated_at": (
                    r["updated_at"].isoformat()
                    if r["updated_at"] else None
                ),
            } for r in rows]
        })

    async def admin_logs(request):
        await owner_id(request)

        try:
            limit = min(
                max(int(request.query.get("limit", "50")), 1),
                200,
            )

            before = (
                int(request.query["before"])
                if request.query.get("before")
                else None
            )

        except ValueError:
            return web.json_response(
                {"error": "Invalid pagination values."},
                status=400,
            )

        async with request.app["db"].acquire() as conn:
            await ensure_arcade_tables(conn)

            if before:
                rows = await conn.fetch("""
                    SELECT id, actor_id, action, details, created_at
                    FROM onyx_arcade_admin_log
                    WHERE id<$1
                    ORDER BY id DESC
                    LIMIT $2
                """, before, limit)

            else:
                rows = await conn.fetch("""
                    SELECT id, actor_id, action, details, created_at
                    FROM onyx_arcade_admin_log
                    ORDER BY id DESC
                    LIMIT $1
                """, limit)

        return web.json_response({
            "logs": [{
                "id": int(r["id"]),
                "actor_id": str(r["actor_id"]),
                "action": r["action"],
                "details": r["details"],
                "created_at": (
                    r["created_at"].isoformat()
                    if r["created_at"] else None
                ),
            } for r in rows]
        })

    app.router.add_get(
        "/api/owner/arcade/config",
        get_config,
    )

    app.router.add_patch(
        "/api/owner/arcade/config",
        update_config,
    )

    app.router.add_get(
        "/api/owner/arcade/streaks",
        active_streaks,
    )

    app.router.add_get(
        "/api/owner/arcade/logs",
        admin_logs,
    )

    register_credit_ledger_routes(
        app,
        require_user,
        bot_owner_id,
    )
