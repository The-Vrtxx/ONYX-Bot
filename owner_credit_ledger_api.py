
"""ONYX owner-only bot credit earnings and arcade ledger.

The website tracker displays earnings since the latest tracker reset.
Original onyx_credit_transactions rows are never deleted by this API.
"""

from datetime import datetime, timezone

from aiohttp import web


BOT_REWARD_SOURCES = {
    "reward_daily",
    "reward_weekly",
    "reward_work",
    "reward_beg",
}

ARCADE_PAYOUT_SOURCES = {
    "blackjack_payout",
    "slots_payout",
    "dice_payout",
    "betflip_payout",
    "arcade_streak",
}

ARCADE_RETURN_SOURCES = {
    "blackjack_push",
    "slots_push",
    "dice_push",
    "betflip_push",
}

ALL_LEDGER_SOURCES = (
    BOT_REWARD_SOURCES
    | ARCADE_PAYOUT_SOURCES
    | ARCADE_RETURN_SOURCES
)


async def ensure_tracker_state(conn):
    """Ensure the tracker baseline exists without hiding old transactions."""

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_credit_tracker_state (
            id SMALLINT PRIMARY KEY CHECK (id = 1),
            reset_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # A newly installed tracker must include existing transaction history.
    # The reset API replaces this baseline when Credits are reset.
    await conn.execute("""
        INSERT INTO onyx_credit_tracker_state (id, reset_at)
        VALUES (1, '1970-01-01 00:00:00+00'::timestamptz)
        ON CONFLICT (id) DO NOTHING
    """)

    reset_at = await conn.fetchval("""
        SELECT reset_at
        FROM onyx_credit_tracker_state
        WHERE id = 1
    """)

    return reset_at or datetime(1970, 1, 1, tzinfo=timezone.utc)


def _summary_values(row):
    return {
        "total_earned": int(row["total_earned"] or 0),
        "transaction_count": int(row["transaction_count"] or 0),
    }


def register_credit_ledger_routes(app, require_user, bot_owner_id):

    async def require_owner(request):
        user_id = require_user(request)

        if not bot_owner_id or str(user_id) != str(bot_owner_id):
            raise web.HTTPForbidden(
                text='{"error":"Only the ONYX owner can access this ledger."}',
                content_type="application/json",
            )

        try:
            return int(user_id)
        except (TypeError, ValueError):
            raise web.HTTPForbidden(
                text='{"error":"Owner identity could not be verified."}',
                content_type="application/json",
            )

    async def summary(request):
        await require_owner(request)

        async with request.app["db"].acquire() as conn:
            reset_at = await ensure_tracker_state(conn)

            row = await conn.fetchrow("""
                SELECT
                    COUNT(*) AS transaction_count,
                    COUNT(DISTINCT user_id) AS users_rewarded,
                    COALESCE(SUM(amount), 0) AS total_earned
                FROM onyx_credit_transactions
                WHERE transaction_type = 'earn'
                  AND source = ANY($1::text[])
                  AND amount > 0
                  AND created_at >= $2
            """, list(ALL_LEDGER_SOURCES), reset_at)

            by_source = await conn.fetch("""
                SELECT
                    source,
                    COUNT(*) AS transaction_count,
                    COALESCE(SUM(amount), 0) AS total_earned
                FROM onyx_credit_transactions
                WHERE transaction_type = 'earn'
                  AND source = ANY($1::text[])
                  AND amount > 0
                  AND created_at >= $2
                GROUP BY source
                ORDER BY total_earned DESC
            """, list(ALL_LEDGER_SOURCES), reset_at)

            rewards = await conn.fetchrow("""
                SELECT
                    COUNT(*) AS transaction_count,
                    COALESCE(SUM(amount), 0) AS total_earned
                FROM onyx_credit_transactions
                WHERE transaction_type = 'earn'
                  AND source = ANY($1::text[])
                  AND amount > 0
                  AND created_at >= $2
            """, list(BOT_REWARD_SOURCES), reset_at)

            arcade = await conn.fetchrow("""
                SELECT
                    COUNT(*) AS transaction_count,
                    COALESCE(SUM(amount), 0) AS total_earned
                FROM onyx_credit_transactions
                WHERE transaction_type = 'earn'
                  AND source = ANY($1::text[])
                  AND amount > 0
                  AND created_at >= $2
            """, list(ARCADE_PAYOUT_SOURCES), reset_at)

            returns = await conn.fetchrow("""
                SELECT
                    COUNT(*) AS transaction_count,
                    COALESCE(SUM(amount), 0) AS total_returned
                FROM onyx_credit_transactions
                WHERE transaction_type = 'earn'
                  AND source = ANY($1::text[])
                  AND amount > 0
                  AND created_at >= $2
            """, list(ARCADE_RETURN_SOURCES), reset_at)

        return web.json_response({
            "total_earned": int(row["total_earned"] or 0),
            "transaction_count": int(row["transaction_count"] or 0),
            "users_rewarded": int(row["users_rewarded"] or 0),
            "rewards": _summary_values(rewards),
            "arcade": _summary_values(arcade),
            "returns": {
                "total_returned": int(returns["total_earned"] or 0),
                "transaction_count": int(
                    returns["transaction_count"] or 0
                ),
            },
            "sources": [
                {
                    "source": item["source"],
                    "transaction_count": int(
                        item["transaction_count"] or 0
                    ),
                    "total_earned": int(item["total_earned"] or 0),
                }
                for item in by_source
            ],
            "tracker_reset_at": reset_at.isoformat(),
            "ledger_history_preserved": True,
        })

    async def transactions(request):
        await require_owner(request)

        try:
            limit = max(
                1,
                min(int(request.query.get("limit", "50")), 100),
            )

            before_value = request.query.get("before")
            before = int(before_value) if before_value else None

            user_id = request.query.get("user_id", "").strip()
            source = request.query.get("source", "").strip().lower()
            search = request.query.get("search", "").strip()

            if user_id and not user_id.isdigit():
                raise ValueError()

            if source and source not in ALL_LEDGER_SOURCES:
                raise ValueError()

            if before is not None and before < 1:
                raise ValueError()

            if len(search) > 100:
                raise ValueError()

        except (TypeError, ValueError):
            return web.json_response(
                {"error": "Invalid ledger filters."},
                status=400,
            )

        async with request.app["db"].acquire() as conn:
            reset_at = await ensure_tracker_state(conn)

            conditions = [
                "t.transaction_type = 'earn'",
                "t.source = ANY($1::text[])",
                "t.amount > 0",
                "t.created_at >= $2",
            ]

            values = [
                list(ALL_LEDGER_SOURCES),
                reset_at,
            ]

            def add_condition(condition, value):
                values.append(value)
                placeholder = f"${len(values)}"
                conditions.append(condition.replace("?", placeholder))

            if before is not None:
                add_condition("t.id < ?", before)

            if user_id:
                add_condition("t.user_id = ?", int(user_id))

            if source:
                add_condition("t.source = ?", source)

            if search:
                values.append("%" + search.lower() + "%")
                search_placeholder = f"${len(values)}"

                values.append(search)
                id_placeholder = f"${len(values)}"

                conditions.append(
                    "("
                    f"LOWER(COALESCE(p.display_name, '')) "
                    f"LIKE {search_placeholder} "
                    f"OR LOWER(COALESCE(p.username, '')) "
                    f"LIKE {search_placeholder} "
                    f"OR CAST(t.user_id AS TEXT) = {id_placeholder}"
                    ")"
                )

            where_clause = " AND ".join(conditions)

            values.append(limit + 1)
            limit_placeholder = f"${len(values)}"

            query = f"""
                SELECT
                    t.id,
                    t.user_id,
                    t.amount,
                    t.balance_after,
                    t.source,
                    t.description,
                    t.created_at,
                    p.display_name,
                    p.username
                FROM onyx_credit_transactions t
                LEFT JOIN onyx_discord_user_profiles p
                    ON p.user_id = t.user_id
                WHERE {where_clause}
                ORDER BY t.id DESC
                LIMIT {limit_placeholder}
            """

            rows = await conn.fetch(query, *values)

        has_more = len(rows) > limit
        rows = rows[:limit]

        items = []

        for row in rows:
            items.append({
                "id": int(row["id"]),
                "user_id": str(row["user_id"]),
                "display_name": row["display_name"] or None,
                "username": row["username"] or None,
                "amount": int(row["amount"]),
                "balance_after": int(row["balance_after"]),
                "source": row["source"],
                "description": row["description"] or "",
                "created_at": (
                    row["created_at"].isoformat()
                    if row["created_at"] else None
                ),
            })

        return web.json_response({
            "transactions": items,
            "has_more": has_more,
            "next_before": (
                items[-1]["id"] if has_more and items else None
            ),
            "tracker_reset_at": reset_at.isoformat(),
            "ledger_history_preserved": True,
        })

    app.router.add_get(
        "/api/owner/credits/summary",
        summary,
    )

    app.router.add_get(
        "/api/owner/credits/transactions",
        transactions,
    )
