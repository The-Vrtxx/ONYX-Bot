
"""Website API for ONYX achievements.

The bot remains responsible for tracking progress, unlocking achievements,
granting rewards, and sending private Discord unlock notifications.

The website can read member progress, reveal progressive secret hints,
and equip titles that members have already earned.
"""

from aiohttp import web

from cogs.achievements.definitions import ACHIEVEMENTS
from cogs.achievements.secret_definitions import SECRET_ACHIEVEMENTS


MAX_SECRET_HINTS = 3


async def ensure_achievement_tables(pool):
    """Create achievement tables without deleting existing member data."""

    statements = [
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_metrics (
            user_id BIGINT NOT NULL,
            metric TEXT NOT NULL,
            value BIGINT NOT NULL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, metric)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_unlocks (
            user_id BIGINT NOT NULL,
            achievement_id TEXT NOT NULL,
            unlocked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            reward_paid BIGINT NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'automatic',
            PRIMARY KEY (user_id, achievement_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_titles (
            user_id BIGINT NOT NULL,
            title TEXT NOT NULL,
            source_achievement TEXT NOT NULL,
            unlocked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, title)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_equipped (
            user_id BIGINT PRIMARY KEY,
            title TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_secret_unlocks (
            user_id BIGINT NOT NULL,
            secret_id TEXT NOT NULL,
            unlocked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            source TEXT NOT NULL DEFAULT 'discovery',
            PRIMARY KEY (user_id, secret_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS onyx_achievement_secret_hints (
            user_id BIGINT NOT NULL,
            secret_id TEXT NOT NULL,
            hint_level INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, secret_id)
        )
        """,
    ]

    async with pool.acquire() as conn:
        for statement in statements:
            await conn.execute(statement)


def category_name(category):
    names = {
        "arcade": "Arcade",
        "community": "Community",
        "exploration": "Exploration",
        "progression": "Progression",
        "social": "Social & Fun",
    }

    return names.get(
        category,
        category.replace("_", " ").title(),
    )


def build_secret_entries(secret_unlocks, hint_rows):
    """Build secret cards without exposing locked secret identities."""

    unlocked = {
        row["secret_id"]: row
        for row in secret_unlocks
    }

    hint_levels = {
        row["secret_id"]: int(row["hint_level"] or 0)
        for row in hint_rows
    }

    entries = []

    # Stable ordering allows the website to refer to a secret by slot.
    # Locked secret IDs and definitions are never sent to the browser.
    for slot, (secret_id, definition) in enumerate(
        SECRET_ACHIEVEMENTS.items(),
        start=1,
    ):
        unlocked_row = unlocked.get(secret_id)

        if unlocked_row:
            entries.append({
                "slot": slot,
                "unlocked": True,
                "name": definition.get("name", "Secret Discovered"),
                "description": definition.get("description", ""),
                "icon": definition.get("icon", "🕵️"),
                "title_reward": definition.get("title"),
                "unlocked_at": unlocked_row["unlocked_at"],
                "source": unlocked_row["source"],
                "hint_level": MAX_SECRET_HINTS,
                "hints": [],
                "next_hint_available": False,
            })

            continue

        hint_level = min(
            MAX_SECRET_HINTS,
            max(0, hint_levels.get(secret_id, 0)),
        )

        all_hints = definition.get("hints", [])
        revealed_hints = all_hints[:hint_level]

        entries.append({
            "slot": slot,
            "unlocked": False,
            "name": None,
            "description": None,
            "icon": "🔒",
            "title_reward": None,
            "unlocked_at": None,
            "source": None,
            "hint_level": hint_level,
            "hints": revealed_hints,
            "next_hint_available": (
                hint_level < min(MAX_SECRET_HINTS, len(all_hints))
            ),
        })

    return entries


async def get_achievement_data(pool, user_id):
    """Build the authenticated member's achievement dashboard data."""

    await ensure_achievement_tables(pool)

    async with pool.acquire() as conn:
        metric_rows = await conn.fetch(
            """
            SELECT metric, value
            FROM onyx_achievement_metrics
            WHERE user_id = $1
            """,
            user_id,
        )

        unlock_rows = await conn.fetch(
            """
            SELECT achievement_id, unlocked_at, reward_paid, source
            FROM onyx_achievement_unlocks
            WHERE user_id = $1
            ORDER BY unlocked_at DESC
            """,
            user_id,
        )

        title_rows = await conn.fetch(
            """
            SELECT title, source_achievement, unlocked_at
            FROM onyx_achievement_titles
            WHERE user_id = $1
            ORDER BY unlocked_at ASC
            """,
            user_id,
        )

        equipped_row = await conn.fetchrow(
            """
            SELECT title
            FROM onyx_achievement_equipped
            WHERE user_id = $1
            """,
            user_id,
        )

        secret_rows = await conn.fetch(
            """
            SELECT secret_id, unlocked_at, source
            FROM onyx_achievement_secret_unlocks
            WHERE user_id = $1
            ORDER BY unlocked_at DESC
            """,
            user_id,
        )

        hint_rows = await conn.fetch(
            """
            SELECT secret_id, hint_level
            FROM onyx_achievement_secret_hints
            WHERE user_id = $1
            """,
            user_id,
        )

    metrics = {
        row["metric"]: int(row["value"])
        for row in metric_rows
    }

    unlocks = {
        row["achievement_id"]: row
        for row in unlock_rows
    }

    achievements = []

    for achievement_id, definition in ACHIEVEMENTS.items():
        metric = definition.get("metric", "")
        target = int(definition.get("target", 0) or 0)
        progress = int(metrics.get(metric, 0))

        extra_metric = definition.get("extra_metric")
        extra_target = int(
            definition.get("extra_target", 0) or 0
        )

        extra_progress = None
        extra_complete = True

        if extra_metric:
            extra_progress = int(metrics.get(extra_metric, 0))
            extra_complete = extra_progress >= extra_target

        unlocked_row = unlocks.get(achievement_id)
        unlocked = unlocked_row is not None

        achievements.append({
            "id": achievement_id,
            "name": definition.get("name", achievement_id),
            "description": definition.get("description", ""),
            "category": definition.get("category", "other"),
            "category_name": category_name(
                definition.get("category", "other")
            ),
            "tier": definition.get("tier", "Bronze"),
            "icon": definition.get("icon", "🏆"),
            "metric": metric,
            "progress": min(progress, target) if target else progress,
            "current": progress,
            "target": target,
            "percentage": (
                min(100, round((progress / target) * 100))
                if target > 0 else 0
            ),
            "extra_metric": extra_metric,
            "extra_current": extra_progress,
            "extra_target": extra_target if extra_metric else None,
            "extra_complete": extra_complete,
            "unlocked": unlocked,
            "unlocked_at": (
                unlocked_row["unlocked_at"]
                if unlocked_row else None
            ),
            "reward": int(definition.get("reward", 0) or 0),
            "reward_paid": (
                int(unlocked_row["reward_paid"])
                if unlocked_row else 0
            ),
            "source": (
                unlocked_row["source"]
                if unlocked_row else None
            ),
            "title_reward": definition.get("title"),
        })

    secrets = build_secret_entries(secret_rows, hint_rows)

    unlocked_secrets = sum(
        1 for secret in secrets if secret["unlocked"]
    )

    titles = [
        {
            "title": row["title"],
            "source_achievement": row["source_achievement"],
            "unlocked_at": row["unlocked_at"],
        }
        for row in title_rows
    ]

    # Count only the original visible achievements.
    # Achievement #101 must not inflate the original collection total.
    unlocked_count = sum(
        1 for achievement_id in ACHIEVEMENTS
        if achievement_id in unlocks
    )
    total_count = len(ACHIEVEMENTS)

    # Achievement #101 is tracked separately from the original 100.
    absolute_row = unlocks.get("absolute_101")
    regular_unlocked = unlocked_count
    secret_total = len(SECRET_ACHIEVEMENTS)

    return {
        "success": True,
        "user_id": str(user_id),

        "summary": {
            "unlocked": unlocked_count,
            "total": total_count,
            "locked": max(0, total_count - unlocked_count),
            "percentage": (
                round((unlocked_count / total_count) * 100)
                if total_count else 0
            ),
            "secret_unlocked": unlocked_secrets,
            "secret_total": secret_total,
            "secret_locked": max(
                0,
                secret_total - unlocked_secrets,
            ),
            "titles_earned": len(titles),
        },

        "achievements": achievements,
        "secrets": secrets,
        "titles": titles,

        "absolute": {
            "id": "absolute_101",
            "number": 101,
            "name": "ONYX: THE ABSOLUTE",
            "title_reward": "The Eternal Sovereign",
            "unlocked": absolute_row is not None,
            "unlocked_at": (
                absolute_row["unlocked_at"]
                if absolute_row else None
            ),
            "regular_unlocked": regular_unlocked,
            "regular_total": total_count,
            "secret_unlocked": unlocked_secrets,
            "secret_total": secret_total,
            "total_required": total_count + secret_total,
            "total_unlocked": regular_unlocked + unlocked_secrets,
            "rewards": [
                {
                    "category": "emblem",
                    "item_id": "absolute_emblem",
                    "name": "The Absolute Emblem",
                },
                {
                    "category": "effect",
                    "item_id": "absolute_aura",
                    "name": "The Absolute Aura",
                },
                {
                    "category": "badge",
                    "item_id": "absolute_badge",
                    "name": "The Absolute Badge",
                },
            ],
        },

        "equipped_title": (
            equipped_row["title"]
            if equipped_row else None
        ),

        "metrics": metrics,

        # Daily challenges remain a separate future feature.
        "challenges": [],
    }


async def achievements_me(request):
    """GET /api/achievements/me"""

    user_id = request.get("achievement_require_user")

    if user_id is None:
        raise web.HTTPUnauthorized(
            text="You must sign in with Discord."
        )

    pool = request.app["db"]

    data = await get_achievement_data(
        pool,
        int(user_id),
    )

    return web.json_response(data)


async def reveal_secret_hint(request):
    """POST /api/achievements/secret-hint

    Accepts a secret slot number, not a secret ID.
    Reveals one hint at a time and remembers the member's hint level.
    """

    user_id = request.get("achievement_require_user")

    if user_id is None:
        raise web.HTTPUnauthorized(
            text="You must sign in with Discord."
        )

    try:
        body = await request.json()
    except Exception:
        raise web.HTTPBadRequest(
            text="Invalid JSON request."
        )

    if not isinstance(body, dict):
        raise web.HTTPBadRequest(
            text="A JSON object is required."
        )

    slot = body.get("slot")

    if isinstance(slot, bool) or not isinstance(slot, int):
        raise web.HTTPBadRequest(
            text="A valid secret slot is required."
        )

    secret_items = list(SECRET_ACHIEVEMENTS.items())

    if slot < 1 or slot > len(secret_items):
        raise web.HTTPBadRequest(
            text="That secret slot does not exist."
        )

    secret_id, definition = secret_items[slot - 1]

    hints = definition.get("hints", [])[:MAX_SECRET_HINTS]

    if not hints:
        raise web.HTTPBadRequest(
            text="This secret does not have any hints."
        )

    pool = request.app["db"]
    await ensure_achievement_tables(pool)

    async with pool.acquire() as conn:
        unlocked = await conn.fetchrow(
            """
            SELECT secret_id
            FROM onyx_achievement_secret_unlocks
            WHERE user_id = $1
              AND secret_id = $2
            """,
            int(user_id),
            secret_id,
        )

        if unlocked:
            raise web.HTTPConflict(
                text="You have already discovered this secret."
            )

        row = await conn.fetchrow(
            """
            INSERT INTO onyx_achievement_secret_hints (
                user_id,
                secret_id,
                hint_level
            )
            VALUES ($1, $2, 1)
            ON CONFLICT (user_id, secret_id)
            DO UPDATE SET
                hint_level = LEAST(
                    onyx_achievement_secret_hints.hint_level + 1,
                    $3
                ),
                updated_at = CURRENT_TIMESTAMP
            RETURNING hint_level
            """,
            int(user_id),
            secret_id,
            len(hints),
        )

    hint_level = int(row["hint_level"])

    return web.json_response({
        "success": True,
        "slot": slot,
        "hint_level": hint_level,
        "max_hints": len(hints),
        "hint": hints[hint_level - 1],
        "next_hint_available": hint_level < len(hints),
    })


async def equip_achievement_title(request):
    """POST /api/achievements/equip-title"""

    user_id = request.get("achievement_require_user")

    if user_id is None:
        raise web.HTTPUnauthorized(
            text="You must sign in with Discord."
        )

    try:
        body = await request.json()
    except Exception:
        raise web.HTTPBadRequest(
            text="Invalid JSON request."
        )

    if not isinstance(body, dict):
        raise web.HTTPBadRequest(
            text="A JSON object is required."
        )

    title = body.get("title")

    if title is not None:
        if not isinstance(title, str):
            raise web.HTTPBadRequest(
                text="Title must be text or null."
            )

        title = title.strip()

        if not title:
            title = None

        if title and len(title) > 64:
            raise web.HTTPBadRequest(
                text="Title is too long."
            )

    pool = request.app["db"]

    async with pool.acquire() as conn:
        if title is None:
            await conn.execute(
                """
                DELETE FROM onyx_achievement_equipped
                WHERE user_id = $1
                """,
                int(user_id),
            )

            return web.json_response({
                "success": True,
                "equipped_title": None,
                "message": "Title unequipped.",
            })

        earned = await conn.fetchrow(
            """
            SELECT title
            FROM onyx_achievement_titles
            WHERE user_id = $1
              AND title = $2
            """,
            int(user_id),
            title,
        )

        if not earned:
            raise web.HTTPForbidden(
                text="You have not unlocked that title."
            )

        await conn.execute(
            """
            INSERT INTO onyx_achievement_equipped (user_id, title)
            VALUES ($1, $2)
            ON CONFLICT (user_id)
            DO UPDATE SET title = EXCLUDED.title
            """,
            int(user_id),
            title,
        )

    return web.json_response({
        "success": True,
        "equipped_title": title,
        "message": "Title equipped successfully.",
    })


def register_achievement_routes(app, require_user):
    """Register authenticated achievement routes."""

    async def authenticated_achievements_me(request):
        request["achievement_require_user"] = require_user(request)
        return await achievements_me(request)

    async def authenticated_equip_title(request):
        request["achievement_require_user"] = require_user(request)
        return await equip_achievement_title(request)

    async def authenticated_secret_hint(request):
        request["achievement_require_user"] = require_user(request)
        return await reveal_secret_hint(request)

    app.router.add_get(
        "/api/achievements/me",
        authenticated_achievements_me,
    )

    app.router.add_post(
        "/api/achievements/equip-title",
        authenticated_equip_title,
    )

    app.router.add_post(
        "/api/achievements/secret-hint",
        authenticated_secret_hint,
    )
