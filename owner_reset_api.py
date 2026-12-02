
"""ONYX global player progression reset API.

Resets player-owned progression only. Protected catalogs, assets, settings,
permissions, infrastructure, immutable credit transactions, and active
arcade streak pots are preserved.

All reset executions require:
1. An owner-created preview.
2. A matching typed confirmation.
3. A valid, unexpired preview token.
4. A single PostgreSQL transaction.
"""

import json
import secrets
from datetime import datetime, timedelta, timezone

from aiohttp import web


PREVIEW_LIFETIME_MINUTES = 15
CONFIRMATION_TEXT = "RESET ONYX PROGRESSION"


CREDIT_RESET_SQL = """
    UPDATE onyx_credit_wallet
    SET credits = 0,
        lifetime_earned = 0,
        lifetime_spent = 0,
        updated_at = CURRENT_TIMESTAMP
"""

PROFILE_RESET_SQL = """
    UPDATE onyx_profile_equipped
    SET frame_id = 'default',
        theme_id = 'onyx',
        emblem_id = 'default',
        effect_id = 'none',
        title_id = NULL,
        background_id = 'default',
        badge_id = 'default',
        frame_category = 'frame'
"""

TRACKER_RESET_SQL = """
    INSERT INTO onyx_credit_tracker_state (id, reset_at)
    VALUES (1, CURRENT_TIMESTAMP)
    ON CONFLICT (id)
    DO UPDATE SET reset_at = CURRENT_TIMESTAMP
"""


ACHIEVEMENT_TABLES = [
    "onyx_user_achievements",
    "onyx_achievement_metrics",
    "onyx_achievement_unlocks",
    "onyx_achievement_titles",
    "onyx_achievement_equipped",
    "onyx_achievement_seen_commands",
    "onyx_achievement_seen_guilds",
    "onyx_achievement_seen_days",
    "onyx_achievement_secret_unlocks",
    "onyx_achievement_secret_state",
    "onyx_achievement_arcade_games",
]

ACHIEVEMENT_STATEMENTS = [
    f"DELETE FROM {table}"
    for table in ACHIEVEMENT_TABLES
]


INVENTORY_TABLES = [
    "onyx_prestige_owned",
    "onyx_profile_equipped",
]

INVENTORY_STATEMENTS = [
    "DELETE FROM onyx_prestige_owned",
    PROFILE_RESET_SQL,
]


LEVEL_TABLES = [
    "onyx_prestige_wallet",
    "onyx_global_levels",
    "onyx_xp_reward_claims",
    "onyx_xp_reward_limits",
    "onyx_xp_reward_events",
]

LEVEL_STATEMENTS = [
    "UPDATE onyx_prestige_wallet SET tokens = 0",
    "DELETE FROM onyx_global_levels",
    "DELETE FROM onyx_xp_reward_claims",
    "DELETE FROM onyx_xp_reward_limits",
    "DELETE FROM onyx_xp_reward_events",
]


CREDIT_TABLES = [
    "onyx_credit_wallet",
    "onyx_credit_tracker_state",
]

CREDIT_STATEMENTS = [
    CREDIT_RESET_SQL,
    TRACKER_RESET_SQL,
]


ARCADE_TABLES = [
    "onyx_arcade_rounds",
]

ARCADE_STATEMENTS = [
    "DELETE FROM onyx_arcade_rounds",
]


RESET_SCOPES = {
    "credits": {
        "label": "Credits & Earnings Tracker",
        "tables": CREDIT_TABLES,
        "statements": CREDIT_STATEMENTS,
    },

    "inventory": {
        "label": "Rank Card Inventories",
        "tables": INVENTORY_TABLES,
        "statements": INVENTORY_STATEMENTS,
    },

    "levels": {
        "label": "Levels, Prestige & Prestige Tokens",
        "tables": LEVEL_TABLES,
        "statements": LEVEL_STATEMENTS,
    },

    "arcade": {
        "label": "Arcade Statistics",
        "tables": ARCADE_TABLES,
        "statements": ARCADE_STATEMENTS,
    },

    "achievements": {
        "label": "Achievements Only",
        "tables": ACHIEVEMENT_TABLES,
        "statements": ACHIEVEMENT_STATEMENTS,
    },

    "inventory_achievements": {
        "label": "Inventory & Achievement Wipe",
        "tables": INVENTORY_TABLES + ACHIEVEMENT_TABLES,
        "statements": INVENTORY_STATEMENTS + ACHIEVEMENT_STATEMENTS,
    },

    "everything": {
        "label": "Wipe All Player Progression",
        "tables": (
            CREDIT_TABLES
            + INVENTORY_TABLES
            + LEVEL_TABLES
            + ARCADE_TABLES
            + ACHIEVEMENT_TABLES
        ),
        "statements": (
            CREDIT_STATEMENTS
            + INVENTORY_STATEMENTS
            + LEVEL_STATEMENTS
            + ARCADE_STATEMENTS
            + ACHIEVEMENT_STATEMENTS
        ),
    },
}


def validate_scope_definitions():
    """Catch mismatched table and SQL lists before registering routes."""

    for scope, definition in RESET_SCOPES.items():
        if len(definition["tables"]) != len(definition["statements"]):
            raise RuntimeError(
                f"ONYX reset scope '{scope}' has mismatched tables "
                "and SQL statements."
            )

        if len(set(definition["tables"])) != len(definition["tables"]):
            raise RuntimeError(
                f"ONYX reset scope '{scope}' contains duplicate tables."
            )


validate_scope_definitions()


async def ensure_reset_tables(conn):
    """Create reset preview, audit, and tracker-state tables."""

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_reset_previews (
            preview_id TEXT PRIMARY KEY,
            actor_id BIGINT NOT NULL,
            scope TEXT NOT NULL,
            counts_json TEXT NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMPTZ NOT NULL,
            executed_at TIMESTAMPTZ
        )
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_reset_audit (
            id BIGSERIAL PRIMARY KEY,
            actor_id BIGINT NOT NULL,
            scope TEXT NOT NULL,
            scope_label TEXT NOT NULL,
            counts_json TEXT NOT NULL DEFAULT '{}',
            executed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # This is a display baseline, not the transaction ledger.
    # The underlying onyx_credit_transactions records are preserved.
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_credit_tracker_state (
            id SMALLINT PRIMARY KEY CHECK (id = 1),
            reset_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)


async def table_exists(conn, table_name):
    """Check whether an allowlisted table exists in the public schema."""

    return bool(
        await conn.fetchval(
            "SELECT to_regclass($1) IS NOT NULL",
            f"public.{table_name}",
        )
    )


async def get_table_counts(conn, table_names):
    """Return row counts for existing tables."""

    counts = {}

    for table_name in table_names:
        if not await table_exists(conn, table_name):
            counts[table_name] = None
            continue

        result = await conn.fetchval(
            f'SELECT COUNT(*) FROM public."{table_name}"'
        )

        counts[table_name] = int(result or 0)

    return counts


async def execute_scope(conn, scope):
    """Execute one allowlisted scope inside the caller's transaction."""

    definition = RESET_SCOPES[scope]
    results = {}

    for table_name, statement in zip(
        definition["tables"],
        definition["statements"],
    ):
        if not await table_exists(conn, table_name):
            results[table_name] = "skipped_missing_table"
            continue

        status = await conn.execute(statement)
        results[table_name] = status

    return results


def parse_request_body(body):
    """Return a dictionary or None for invalid request JSON."""

    return body if isinstance(body, dict) else None


def register_reset_routes(app, require_user, bot_owner_id):
    """Register owner-only global reset endpoints."""

    def require_owner(request):
        user_id = require_user(request)

        if not bot_owner_id or str(user_id) != str(bot_owner_id):
            raise web.HTTPForbidden(
                text='{"error":"Only the ONYX owner can perform global resets."}',
                content_type="application/json",
            )

        try:
            return int(user_id)
        except (TypeError, ValueError):
            raise web.HTTPForbidden(
                text='{"error":"Owner identity could not be verified."}',
                content_type="application/json",
            )

    async def create_preview(request):
        owner_id = require_owner(request)

        try:
            body = parse_request_body(await request.json())
        except Exception:
            body = None

        if body is None:
            return web.json_response(
                {"error": "A valid JSON object is required."},
                status=400,
            )

        scope = str(body.get("scope", "")).strip().lower()

        if scope not in RESET_SCOPES:
            return web.json_response(
                {
                    "error": "Invalid reset scope.",
                    "available_scopes": list(RESET_SCOPES.keys()),
                },
                status=400,
            )

        preview_id = secrets.token_urlsafe(24)

        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=PREVIEW_LIFETIME_MINUTES
        )

        async with request.app["db"].acquire() as conn:
            await ensure_reset_tables(conn)

            counts = await get_table_counts(
                conn,
                RESET_SCOPES[scope]["tables"],
            )

            await conn.execute("""
                INSERT INTO onyx_reset_previews (
                    preview_id,
                    actor_id,
                    scope,
                    counts_json,
                    expires_at
                )
                VALUES ($1, $2, $3, $4, $5)
            """,
                preview_id,
                owner_id,
                scope,
                json.dumps(counts),
                expires_at,
            )

        return web.json_response({
            "success": True,
            "preview_id": preview_id,
            "scope": scope,
            "label": RESET_SCOPES[scope]["label"],
            "counts": counts,
            "expires_at": expires_at.isoformat(),
            "confirmation_required": CONFIRMATION_TEXT,
            "warning": (
                "This affects global player data. Protected catalogs, "
                "assets, settings, permissions, reset audit history, "
                "immutable credit transactions, and active arcade "
                "streak pots are preserved."
            ),
        })

    async def execute_preview(request):
        owner_id = require_owner(request)

        try:
            body = parse_request_body(await request.json())
        except Exception:
            body = None

        if body is None:
            return web.json_response(
                {"error": "A valid JSON object is required."},
                status=400,
            )

        preview_id = str(body.get("preview_id", "")).strip()
        confirmation = str(body.get("confirmation", "")).strip()

        if not preview_id:
            return web.json_response(
                {"error": "A preview_id is required."},
                status=400,
            )

        if confirmation != CONFIRMATION_TEXT:
            return web.json_response(
                {
                    "error": "Confirmation text does not match.",
                    "required_confirmation": CONFIRMATION_TEXT,
                },
                status=400,
            )

        async with request.app["db"].acquire() as conn:
            await ensure_reset_tables(conn)

            async with conn.transaction():
                preview = await conn.fetchrow("""
                    SELECT preview_id, actor_id, scope,
                           counts_json, expires_at, executed_at
                    FROM onyx_reset_previews
                    WHERE preview_id = $1
                    FOR UPDATE
                """, preview_id)

                if preview is None:
                    return web.json_response(
                        {"error": "Reset preview not found."},
                        status=404,
                    )

                if int(preview["actor_id"]) != owner_id:
                    return web.json_response(
                        {
                            "error": (
                                "This preview belongs to another "
                                "owner session."
                            )
                        },
                        status=403,
                    )

                if preview["executed_at"] is not None:
                    return web.json_response(
                        {"error": "This preview has already been used."},
                        status=409,
                    )

                if preview["expires_at"] <= datetime.now(timezone.utc):
                    return web.json_response(
                        {
                            "error": (
                                "This preview has expired. "
                                "Create a new preview."
                            )
                        },
                        status=410,
                    )

                scope = preview["scope"]

                if scope not in RESET_SCOPES:
                    return web.json_response(
                        {"error": "The stored reset scope is invalid."},
                        status=400,
                    )

                counts = await get_table_counts(
                    conn,
                    RESET_SCOPES[scope]["tables"],
                )

                results = await execute_scope(conn, scope)

                await conn.execute("""
                    INSERT INTO onyx_reset_audit (
                        actor_id,
                        scope,
                        scope_label,
                        counts_json
                    )
                    VALUES ($1, $2, $3, $4)
                """,
                    owner_id,
                    scope,
                    RESET_SCOPES[scope]["label"],
                    json.dumps({
                        "before": counts,
                        "results": results,
                    }),
                )

                await conn.execute("""
                    UPDATE onyx_reset_previews
                    SET executed_at = CURRENT_TIMESTAMP
                    WHERE preview_id = $1
                """, preview_id)

        return web.json_response({
            "success": True,
            "message": (
                "The selected global player progression reset completed."
            ),
            "scope": scope,
            "label": RESET_SCOPES[scope]["label"],
            "counts_before_reset": counts,
            "results": results,
            "audit_logged": True,
        })

    async def reset_history(request):
        require_owner(request)

        async with request.app["db"].acquire() as conn:
            await ensure_reset_tables(conn)

            rows = await conn.fetch("""
                SELECT id, actor_id, scope, scope_label,
                       counts_json, executed_at
                FROM onyx_reset_audit
                ORDER BY executed_at DESC
                LIMIT 100
            """)

        history = []

        for row in rows:
            try:
                counts = json.loads(row["counts_json"] or "{}")
            except (TypeError, ValueError):
                counts = {}

            history.append({
                "id": int(row["id"]),
                "actor_id": str(row["actor_id"]),
                "scope": row["scope"],
                "label": row["scope_label"],
                "counts": counts,
                "executed_at": (
                    row["executed_at"].isoformat()
                    if row["executed_at"] else None
                ),
            })

        return web.json_response({
            "history": history,
        })

    app.router.add_post(
        "/api/owner/reset/preview",
        create_preview,
    )

    app.router.add_post(
        "/api/owner/reset/execute",
        execute_preview,
    )

    app.router.add_get(
        "/api/owner/reset/history",
        reset_history,
    )
