
"""ONYX global player progression reset API.

Resets player-owned progression only. Protected catalogs, assets, settings,
permissions, infrastructure, and immutable transaction history are preserved.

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

# Every table and SQL statement below is explicitly allowlisted.
# Do not accept table names or SQL from an API request.

RESET_SCOPES = {
    "credits": {
        "label": "Credits Only",
        "tables": [
            "onyx_credit_wallet",
        ],
        "statements": [
            """
            UPDATE onyx_credit_wallet
            SET balance = 0,
                lifetime_earned = 0,
                lifetime_spent = 0
            """
        ],
    },

    "inventory": {
        "label": "Inventories Only",
        "tables": [
            "onyx_prestige_owned",
            "onyx_profile_equipped",
        ],
        "statements": [
            "DELETE FROM onyx_prestige_owned",
            """
            UPDATE onyx_profile_equipped
            SET frame_id = NULL,
                theme_id = NULL,
                emblem_id = NULL,
                effect_id = NULL,
                title_id = NULL,
                background_id = NULL,
                badge_id = NULL,
                frame_category = NULL
            """,
        ],
    },

    "levels": {
        "label": "Levels Only",
        "tables": [
            "onyx_global_levels",
            "onyx_xp_reward_claims",
            "onyx_xp_reward_limits",
            "onyx_xp_reward_events",
        ],
        "statements": [
            "DELETE FROM onyx_global_levels",
            "DELETE FROM onyx_xp_reward_claims",
            "DELETE FROM onyx_xp_reward_limits",
            "DELETE FROM onyx_xp_reward_events",
        ],
    },

    "achievements": {
        "label": "Achievements Only",
        "tables": [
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
        ],
        "statements": [
            "DELETE FROM onyx_user_achievements",
            "DELETE FROM onyx_achievement_metrics",
            "DELETE FROM onyx_achievement_unlocks",
            "DELETE FROM onyx_achievement_titles",
            "DELETE FROM onyx_achievement_equipped",
            "DELETE FROM onyx_achievement_seen_commands",
            "DELETE FROM onyx_achievement_seen_guilds",
            "DELETE FROM onyx_achievement_seen_days",
            "DELETE FROM onyx_achievement_secret_unlocks",
            "DELETE FROM onyx_achievement_secret_state",
            "DELETE FROM onyx_achievement_arcade_games",
        ],
    },

    "inventory_achievements": {
        "label": "Inventory & Achievement Wipe",
        "tables": [
            "onyx_prestige_owned",
            "onyx_profile_equipped",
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
        ],
        "statements": [
            "DELETE FROM onyx_prestige_owned",
            """
            UPDATE onyx_profile_equipped
            SET frame_id = NULL,
                theme_id = NULL,
                emblem_id = NULL,
                effect_id = NULL,
                title_id = NULL,
                background_id = NULL,
                badge_id = NULL,
                frame_category = NULL
            """,
            "DELETE FROM onyx_user_achievements",
            "DELETE FROM onyx_achievement_metrics",
            "DELETE FROM onyx_achievement_unlocks",
            "DELETE FROM onyx_achievement_titles",
            "DELETE FROM onyx_achievement_equipped",
            "DELETE FROM onyx_achievement_seen_commands",
            "DELETE FROM onyx_achievement_seen_guilds",
            "DELETE FROM onyx_achievement_seen_days",
            "DELETE FROM onyx_achievement_secret_unlocks",
            "DELETE FROM onyx_achievement_secret_state",
            "DELETE FROM onyx_achievement_arcade_games",
        ],
    },

    "everything": {
        "label": "Wipe Everything",
        "tables": [
            "onyx_credit_wallet",
            "onyx_prestige_wallet",
            "onyx_prestige_owned",
            "onyx_profile_equipped",
            "onyx_global_levels",
            "onyx_xp_reward_claims",
            "onyx_xp_reward_limits",
            "onyx_xp_reward_events",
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
        ],
        "statements": [
            """
            UPDATE onyx_credit_wallet
            SET balance = 0,
                lifetime_earned = 0,
                lifetime_spent = 0
            """,
            "UPDATE onyx_prestige_wallet SET tokens = 0",
            "DELETE FROM onyx_prestige_owned",
            """
            UPDATE onyx_profile_equipped
            SET frame_id = NULL,
                theme_id = NULL,
                emblem_id = NULL,
                effect_id = NULL,
                title_id = NULL,
                background_id = NULL,
                badge_id = NULL,
                frame_category = NULL
            """,
            "DELETE FROM onyx_global_levels",
            "DELETE FROM onyx_xp_reward_claims",
            "DELETE FROM onyx_xp_reward_limits",
            "DELETE FROM onyx_xp_reward_events",
            "DELETE FROM onyx_user_achievements",
            "DELETE FROM onyx_achievement_metrics",
            "DELETE FROM onyx_achievement_unlocks",
            "DELETE FROM onyx_achievement_titles",
            "DELETE FROM onyx_achievement_equipped",
            "DELETE FROM onyx_achievement_seen_commands",
            "DELETE FROM onyx_achievement_seen_guilds",
            "DELETE FROM onyx_achievement_seen_days",
            "DELETE FROM onyx_achievement_secret_unlocks",
            "DELETE FROM onyx_achievement_secret_state",
            "DELETE FROM onyx_achievement_arcade_games",
        ],
    },
}


async def ensure_reset_tables(conn):
    """Create reset preview and audit tables if they do not exist."""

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


async def table_exists(conn, table_name):
    """Check a known allowlisted table without assuming deployment schema."""

    return bool(await conn.fetchval(
        "SELECT to_regclass($1) IS NOT NULL",
        f"public.{table_name}",
    ))


async def get_table_counts(conn, table_names):
    """Return row counts for tables that exist."""

    counts = {}

    for table_name in table_names:
        if not await table_exists(conn, table_name):
            counts[table_name] = None
            continue

        # table_name comes exclusively from RESET_SCOPES.
        result = await conn.fetchval(
            f'SELECT COUNT(*) FROM "{table_name}"'
        )
        counts[table_name] = int(result or 0)

    return counts


async def execute_scope(conn, scope):
    """Execute one allowlisted scope. Caller must own a transaction."""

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


def register_reset_routes(app, require_user, bot_owner_id):
    """Register owner-only global reset endpoints."""

    def require_owner(request):
        user_id = require_user(request)

        if not bot_owner_id or str(user_id) != str(bot_owner_id):
            raise web.HTTPForbidden(
                text='{"error":"Only the ONYX owner can perform global resets."}',
                content_type="application/json",
            )

        return int(user_id)

    async def create_preview(request):
        owner_id = require_owner(request)

        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"error": "A valid JSON request body is required."},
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
                "This affects global player progression across ONYX. "
                "Protected catalogs, assets, settings, and transaction "
                "history are not deleted."
            ),
        })

    async def execute_preview(request):
        owner_id = require_owner(request)

        try:
            body = await request.json()
        except Exception:
            return web.json_response(
                {"error": "A valid JSON request body is required."},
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

            try:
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
                            {"error": "This preview belongs to another owner session."},
                            status=403,
                        )

                    if preview["executed_at"] is not None:
                        return web.json_response(
                            {"error": "This preview has already been used."},
                            status=409,
                        )

                    if preview["expires_at"] <= datetime.now(timezone.utc):
                        return web.json_response(
                            {"error": "This preview has expired. Create a new preview."},
                            status=410,
                        )

                    scope = preview["scope"]

                    if scope not in RESET_SCOPES:
                        return web.json_response(
                            {"error": "The stored reset scope is invalid."},
                            status=400,
                        )

                    # Recount inside the execution transaction.
                    # These are the counts immediately before the reset.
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

            except Exception:
                # PostgreSQL rolls back the entire reset transaction.
                raise

        return web.json_response({
            "success": True,
            "message": "The selected global player progression reset completed.",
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
