
"""ONYX Daily Challenges engine and authenticated website API."""

import hashlib
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from aiohttp import web

from currency_system import grant_credits
from owner_daily_challenges_api import (
    DEFAULT_SETTINGS,
    VALID_METRICS,
    ensure_daily_challenge_tables,
    normalize_settings,
)

log = logging.getLogger(__name__)

# Match the ONYX global leveling progression.
BASE_XP = 100
LINEAR_XP = 50
QUADRATIC_XP = 5
MAX_LEVEL = 60
MAX_MASTER_LEVEL = 1000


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


def get_daily_challenges(challenge_date, count, settings=None):
    """Build today's deterministic rotation from owner-enabled challenges."""
    settings = settings or DEFAULT_SETTINGS

    disabled_ids = set(
        settings.get("disabled_challenges", [])
    )

    challenge_overrides = settings.get(
        "challenge_overrides", {}
    )

    available = []

    for challenge_id, definition in CHALLENGE_POOL.items():
        if challenge_id in disabled_ids:
            continue

        effective_definition = dict(definition)
        overrides = challenge_overrides.get(challenge_id, {})

        if isinstance(overrides, dict):
            effective_definition.update(overrides)

        available.append({
            "id": challenge_id,
            **effective_definition,
        })

    for challenge in settings.get("custom_challenges", []):
        if challenge["id"] in disabled_ids:
            continue

        available.append(dict(challenge))

    if not available:
        return []

    date_key = challenge_date.isoformat()

    ranked = sorted(
        available,
        key=lambda item: hashlib.sha256(
            f"onyx-daily-challenges:{date_key}:{item['id']}".encode()
        ).hexdigest(),
    )

    selected = ranked[:max(1, min(int(count), len(ranked)))]

    return selected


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


async def ensure_global_level_tables(conn):
    """Ensure the existing ONYX global XP tables exist."""

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_global_levels (
            user_id BIGINT PRIMARY KEY,
            xp BIGINT NOT NULL DEFAULT 0,
            level INTEGER NOT NULL DEFAULT 0,
            prestige INTEGER NOT NULL DEFAULT 0,
            master_mode INTEGER NOT NULL DEFAULT 0,
            master_level INTEGER NOT NULL DEFAULT 0,
            lifetime_xp BIGINT NOT NULL DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await conn.execute("""
        CREATE TABLE IF NOT EXISTS onyx_xp_award_events (
            event_key TEXT PRIMARY KEY,
            user_id BIGINT NOT NULL,
            amount BIGINT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


# ---------------------------------------------------------------------------
# XP REWARD HELPER
# ---------------------------------------------------------------------------

def xp_needed(level):
    return max(
        1,
        int(BASE_XP + LINEAR_XP * level + QUADRATIC_XP * level * level),
    )


async def award_global_xp(conn, user_id, amount, event_key):
    """Award global XP using the same progression rules as the bot."""

    amount = int(amount)

    if amount <= 0:
        return 0

    await ensure_global_level_tables(conn)

    await conn.execute("""
        INSERT INTO onyx_global_levels (user_id)
        VALUES ($1)
        ON CONFLICT (user_id) DO NOTHING
    """, user_id)

    inserted = await conn.fetchval("""
        INSERT INTO onyx_xp_award_events (
            event_key,
            user_id,
            amount
        )
        VALUES ($1, $2, $3)
        ON CONFLICT (event_key) DO NOTHING
        RETURNING event_key
    """, event_key, user_id, amount)

    if not inserted:
        raise RuntimeError(
            "The XP reward event already exists. "
            "The challenge claim was not applied."
        )

    old = await conn.fetchrow("""
        SELECT *
        FROM onyx_global_levels
        WHERE user_id = $1
        FOR UPDATE
    """, user_id)

    xp = int(old["xp"]) + amount
    level = int(old["level"])
    master_level = int(old["master_level"])
    master_mode = bool(old["master_mode"])

    if not master_mode:
        while level < MAX_LEVEL and xp >= xp_needed(level):
            xp -= xp_needed(level)
            level += 1

        if level >= MAX_LEVEL:
            xp = 0

    else:
        while (
            master_level < MAX_MASTER_LEVEL
            and xp >= xp_needed(master_level)
        ):
            xp -= xp_needed(master_level)
            master_level += 1

        if master_level >= MAX_MASTER_LEVEL:
            xp = 0

    await conn.execute("""
        UPDATE onyx_global_levels
        SET xp = $1,
            level = $2,
            master_level = $3,
            lifetime_xp = lifetime_xp + $4,
            updated_at = CURRENT_TIMESTAMP
        WHERE user_id = $5
    """, xp, level, master_level, amount, user_id)

    return amount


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

    allowed_metrics = VALID_METRICS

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
# MEMBER DAILY CHALLENGE DATA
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
            settings,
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


# ---------------------------------------------------------------------------
# CLAIM HELPERS
# ---------------------------------------------------------------------------

async def award_challenge_credits(
    conn,
    user_id,
    amount,
    reference_id,
    description,
):
    """Award Credits through the existing ONYX wallet and ledger."""

    amount = int(amount)

    if amount <= 0:
        return 0

    result = await grant_credits(
        conn,
        user_id,
        amount,
        source="daily_challenge",
        description=description,
        reference_id=reference_id,
    )

    if not result.get("ok"):
        raise RuntimeError(
            "The ONYX Credit reward could not be applied."
        )

    return amount


async def load_claim_settings(conn):
    """Load and validate the current challenge configuration."""

    await ensure_daily_challenge_tables(conn)
    await ensure_daily_challenge_progress_tables(conn)

    row = await conn.fetchrow("""
        SELECT settings
        FROM onyx_daily_challenge_settings
        WHERE id = 1
    """)

    settings = normalize_settings(
        row["settings"] if row else DEFAULT_SETTINGS
    )

    if not settings["enabled"]:
        return None, None

    challenge_date = get_challenge_date(settings)

    return settings, challenge_date


# ---------------------------------------------------------------------------
# CLAIM ONE CHALLENGE
# ---------------------------------------------------------------------------

async def claim_daily_challenge(request):
    """Verify and award one completed daily challenge."""

    user_id = int(request["daily_challenge_user"])

    try:
        body = await request.json()
    except Exception:
        return web.json_response(
            {"error": "Invalid JSON request body."},
            status=400,
        )

    if not isinstance(body, dict):
        return web.json_response(
            {"error": "Invalid request body."},
            status=400,
        )

    challenge_id = body.get("challenge_id")

    if not isinstance(challenge_id, str) or not challenge_id.strip():
        return web.json_response(
            {"error": "A valid challenge_id is required."},
            status=400,
        )

    challenge_id = challenge_id.strip()
    pool = request.app["db"]

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                settings, challenge_date = await load_claim_settings(conn)

                if settings is None:
                    return web.json_response({
                        "error": "Daily Challenges are currently disabled."
                    }, status=403)

                challenges = get_daily_challenges(
                    challenge_date,
                    settings["challenges_per_day"],
                    settings,
                )

                challenge = next(
                    (
                        item for item in challenges
                        if item["id"] == challenge_id
                    ),
                    None,
                )

                if challenge is None:
                    return web.json_response(
                        {"error": "That challenge is not active today."},
                        status=404,
                    )

                progress = await conn.fetchval("""
                    SELECT progress
                    FROM onyx_daily_challenge_progress
                    WHERE user_id = $1
                      AND challenge_date = $2
                      AND metric = $3
                """, user_id, challenge_date, challenge["metric"])

                current_progress = int(progress or 0)
                goal = int(challenge["goal"])

                if current_progress < goal:
                    return web.json_response({
                        "error": "You have not completed this challenge yet.",
                        "progress": min(current_progress, goal),
                        "goal": goal,
                    }, status=409)

                inserted = await conn.fetchval("""
                    INSERT INTO onyx_daily_challenge_claims (
                        user_id,
                        challenge_date,
                        challenge_id
                    )
                    VALUES ($1, $2, $3)
                    ON CONFLICT (
                        user_id,
                        challenge_date,
                        challenge_id
                    ) DO NOTHING
                    RETURNING challenge_id
                """, user_id, challenge_date, challenge_id)

                if not inserted:
                    return web.json_response({
                        "error": "You have already claimed this challenge."
                    }, status=409)

                xp_reward = int(settings["challenge_xp_reward"])
                credit_reward = int(settings["challenge_credit_reward"])

                reference = (
                    f"challenge:{challenge_date.isoformat()}:{challenge_id}"
                )

                actual_xp = await award_global_xp(
                    conn,
                    user_id,
                    xp_reward,
                    f"daily-challenge:{user_id}:{reference}",
                )

                actual_credits = await award_challenge_credits(
                    conn,
                    user_id,
                    credit_reward,
                    reference,
                    f"Daily Challenge reward: {challenge['title']}",
                )

                await conn.execute("""
                    UPDATE onyx_daily_challenge_claims
                    SET xp_awarded = $1,
                        credits_awarded = $2
                    WHERE user_id = $3
                      AND challenge_date = $4
                      AND challenge_id = $5
                """,
                    actual_xp,
                    actual_credits,
                    user_id,
                    challenge_date,
                    challenge_id,
                )

        return web.json_response({
            "ok": True,
            "message": "Daily Challenge reward claimed!",
            "challenge_id": challenge_id,
            "xp_awarded": actual_xp,
            "credits_awarded": actual_credits,
        })

    except Exception:
        log.exception(
            "Daily Challenge claim failed | user=%s | challenge=%s",
            user_id,
            challenge_id,
        )

        return web.json_response(
            {"error": "The reward could not be claimed. Please try again."},
            status=500,
        )


# ---------------------------------------------------------------------------
# CLAIM COMPLETION BONUS
# ---------------------------------------------------------------------------

async def claim_daily_completion_bonus(request):
    """Verify all today's challenges and award the completion bonus."""

    user_id = int(request["daily_challenge_user"])
    pool = request.app["db"]

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                settings, challenge_date = await load_claim_settings(conn)

                if settings is None:
                    return web.json_response({
                        "error": "Daily Challenges are currently disabled."
                    }, status=403)

                challenges = get_daily_challenges(
                    challenge_date,
                    settings["challenges_per_day"],
                    settings,
                )

                metrics = await conn.fetch("""
                    SELECT metric, progress
                    FROM onyx_daily_challenge_progress
                    WHERE user_id = $1
                      AND challenge_date = $2
                """, user_id, challenge_date)

                progress_by_metric = {
                    row["metric"]: int(row["progress"])
                    for row in metrics
                }

                incomplete = [
                    challenge["id"]
                    for challenge in challenges
                    if progress_by_metric.get(
                        challenge["metric"], 0
                    ) < int(challenge["goal"])
                ]

                if incomplete:
                    return web.json_response({
                        "error": "Complete every daily challenge before claiming the bonus.",
                        "incomplete_challenges": incomplete,
                    }, status=409)

                inserted = await conn.fetchval("""
                    INSERT INTO onyx_daily_challenge_completion_claims (
                        user_id,
                        challenge_date
                    )
                    VALUES ($1, $2)
                    ON CONFLICT (user_id, challenge_date)
                    DO NOTHING
                    RETURNING user_id
                """, user_id, challenge_date)

                if not inserted:
                    return web.json_response({
                        "error": "You have already claimed today's completion bonus."
                    }, status=409)

                xp_reward = int(settings["completion_bonus_xp"])
                credit_reward = int(settings["completion_bonus_credits"])

                reference = (
                    f"completion:{challenge_date.isoformat()}"
                )

                actual_xp = await award_global_xp(
                    conn,
                    user_id,
                    xp_reward,
                    f"daily-challenge:{user_id}:{reference}",
                )

                actual_credits = await award_challenge_credits(
                    conn,
                    user_id,
                    credit_reward,
                    reference,
                    "Daily Challenge completion bonus",
                )

                await conn.execute("""
                    UPDATE onyx_daily_challenge_completion_claims
                    SET xp_awarded = $1,
                        credits_awarded = $2
                    WHERE user_id = $3
                      AND challenge_date = $4
                """, actual_xp, actual_credits, user_id, challenge_date)

        return web.json_response({
            "ok": True,
            "message": "Daily Challenge completion bonus claimed!",
            "xp_awarded": actual_xp,
            "credits_awarded": actual_credits,
        })

    except Exception:
        log.exception(
            "Daily Challenge completion claim failed | user=%s",
            user_id,
        )

        return web.json_response(
            {"error": "The completion bonus could not be claimed. Please try again."},
            status=500,
        )


# ---------------------------------------------------------------------------
# MEMBER WEBSITE ROUTES
# ---------------------------------------------------------------------------

def register_daily_challenge_routes(app, require_user):
    """Register authenticated member Daily Challenge routes."""

    async def authenticated_daily_challenges(request):
        request["daily_challenge_user"] = require_user(request)
        return await get_member_daily_challenges(request)

    async def authenticated_claim(request):
        request["daily_challenge_user"] = require_user(request)
        return await claim_daily_challenge(request)

    async def authenticated_completion_claim(request):
        request["daily_challenge_user"] = require_user(request)
        return await claim_daily_completion_bonus(request)

    app.router.add_get(
        "/api/daily-challenges/me",
        authenticated_daily_challenges,
    )

    app.router.add_post(
        "/api/daily-challenges/claim",
        authenticated_claim,
    )

    app.router.add_post(
        "/api/daily-challenges/claim-completion",
        authenticated_completion_claim,
    )
