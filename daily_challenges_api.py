
"""ONYX Daily Challenges engine and authenticated website API."""

import hashlib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from aiohttp import web

from owner_daily_challenges_api import (
    DEFAULT_SETTINGS,
    ensure_daily_challenge_tables,
    normalize_settings,
)


CHALLENGE_POOL = {
    "use_commands_10": {
        "title": "Command Explorer",
        "description": "Successfully use 10 ONYX commands.",
        "metric": "commands_used",
        "goal": 10,
        "category": "Commands",
        "icon": "⌨️",
    },
    "use_commands_20": {
        "title": "Command Power User",
        "description": "Successfully use 20 ONYX commands.",
        "metric": "commands_used",
        "goal": 20,
        "category": "Commands",
        "icon": "⚡",
    },
    "different_commands_3": {
        "title": "Branch Out",
        "description": "Successfully use 3 different ONYX commands.",
        "metric": "unique_commands",
        "goal": 3,
        "category": "Commands",
        "icon": "🧭",
    },
    "different_commands_5": {
        "title": "ONYX Adventurer",
        "description": "Successfully use 5 different ONYX commands.",
        "metric": "unique_commands",
        "goal": 5,
        "category": "Commands",
        "icon": "🌟",
    },
    "send_messages_20": {
        "title": "Active Member",
        "description": "Send 20 messages in a server with ONYX.",
        "metric": "messages_sent",
        "goal": 20,
        "category": "Social",
        "icon": "💬",
    },
    "send_messages_40": {
        "title": "Conversation Starter",
        "description": "Send 40 messages in a server with ONYX.",
        "metric": "messages_sent",
        "goal": 40,
        "category": "Social",
        "icon": "🗨️",
    },
    "earn_credits_250": {
        "title": "Pocket Change",
        "description": "Earn 250 ONYX Credits.",
        "metric": "credits_earned",
        "goal": 250,
        "category": "Economy",
        "icon": "🪙",
    },
    "earn_credits_500": {
        "title": "Credit Collector",
        "description": "Earn 500 ONYX Credits.",
        "metric": "credits_earned",
        "goal": 500,
        "category": "Economy",
        "icon": "💰",
    },
    "play_arcade_3": {
        "title": "Arcade Regular",
        "description": "Play 3 arcade rounds.",
        "metric": "arcade_games",
        "goal": 3,
        "category": "Arcade",
        "icon": "🕹️",
    },
    "play_arcade_5": {
        "title": "Arcade Enthusiast",
        "description": "Play 5 arcade rounds.",
        "metric": "arcade_games",
        "goal": 5,
        "category": "Arcade",
        "icon": "🎮",
    },
    "win_arcade_2": {
        "title": "On a Roll",
        "description": "Win 2 arcade rounds.",
        "metric": "arcade_wins",
        "goal": 2,
        "category": "Arcade",
        "icon": "🏆",
    },
    "win_arcade_3": {
        "title": "Arcade Champion",
        "description": "Win 3 arcade rounds.",
        "metric": "arcade_wins",
        "goal": 3,
        "category": "Arcade",
        "icon": "🥇",
    },
    "fish_3": {
        "title": "Gone Fishing",
        "description": "Successfully fish 3 times.",
        "metric": "fish_success",
        "goal": 3,
        "category": "Activities",
        "icon": "🎣",
    },
    "fish_5": {
        "title": "Fishing Fanatic",
        "description": "Successfully fish 5 times.",
        "metric": "fish_success",
        "goal": 5,
        "category": "Activities",
        "icon": "🐟",
    },
    "hunt_2": {
        "title": "Hunter's Call",
        "description": "Complete 2 successful hunts.",
        "metric": "hunt_success",
        "goal": 2,
        "category": "Activities",
        "icon": "🏹",
    },
    "hunt_3": {
        "title": "Skilled Hunter",
        "description": "Complete 3 successful hunts.",
        "metric": "hunt_success",
        "goal": 3,
        "category": "Activities",
        "icon": "🐺",
    },
    "search_3": {
        "title": "Treasure Seeker",
        "description": "Complete 3 successful searches.",
        "metric": "search_success",
        "goal": 3,
        "category": "Activities",
        "icon": "🔎",
    },
    "search_5": {
        "title": "Master Explorer",
        "description": "Complete 5 successful searches.",
        "metric": "search_success",
        "goal": 5,
        "category": "Activities",
        "icon": "🗺️",
    },
    "earn_xp_250": {
        "title": "Growing Stronger",
        "description": "Earn 250 global ONYX XP.",
        "metric": "xp_earned",
        "goal": 250,
        "category": "Progression",
        "icon": "✨",
    },
    "earn_xp_500": {
        "title": "XP Grinder",
        "description": "Earn 500 global ONYX XP.",
        "metric": "xp_earned",
        "goal": 500,
        "category": "Progression",
        "icon": "🚀",
    },
}


# ---------------------------------------------------------------------------
# DATE AND ROTATION
# ---------------------------------------------------------------------------

def get_challenge_date(settings, now=None):
    """Return the current date in the configured reset timezone."""
    timezone_name = settings.get("reset_timezone", "UTC")
    tz = ZoneInfo(timezone_name)

    current = now or datetime.now(timezone.utc)

    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)

    return current.astimezone(tz).date()


def get_daily_challenges(challenge_date, count):
    """Choose the same deterministic daily challenge set for everyone."""
    date_key = challenge_date.isoformat()

    ranked = sorted(
        CHALLENGE_POOL.items(),
        key=lambda item: hashlib.sha256(
            f"onyx-daily-challenges:{date_key}:{item[0]}".encode()
        ).hexdigest(),
    )

    selected = ranked[:max(1, min(int(count), len(ranked)))]

    return [
        {"id": challenge_id, **definition}
        for challenge_id, definition in selected
    ]


# ---------------------------------------------------------------------------
# DATABASE TABLES
# ---------------------------------------------------------------------------

async def ensure_daily_challenge_progress_tables(pool):
    """Create progress and claim storage without deleting existing data."""

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_daily_challenge_progress (
            user_id BIGINT NOT NULL,
            challenge_date DATE NOT NULL,
            metric TEXT NOT NULL,
            progress BIGINT NOT NULL DEFAULT 0,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, challenge_date, metric),
            CHECK (progress >= 0)
        )
    """)

    await pool.execute("""
        CREATE INDEX IF NOT EXISTS idx_onyx_daily_challenge_progress_date
        ON onyx_daily_challenge_progress(challenge_date, user_id)
    """)

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_daily_challenge_claims (
            user_id BIGINT NOT NULL,
            challenge_date DATE NOT NULL,
            challenge_id TEXT NOT NULL,
            xp_awarded BIGINT NOT NULL DEFAULT 0,
            credits_awarded BIGINT NOT NULL DEFAULT 0,
            claimed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, challenge_date, challenge_id),
            CHECK (xp_awarded >= 0),
            CHECK (credits_awarded >= 0)
        )
    """)

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_daily_challenge_completion_claims (
            user_id BIGINT NOT NULL,
            challenge_date DATE NOT NULL,
            xp_awarded BIGINT NOT NULL DEFAULT 0,
            credits_awarded BIGINT NOT NULL DEFAULT 0,
            claimed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, challenge_date),
            CHECK (xp_awarded >= 0),
            CHECK (credits_awarded >= 0)
        )
    """)


# ---------------------------------------------------------------------------
# BOT-SIDE PROGRESS RECORDER
# ---------------------------------------------------------------------------

async def record_daily_challenge_progress(
    pool,
    user_id,
    metric,
    amount=1,
    challenge_date=None,
):
    """Record progress after the corresponding activity succeeds."""
    user_id = int(user_id)
    metric = str(metric).strip()
    amount = int(amount)

    if user_id <= 0:
        raise ValueError("A valid Discord user ID is required.")

    if amount <= 0:
        return False

    allowed_metrics = {
        definition["metric"]
        for definition in CHALLENGE_POOL.values()
    }

    if metric not in allowed_metrics:
        raise ValueError(
            f"Unsupported daily challenge metric: {metric}"
        )

    async with pool.acquire() as conn:
        await ensure_daily_challenge_tables(conn)
        await ensure_daily_challenge_progress_tables(conn)

        if challenge_date is None:
            settings_row = await conn.fetchrow("""
                SELECT settings
                FROM onyx_daily_challenge_settings
                WHERE id = 1
            """)

            settings = normalize_settings(
                settings_row["settings"]
                if settings_row else DEFAULT_SETTINGS
            )

            challenge_date = get_challenge_date(settings)

        await conn.execute("""
            INSERT INTO onyx_daily_challenge_progress (
                user_id,
                challenge_date,
                metric,
                progress
            )
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (user_id, challenge_date, metric)
            DO UPDATE SET
                progress =
                    onyx_daily_challenge_progress.progress
                    + EXCLUDED.progress,
                updated_at = CURRENT_TIMESTAMP
        """, user_id, challenge_date, metric, amount)

    return True


# ---------------------------------------------------------------------------
# MEMBER WEBSITE API
# ---------------------------------------------------------------------------

async def get_member_daily_challenges(request):
    """Return today's challenges for the authenticated member."""
    user_id = int(request["daily_challenge_user"])
    pool = request.app["db"]

    async with pool.acquire() as conn:
        await ensure_daily_challenge_tables(conn)
        await ensure_daily_challenge_progress_tables(conn)

        settings_row = await conn.fetchrow("""
            SELECT settings
            FROM onyx_daily_challenge_settings
            WHERE id = 1
        """)

        settings = normalize_settings(
            settings_row["settings"]
            if settings_row else DEFAULT_SETTINGS
        )

        if not settings["enabled"]:
            return web.json_response({
                "enabled": False,
                "challenges": [],
                "message": "Daily Challenges are currently disabled.",
            })

        challenge_date = get_challenge_date(settings)

        challenges = get_daily_challenges(
            challenge_date,
            settings["challenges_per_day"],
        )

        metrics = await conn.fetch("""
            SELECT metric, progress
            FROM onyx_daily_challenge_progress
            WHERE user_id = $1
              AND challenge_date = $2
        """, user_id, challenge_date)

        claimed_rows = await conn.fetch("""
            SELECT challenge_id
            FROM onyx_daily_challenge_claims
            WHERE user_id = $1
              AND challenge_date = $2
        """, user_id, challenge_date)

        completion_claim = await conn.fetchrow("""
            SELECT claimed_at
            FROM onyx_daily_challenge_completion_claims
            WHERE user_id = $1
              AND challenge_date = $2
        """, user_id, challenge_date)

    progress_by_metric = {
        row["metric"]: int(row["progress"])
        for row in metrics
    }

    claimed_ids = {
        row["challenge_id"]
        for row in claimed_rows
    }

    response_challenges = []

    for challenge in challenges:
        current = progress_by_metric.get(
            challenge["metric"], 0
        )
        goal = int(challenge["goal"])

        response_challenges.append({
            **challenge,
            "progress": min(current, goal),
            "completed": current >= goal,
            "claimed": challenge["id"] in claimed_ids,
        })

    all_completed = all(
        challenge["completed"]
        for challenge in response_challenges
    )

    all_claimed = all(
        challenge["id"] in claimed_ids
        for challenge in response_challenges
    )

    return web.json_response({
        "enabled": True,
        "date": challenge_date.isoformat(),
        "timezone": settings["reset_timezone"],
        "challenges": response_challenges,
        "all_completed": all_completed,
        "all_claimed": all_claimed,
        "completion_bonus_claimed": completion_claim is not None,
        "rewards": {
            "xp_per_challenge": settings["challenge_xp_reward"],
            "credits_per_challenge": settings["challenge_credit_reward"],
            "completion_bonus_xp": settings["completion_bonus_xp"],
            "completion_bonus_credits": settings["completion_bonus_credits"],
        },
    })


def register_daily_challenge_routes(app, require_user):
    """Register authenticated member Daily Challenge routes."""

    async def authenticated_daily_challenges(request):
        request["daily_challenge_user"] = require_user(request)
        return await get_member_daily_challenges(request)

    app.router.add_get(
        "/api/daily-challenges/me",
        authenticated_daily_challenges,
    )
