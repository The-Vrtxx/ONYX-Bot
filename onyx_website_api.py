
"""
ONYX Website API
Separate Render web service sharing the bot's PostgreSQL database.
"""

import os
import json
import time
import hmac
import base64
import hashlib
import secrets
import logging
from urllib.parse import urlencode

import aiohttp
from aiohttp import web
import asyncpg

from website_commands import register_routes as register_command_routes
from owner_portal_api import register_owner_routes
from owner_arcade_api import register_arcade_routes
from watchdog_api import register_watchdog_routes
from server_owner_api import register_server_owner_routes, ensure_server_owner_tables
from server_management_api import register_management_routes, ensure_management_tables
from profile_card_api import register_profile_card_route
from profile_card_customization_api import register_profile_customization_routes
from absolute_assets import ensure_absolute_assets

from achievements_api import (
    ensure_achievement_tables,
    register_achievement_routes,
)

from daily_challenges_api import (
    register_daily_challenge_routes,
)

from currency_system import (
    ensure_currency_tables,
    get_credit_balance,
    spend_credits
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

# LEGACY SEED CATALOG
# Existing owner-dashboard records are never overwritten.
SHOP = {
    "frame": {
        "steel": ("Steel Frame", 5, "A clean metallic border."),
        "neon": ("Neon Frame", 10, "A bright ONYX-style neon edge."),
        "elite": ("Elite Frame", 15, "A refined gold-accented frame."),
        "obsidian": ("Obsidian Frame", 20, "A dark, premium frame."),
        "legendary": ("Legendary Frame", 25, "The highest-tier frame."),
    },
    "theme": {
        "frost": ("Frost Theme", 5, "Cool blue and ice tones."),
        "inferno": ("Inferno Theme", 5, "Fiery red and orange tones."),
        "toxic": ("Toxic Theme", 10, "Bright green highlights."),
        "eclipse": ("Eclipse Theme", 15, "Purple eclipse styling."),
        "void": ("Void Theme", 20, "Deep-space purple styling."),
    },
    "emblem": {
        "veteran": ("Veteran Emblem", 5, "A Prestige Master Veteran emblem."),
        "elite": ("Elite Emblem", 10, "An Elite emblem."),
        "champion": ("Champion Emblem", 15, "A Champion emblem."),
        "warlord": ("Warlord Emblem", 20, "A Warlord emblem."),
        "mythic": ("Mythic Emblem", 25, "A Mythic emblem."),
    },
    "effect": {
        "teal_glow": ("Teal Glow", 10, "A teal glow around your card."),
        "silver_shine": ("Silver Shine", 15, "A silver highlight effect."),
        "electric_pulse": ("Electric Pulse", 20, "An electric blue effect."),
        "cosmic_aura": ("Cosmic Aura", 25, "A cosmic purple effect."),
    },
}


# CATEGORY -> (DATABASE COLUMN, DEFAULT VALUE)
SLOTS = {
    "frame": ("frame_id", "default"),
    "border": ("frame_id", "default"),
    "theme": ("theme_id", "onyx"),
    "emblem": ("emblem_id", "default"),
    "effect": ("effect_id", "none"),
    "background": ("background_id", "default"),
    "title": ("title_id", None),
    "badge": ("badge_id", "default"),
}

COLLECTIBLE_CATEGORIES = {"event"}
SHOP_CATEGORIES = set(SLOTS) | COLLECTIBLE_CATEGORIES

RARITY = {
    5: "Common",
    10: "Uncommon",
    15: "Rare",
    20: "Epic",
    25: "Legendary"
}


# CONFIGURATION
DATABASE_URL = os.environ["DATABASE_URL"]
CLIENT_ID = os.environ["DISCORD_CLIENT_ID"]
CLIENT_SECRET = os.environ["DISCORD_CLIENT_SECRET"]
BOT_OWNER_ID = int(os.environ.get("BOT_OWNER_ID", "0") or 0)
SESSION_SECRET = os.environ["SESSION_SECRET"].encode()
PUBLIC_BASE_URL = os.environ["PUBLIC_BASE_URL"].rstrip("/")
WEBSITE_ORIGIN = os.environ.get(
    "WEBSITE_ORIGIN", "https://onyxdiscord.com"
).rstrip("/")
PORT = int(os.environ.get("PORT", "8080"))

COOKIE_NAME = "onyx_session"
STATE_COOKIE = "onyx_oauth_state"
SESSION_SECONDS = 60 * 60 * 24 * 7


# SECURITY / SESSION HELPERS
def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(
        value + "=" * (-len(value) % 4)
    )


def signed_value(payload: dict) -> str:
    raw = json.dumps(
        payload, separators=(",", ":"), sort_keys=True
    ).encode()

    encoded = b64(raw)

    signature = hmac.new(
        SESSION_SECRET,
        encoded.encode(),
        hashlib.sha256
    ).digest()

    return encoded + "." + b64(signature)


def read_signed(value: str):
    try:
        encoded, signature = value.split(".", 1)

        expected = hmac.new(
            SESSION_SECRET,
            encoded.encode(),
            hashlib.sha256
        ).digest()

        if not hmac.compare_digest(expected, unb64(signature)):
            return None

        payload = json.loads(unb64(encoded))

        if int(payload.get("exp", 0)) < int(time.time()):
            return None

        return payload

    except Exception:
        return None


def safe_next_path(value):
    """Allow only a same-site relative path after Discord OAuth."""
    if not isinstance(value, str):
        return "/shop/"

    if (
        not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or "\r" in value
        or "\n" in value
    ):
        return "/shop/"

    return value[:512]


def session_user(request):
    payload = read_signed(
        request.cookies.get(COOKIE_NAME, "")
    )

    if not payload or not str(payload.get("uid", "")).isdigit():
        return None

    return int(payload["uid"])

def get_profile_card_display_name(request):
    """Return the Discord display name stored in the signed website session."""
    session = read_signed(
        request.cookies.get(COOKIE_NAME, "")
    ) or {}

    return str(session.get("username") or "Discord User")

def require_user(request):
    user_id = session_user(request)

    if user_id is None:
        raise web.HTTPUnauthorized(
            text='{"error":"Sign in with Discord first."}',
            content_type="application/json"
        )

    return user_id


def json_error(message, status=400):
    return web.json_response(
        {"error": message},
        status=status
    )
    
# API REQUEST LOGGING
@web.middleware
async def request_logging(request, handler):
    started = time.monotonic()

    try:
        response = await handler(request)
        elapsed_ms = (time.monotonic() - started) * 1000

        logging.info(
            "API %s %s -> %s (%.1f ms)",
            request.method,
            request.path,
            response.status,
            elapsed_ms
        )
        return response

    except web.HTTPException as exc:
        elapsed_ms = (time.monotonic() - started) * 1000

        logging.warning(
            "API %s %s -> %s (%.1f ms)",
            request.method,
            request.path,
            exc.status,
            elapsed_ms
        )
        raise

    except Exception:
        logging.exception(
            "API %s %s failed",
            request.method,
            request.path
        )
        raise

# CORS / SECURITY HEADERS
@web.middleware
async def cors_and_security(request, handler):
    origin = request.headers.get("Origin")

    if origin and origin != WEBSITE_ORIGIN:
        return json_error("Origin not allowed.", 403)

    response = (
        web.Response(status=204)
        if request.method == "OPTIONS"
        else await handler(request)
    )

    if origin == WEBSITE_ORIGIN:
        response.headers["Access-Control-Allow-Origin"] = WEBSITE_ORIGIN
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Access-Control-Allow-Methods"] = (
            "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        )
        response.headers["Vary"] = "Origin"

    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    return response


# DATABASE TABLES
async def ensure_tables(pool):
    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_prestige_wallet (
            user_id BIGINT PRIMARY KEY,
            tokens INTEGER NOT NULL DEFAULT 0
        )
    """)

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_prestige_owned (
            user_id BIGINT NOT NULL,
            category TEXT NOT NULL,
            item_id TEXT NOT NULL,
            purchased_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, category, item_id)
        )
    """)

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_profile_equipped (
            user_id BIGINT PRIMARY KEY,
            frame_id TEXT NOT NULL DEFAULT 'default',
            theme_id TEXT NOT NULL DEFAULT 'onyx',
            emblem_id TEXT NOT NULL DEFAULT 'default',
            effect_id TEXT NOT NULL DEFAULT 'none',
            title_id TEXT
        )
    """)

    await pool.execute("""
        ALTER TABLE onyx_profile_equipped
        ADD COLUMN IF NOT EXISTS background_id TEXT NOT NULL DEFAULT 'default'
    """)

    await pool.execute("""
        ALTER TABLE onyx_profile_equipped
        ADD COLUMN IF NOT EXISTS badge_id TEXT NOT NULL DEFAULT 'default'
    """)

    await pool.execute("""
        ALTER TABLE onyx_profile_equipped
        ADD COLUMN IF NOT EXISTS frame_category TEXT NOT NULL DEFAULT 'frame'
    """)

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_web_guilds (
            user_id BIGINT PRIMARY KEY,
            guilds JSONB NOT NULL DEFAULT '[]'::jsonb,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_bot_guilds (
            guild_id BIGINT PRIMARY KEY,
            guild_name TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_asset_catalog (
            asset_id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            item_id TEXT NOT NULL,
            display_name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            price_tokens INTEGER NOT NULL DEFAULT 0,
            rarity TEXT NOT NULL DEFAULT 'Common',
            image_url TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            is_shop_item INTEGER NOT NULL DEFAULT 1,
            sort_order INTEGER NOT NULL DEFAULT 0,
            version INTEGER NOT NULL DEFAULT 1,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (category, item_id),
            CHECK (price_tokens >= 0),
            CHECK (version >= 1)
        )
    """)
    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_seasonal_sections (
            section_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    await pool.execute("""
        ALTER TABLE onyx_asset_catalog
        ADD COLUMN IF NOT EXISTS price_credits INTEGER NOT NULL DEFAULT 0
    """)

    await pool.execute("""
        ALTER TABLE onyx_asset_catalog
        ADD COLUMN IF NOT EXISTS currency_mode TEXT NOT NULL DEFAULT 'tokens'
    """)

    await pool.execute("""
        CREATE INDEX IF NOT EXISTS idx_onyx_asset_catalog_category_active
        ON onyx_asset_catalog(category, is_active, sort_order)
    """)

    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_asset_versions (
            id BIGSERIAL PRIMARY KEY,
            asset_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            display_name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            price_tokens INTEGER NOT NULL DEFAULT 0,
            rarity TEXT NOT NULL DEFAULT 'Common',
            image_url TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            is_shop_item INTEGER NOT NULL DEFAULT 1,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            changed_by BIGINT,
            change_note TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (asset_id, version)
        )
    """)

    await pool.execute("""
        ALTER TABLE onyx_asset_versions
        ADD COLUMN IF NOT EXISTS price_credits INTEGER NOT NULL DEFAULT 0
    """)

    await pool.execute("""
        ALTER TABLE onyx_asset_versions
        ADD COLUMN IF NOT EXISTS currency_mode TEXT NOT NULL DEFAULT 'tokens'
    """)

    await pool.execute("""
        CREATE INDEX IF NOT EXISTS idx_onyx_asset_versions_asset
        ON onyx_asset_versions(asset_id, version DESC)
    """)

    # Seed only missing rows. Existing catalog records are authoritative.
    for category, items in SHOP.items():
        for sort_order, (item_id, item_data) in enumerate(items.items()):
            name, cost, description = item_data

            await pool.execute("""
                INSERT INTO onyx_asset_catalog (
                    asset_id,
                    category,
                    item_id,
                    display_name,
                    description,
                    price_tokens,
                    rarity,
                    is_active,
                    is_shop_item,
                    sort_order
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, 1, 1, $8)
                ON CONFLICT (category, item_id) DO NOTHING
            """,
                f"{category}:{item_id}",
                category,
                item_id,
                name,
                description,
                cost,
                RARITY.get(cost, "Common"),
                sort_order
            )

    # SEASONAL SHOP SECTIONS
    await pool.execute("""
        CREATE TABLE IF NOT EXISTS onyx_seasonal_sections (
            section_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
# PROFILE DATA
async def get_profile_data(pool, user_id):
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("""
                INSERT INTO onyx_prestige_wallet(user_id, tokens)
                VALUES($1, 0)
                ON CONFLICT(user_id) DO NOTHING
            """, user_id)

            await conn.execute("""
                INSERT INTO onyx_profile_equipped(user_id)
                VALUES($1)
                ON CONFLICT(user_id) DO NOTHING
            """, user_id)

            wallet = await conn.fetchrow(
                "SELECT tokens FROM onyx_prestige_wallet WHERE user_id=$1",
                user_id
            )

            credit_wallet = await get_credit_balance(
                conn,
                user_id
            )

            owned_rows = await conn.fetch("""
                SELECT
                    o.category,
                    o.item_id,
                    COALESCE(a.display_name, o.item_id) AS display_name
                FROM onyx_prestige_owned o
                LEFT JOIN onyx_asset_catalog a
                  ON a.category=o.category
                 AND a.item_id=o.item_id
                WHERE o.user_id=$1
                ORDER BY o.category, o.item_id
            """, user_id)

            equipped = await conn.fetchrow("""
                SELECT
                    frame_id,
                    frame_category,
                    theme_id,
                    emblem_id,
                    effect_id,
                    background_id,
                    title_id,
                    badge_id
                FROM onyx_profile_equipped
                WHERE user_id=$1
            """, user_id)

    owned = [
        {
            "category": row["category"],
            "id": row["item_id"],
            "name": row["display_name"]
        }
        for row in owned_rows
    ]

    return {
        "user_id": str(user_id),
        "tokens": int(wallet["tokens"]) if wallet else 0,
        "credits": credit_wallet["credits"],
        "owned": owned,
        "equipped": dict(equipped) if equipped else {}
    }


# HEALTH CHECK
async def health(request):
    try:
        await request.app["db"].fetchval("SELECT 1")

        return web.json_response({
            "ok": True,
            "service": "ONYX Website API"
        })

    except Exception:
        return json_error("Database unavailable.", 503)


# DISCORD LOGIN
async def login(request):
    state = secrets.token_urlsafe(32)

    next_path = safe_next_path(
        request.query.get("next", "/shop/")
    )

    state_cookie = signed_value({
        "state": state,
        "next": next_path,
        "exp": int(time.time()) + 600
    })

    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": PUBLIC_BASE_URL + "/auth/discord/callback",
        "response_type": "code",
        "scope": "identify guilds",
        "state": state,
        "prompt": "consent"
    }

    response = web.HTTPFound(
        "https://discord.com/oauth2/authorize?" + urlencode(params)
    )

    response.set_cookie(
        STATE_COOKIE,
        state_cookie,
        max_age=600,
        httponly=True,
        secure=True,
        samesite="Lax",
        path="/"
    )

    raise response


# DISCORD OAUTH CALLBACK
async def oauth_callback(request):
    code = request.query.get("code")
    returned_state = request.query.get("state")

    saved = read_signed(
        request.cookies.get(STATE_COOKIE, "")
    )

    if (
        not code
        or not saved
        or not returned_state
        or not hmac.compare_digest(
            str(saved.get("state", "")),
            returned_state
        )
    ):
        return json_error(
            "Discord sign-in could not be verified. Please try again.",
            400
        )

    redirect_uri = PUBLIC_BASE_URL + "/auth/discord/callback"
    timeout = aiohttp.ClientTimeout(total=15)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
            "https://discord.com/api/oauth2/token",
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri
            },
            headers={
                "Content-Type": "application/x-www-form-urlencoded"
            }
        ) as token_response:

            if token_response.status != 200:
                return json_error(
                    "Discord token exchange failed. Please try again.",
                    502
                )

            token_data = await token_response.json()

        headers = {
            "Authorization": "Bearer " + token_data["access_token"]
        }

        async with session.get(
            "https://discord.com/api/users/@me",
            headers=headers
        ) as user_response:

            if user_response.status != 200:
                return json_error(
                    "Could not retrieve your Discord account.",
                    502
                )

            discord_user = await user_response.json()

        async with session.get(
            "https://discord.com/api/users/@me/guilds",
            headers=headers
        ) as guild_response:

            if guild_response.status != 200:
                return json_error(
                    "Could not retrieve your Discord servers.",
                    502
                )

            discord_guilds = await guild_response.json()

    if not str(discord_user.get("id", "")).isdigit():
        return json_error(
            "Discord returned an invalid account.",
            502
        )

    async with request.app["db"].acquire() as conn:
        await conn.execute("""
            INSERT INTO onyx_web_guilds (
                user_id,
                guilds,
                updated_at
            )
            VALUES ($1, $2::jsonb, CURRENT_TIMESTAMP)
            ON CONFLICT (user_id) DO UPDATE SET
                guilds = EXCLUDED.guilds,
                updated_at = CURRENT_TIMESTAMP
        """,
            int(discord_user["id"]),
            json.dumps(discord_guilds)
        )

    cookie = signed_value({
        "uid": str(discord_user["id"]),
        "username": str(
            discord_user.get("global_name")
            or discord_user.get("username")
            or "Discord User"
        ),
        "avatar": discord_user.get("avatar"),
        "exp": int(time.time()) + SESSION_SECONDS
    })

    next_path = safe_next_path(
        saved.get("next", "/shop/")
    )

    response = web.HTTPFound(
        WEBSITE_ORIGIN + next_path
    )

    response.set_cookie(
        COOKIE_NAME,
        cookie,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=True,
        samesite="Lax",
        path="/"
    )

    response.del_cookie(
        STATE_COOKIE,
        path="/"
    )

    return response


# LOGOUT
async def logout(request):
    response = web.json_response({"ok": True})
    response.del_cookie(COOKIE_NAME, path="/")
    return response


# CURRENT DISCORD USER
async def me(request):
    user_id = require_user(request)

    session = read_signed(
        request.cookies.get(COOKIE_NAME, "")
    ) or {}

    async with request.app["db"].acquire() as conn:
        wallet = await conn.fetchrow(
            "SELECT tokens FROM onyx_prestige_wallet WHERE user_id=$1",
            user_id
        )

        credit_wallet = await get_credit_balance(
            conn,
            user_id
        )

    return web.json_response({
        "id": str(user_id),
        "username": session.get("username", "Discord User"),
        "avatar": session.get("avatar"),
        "tokens": int(wallet["tokens"]) if wallet else 0,
        "credits": credit_wallet["credits"]
    })


# OWNER / DEVELOPER ACCESS
async def developer_access(request):
    user_id = require_user(request)

    if BOT_OWNER_ID and user_id == BOT_OWNER_ID:
        return web.json_response({
            "authorized": True,
            "role": "owner"
        })

    async with request.app["db"].acquire() as conn:
        row = await conn.fetchrow(
            "SELECT 1 FROM onyx_developers WHERE user_id=$1",
            user_id
        )

    return web.json_response({
        "authorized": row is not None,
        "role": "developer" if row else "user"
    })


# SERVER OWNER DASHBOARD - SERVER LIST
async def get_manageable_guilds(request):
    user_id = require_user(request)

    async with request.app["db"].acquire() as conn:
        user_row = await conn.fetchrow(
            "SELECT guilds FROM onyx_web_guilds WHERE user_id=$1",
            user_id
        )

        installed_rows = await conn.fetch(
            "SELECT guild_id, guild_name FROM onyx_bot_guilds"
        )

    if not user_row:
        return web.json_response({
            "guilds": [],
            "count": 0,
            "message": "Please sign in with Discord again."
        })

    guilds = user_row["guilds"]

    if isinstance(guilds, str):
        try:
            guilds = json.loads(guilds)
        except json.JSONDecodeError:
            guilds = []

    installed = {
        str(row["guild_id"]): str(row["guild_name"])
        for row in installed_rows
    }

    manageable = []

    for guild in guilds:
        try:
            guild_id = str(guild.get("id", ""))
            permissions = int(guild.get("permissions", "0"))

            is_owner = bool(guild.get("owner", False))
            is_admin = bool(permissions & 8)
            can_manage = bool(permissions & 32)

            if not guild_id.isdigit() or guild_id not in installed:
                continue

            if not (is_owner or is_admin or can_manage):
                continue

            manageable.append({
                "id": guild_id,
                "name": str(
                    guild.get("name") or installed[guild_id]
                ),
                "icon": guild.get("icon"),
                "owner": is_owner,
                "administrator": is_admin,
                "manage_server": can_manage,
                "bot_installed": True
            })

        except (TypeError, ValueError, AttributeError):
            continue

    manageable.sort(
        key=lambda guild: guild["name"].lower()
    )

    return web.json_response({
        "guilds": manageable,
        "count": len(manageable)
    })


# SHOP CATALOG
async def shop_catalog(request):
    user_id = require_user(request)

    data = await get_profile_data(
        request.app["db"],
        user_id
    )

    owned = {
        (item["category"], item["id"])
        for item in data["owned"]
    }

    equipped = data["equipped"]

    async with request.app["db"].acquire() as conn:
        rows = await conn.fetch("""
            SELECT
                category,
                item_id,
                display_name,
                price_tokens,
                price_credits,
                currency_mode,
                description,
                rarity,
                image_url,
                metadata_json
            FROM onyx_asset_catalog
            WHERE is_active=1
              AND is_shop_item=1
            ORDER BY category, sort_order, display_name
        """)

        section_rows = await conn.fetch("""
            SELECT section_id, name, sort_order
            FROM onyx_seasonal_sections
            WHERE is_active=TRUE
            ORDER BY sort_order, name
        """)

    active_sections = {
        row["section_id"]
        for row in section_rows
    }

    seasonal_sections = [
        {
            "section_id": row["section_id"],
            "name": row["name"],
            "sort_order": int(row["sort_order"] or 0)
        }
        for row in section_rows
    ]

    catalog = []

    for row in rows:
        category = row["category"]
        item_id = row["item_id"]

        if category not in SHOP_CATEGORIES:
            continue

        metadata = row["metadata_json"] or "{}"

        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except (TypeError, json.JSONDecodeError):
                metadata = {}

        if not isinstance(metadata, dict):
            metadata = {}

        # Hide seasonal items assigned to inactive sections.
        seasonal_section = metadata.get("seasonal_section")

        if (
            seasonal_section
            and seasonal_section not in active_sections
        ):
            continue

        slot = SLOTS.get(category)
        column = slot[0] if slot else None

        if category in {"frame", "border"}:
            is_equipped = (
                equipped.get("frame_category", "frame") == category
                and equipped.get("frame_id") == item_id
            )
        else:
            is_equipped = bool(
                column and equipped.get(column) == item_id
            )

        token_cost = int(row["price_tokens"])
        credit_cost = int(row["price_credits"])
        currency_mode = str(
            row["currency_mode"] or "tokens"
        )

        catalog.append({
            "category": category,
            "section": (
                "frame"
                if category in {"frame", "border"}
                else category
            ),
            "id": item_id,
            "name": row["display_name"],
            "cost": token_cost,
            "price_tokens": token_cost,
            "price_credits": credit_cost,
            "currency_mode": currency_mode,
            "description": row["description"],
            "rarity": row["rarity"],
            "image_url": row["image_url"],
            "metadata": metadata,
            "owned": (category, item_id) in owned,
            "equipped": is_equipped,
            "collectible": category in COLLECTIBLE_CATEGORIES
        })

    return web.json_response({
        "tokens": data["tokens"],
        "credits": data["credits"],
        "items": catalog,
        "owned": data["owned"],
        "equipped": data["equipped"],
        "seasonal_sections": seasonal_sections
    })


# PURCHASE ITEM - DUAL CURRENCY
async def buy_item(request):
    user_id = require_user(request)

    try:
        body = await request.json()
    except Exception:
        return json_error("Invalid request body.")

    category = body.get("category")
    item_id = body.get("item_id")

    if not isinstance(category, str) or not isinstance(item_id, str):
        return json_error("Choose a valid shop item.")

    if category not in SHOP_CATEGORIES:
        return json_error("That shop item does not exist.")

    pool = request.app["db"]

    try:
        async with pool.acquire() as conn:
            async with conn.transaction():

                asset = await conn.fetchrow("""
                    SELECT
                        display_name,
                        price_tokens,
                        price_credits,
                        currency_mode,
                        metadata_json
                    FROM onyx_asset_catalog
                    WHERE category=$1
                      AND item_id=$2
                      AND is_active=1
                      AND is_shop_item=1
                """, category, item_id)

                if not asset:
                    return json_error(
                        "That shop item does not exist.",
                        404
                    )
    
                # Do not allow purchases from hidden seasonal sections.
                metadata = asset["metadata_json"] or "{}"

                if isinstance(metadata, str):
                    try:
                        metadata = json.loads(metadata)
                    except (TypeError, json.JSONDecodeError):
                        metadata = {}

                if not isinstance(metadata, dict):
                    metadata = {}

                seasonal_section = metadata.get("seasonal_section")

                if seasonal_section:
                    section_active = await conn.fetchval("""
                        SELECT is_active
                        FROM onyx_seasonal_sections
                        WHERE section_id=$1
                    """, seasonal_section)

                    if not section_active:
                        return json_error(
                            "This seasonal section is currently unavailable.",
                            404
                        )

                name = asset["display_name"]
                token_cost = int(asset["price_tokens"])
                credit_cost = int(asset["price_credits"])

                currency_mode = str(
                    asset["currency_mode"] or "tokens"
                ).lower()

                if currency_mode not in {
                    "tokens",
                    "credits",
                    "both",
                    "free"
                }:
                    return json_error(
                        "This item's currency configuration is invalid.",
                        500
                    )

                if token_cost < 0 or credit_cost < 0:
                    return json_error(
                        "This item's price is invalid.",
                        500
                    )

                already = await conn.fetchval("""
                    SELECT 1
                    FROM onyx_prestige_owned
                    WHERE user_id=$1
                      AND category=$2
                      AND item_id=$3
                """, user_id, category, item_id)

                if already:
                    return json_error(
                        "You already own this item.",
                        409
                    )

                # Ensure and lock the Token wallet.
                await conn.execute("""
                    INSERT INTO onyx_prestige_wallet(user_id, tokens)
                    VALUES($1, 0)
                    ON CONFLICT(user_id) DO NOTHING
                """, user_id)

                wallet = await conn.fetchrow("""
                    SELECT tokens
                    FROM onyx_prestige_wallet
                    WHERE user_id=$1
                    FOR UPDATE
                """, user_id)

                remaining_tokens = int(wallet["tokens"])

                # Check Token requirements.
                if currency_mode in {"tokens", "both"}:
                    if remaining_tokens < token_cost:
                        return web.json_response({
                            "error": "Not enough Prestige Tokens.",
                            "tokens": remaining_tokens,
                            "required_tokens": token_cost
                        }, status=409)

                # Check Credits requirements.
                credit_wallet = await get_credit_balance(
                    conn,
                    user_id
                )

                remaining_credits = int(
                    credit_wallet["credits"]
                )

                if currency_mode in {"credits", "both"}:
                    if remaining_credits < credit_cost:
                        return web.json_response({
                            "error": "Not enough ONYX Credits.",
                            "credits": remaining_credits,
                            "required_credits": credit_cost
                        }, status=409)

                # Deduct Prestige Tokens when required.
                if currency_mode in {"tokens", "both"}:
                    await conn.execute("""
                        UPDATE onyx_prestige_wallet
                        SET tokens=tokens-$1
                        WHERE user_id=$2
                    """, token_cost, user_id)

                    remaining_tokens -= token_cost

                # Deduct ONYX Credits when required.
                if currency_mode in {"credits", "both"}:
                    if credit_cost > 0:
                        result = await spend_credits(
                            conn,
                            user_id,
                            credit_cost,
                            source="shop_purchase",
                            description=(
                                f"Shop purchase: {name} "
                                f"({category}:{item_id})"
                            )
                        )

                        if not result.get("ok"):
                            raise RuntimeError(
                                "Credit deduction failed."
                            )

                        remaining_credits = int(
                            result["credits"]
                        )

                # Record ownership.
                await conn.execute("""
                    INSERT INTO onyx_prestige_owned(
                        user_id,
                        category,
                        item_id
                    )
                    VALUES($1, $2, $3)
                """, user_id, category, item_id)

        return web.json_response({
            "ok": True,
            "message": f"Unlocked {name}.",
            "tokens": remaining_tokens,
            "credits": remaining_credits,
            "currency_mode": currency_mode,
            "category": category,
            "item_id": item_id
        })

    except asyncpg.UniqueViolationError:
        return json_error(
            "You already own this item.",
            409
        )

    except Exception:
        logging.exception("ONYX shop purchase failed")

        return json_error(
            "The purchase could not be completed. No currency was charged.",
            500
        )


# EQUIP COSMETIC
async def equip_item(request):
    user_id = require_user(request)

    try:
        body = await request.json()
    except Exception:
        return json_error("Invalid request body.")

    category = body.get("category")
    item_id = body.get("item_id")

    if not isinstance(category, str) or category not in SLOTS:
        return json_error("Choose a valid cosmetic slot.")

    if category == "title" and item_id == "":
        item_id = None
    elif not isinstance(item_id, str):
        return json_error("Choose a valid cosmetic.")

    column, default_value = SLOTS[category]

    if category in {"frame", "border"} and item_id == "":
        item_id = "default"

    async with request.app["db"].acquire() as conn:
        async with conn.transaction():

            await conn.execute("""
                INSERT INTO onyx_profile_equipped(user_id)
                VALUES($1)
                ON CONFLICT(user_id) DO NOTHING
            """, user_id)

            if item_id != default_value:
                asset = await conn.fetchrow("""
                    SELECT 1
                    FROM onyx_asset_catalog
                    WHERE category=$1
                      AND item_id=$2
                      AND is_active=1
                """, category, item_id)

                if not asset:
                    return json_error(
                        "That cosmetic is not available.",
                        404
                    )

                owned = await conn.fetchval("""
                    SELECT 1
                    FROM onyx_prestige_owned
                    WHERE user_id=$1
                      AND category=$2
                      AND item_id=$3
                """, user_id, category, item_id)

                if not owned:
                    return json_error(
                        "You must own that cosmetic before equipping it.",
                        403
                    )

            if category in {"frame", "border"}:
                selected_category = (
                    "frame"
                    if item_id == default_value
                    else category
                )

                await conn.execute("""
                    UPDATE onyx_profile_equipped
                    SET frame_id=$1,
                        frame_category=$2
                    WHERE user_id=$3
                """, item_id, selected_category, user_id)

            else:
                await conn.execute(
                    f"""
                    UPDATE onyx_profile_equipped
                    SET {column}=$1
                    WHERE user_id=$2
                    """,
                    item_id,
                    user_id
                )

    return web.json_response({
        "ok": True,
        "category": category,
        "equipped": item_id,
        "section": (
            "frame"
            if category in {"frame", "border"}
            else category
        )
    })


# INVENTORY
async def inventory(request):
    user_id = require_user(request)

    data = await get_profile_data(
        request.app["db"],
        user_id
    )

    return web.json_response(data)


# STARTUP / SHUTDOWN
async def on_startup(app):
    url = DATABASE_URL

    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]

    app["db"] = await asyncpg.create_pool(
        url,
        min_size=1,
        max_size=5,
        command_timeout=20
    )

    await ensure_tables(app["db"])
    await ensure_absolute_assets(app["db"])
    await ensure_currency_tables(app["db"])
    await ensure_server_owner_tables(app["db"])
    await ensure_management_tables(app["db"])
    await ensure_achievement_tables(app["db"])


async def on_cleanup(app):
    await app["db"].close()


# APPLICATION ROUTES
def create_app():
    app = web.Application(
        middlewares=[request_logging, cors_and_security],
        client_max_size=6 * 1024 * 1024
    )

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)

    app.router.add_get("/health", health)
    app.router.add_get("/auth/discord", login)
    app.router.add_get("/auth/discord/callback", oauth_callback)
    app.router.add_post("/auth/logout", logout)

    app.router.add_get("/api/me", me)
    app.router.add_get("/api/developer/access", developer_access)

    register_owner_routes(
        app,
        require_user,
        BOT_OWNER_ID
    )

    # OWNER-ONLY GLOBAL WATCHDOG
    register_watchdog_routes(
        app,
        require_user,
        BOT_OWNER_ID
    )

    # OWNER-ONLY ARCADE CONTROL CENTER
    register_arcade_routes(
        app,
        require_user,
        BOT_OWNER_ID
    )

    app.router.add_get("/api/guilds", get_manageable_guilds)

    register_server_owner_routes(app, require_user)
    register_management_routes(app)

    app.router.add_get("/api/shop", shop_catalog)
    app.router.add_post("/api/shop/buy", buy_item)
    app.router.add_post("/api/equip", equip_item)
    app.router.add_get("/api/inventory", inventory)

    register_profile_card_route(app, require_user, get_profile_card_display_name)
    register_profile_customization_routes(app)
    register_achievement_routes(app, require_user)

    # MEMBER DAILY CHALLENGES
    register_daily_challenge_routes(app, require_user)

    register_command_routes(app)

    return app


if __name__ == "__main__":
    web.run_app(
        create_app(),
        host="0.0.0.0",
        port=PORT
    )
