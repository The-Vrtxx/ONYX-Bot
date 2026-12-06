
"""ONYX earning activities, member drops, and scheduled care packages."""

import logging
import random
import uuid
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands, tasks

from currency_system import (
    MAX_CREDITS,
    ensure_currency_tables,
    get_credit_balance,
    grant_credits,
    spend_credits,
    update_discord_user_profile,
)

from cogs.economy._common import make_embed, money

from cogs.economy._owner_settings import (
    activity_is_enabled,
    economy_is_enabled as owner_economy_is_enabled,
    get_activity_settings,
    get_owner_economy_settings,
)

from daily_challenge_tracking import record_daily_activity_success

log = logging.getLogger(__name__)


ACTIVITIES = {
    "fish": {
        "minimum": 20, "maximum": 100, "cooldown": 300, "emoji": "🎣",
        "success": [
            "You caught a decent fish!",
            "A nice catch! Not a bad day on the water.",
            "You found a quiet fishing spot and got lucky.",
        ],
    },
    "hunt": {
        "minimum": 40, "maximum": 180, "cooldown": 600, "emoji": "🏹",
        "success": [
            "Your hunting trip was successful!",
            "You tracked down something valuable.",
            "A successful trip earned you some Credits.",
        ],
    },
    "search": {
        "minimum": 10, "maximum": 90, "cooldown": 180, "emoji": "🔎",
        "success": [
            "You found something valuable!",
            "You discovered some forgotten Credits.",
            "Your search turned up a nice reward.",
        ],
    },
}

CRIME_COOLDOWN = 900
CRIME_REWARD_MIN = 80
CRIME_REWARD_MAX = 300
CRIME_FAILURE_CHANCE = 0.40
CRIME_FINE_MIN = 20
CRIME_FINE_MAX = 100
DROP_SECONDS = 60
CARE_PACKAGE_SECONDS = 60
CARE_PACKAGE_DEFAULT_MIN = 100
CARE_PACKAGE_DEFAULT_MAX = 500


# ---------------------------------------------------------------------------
# SCHEDULE HELPERS
# ---------------------------------------------------------------------------

def calculate_next_care_drop(
    schedule_mode,
    interval_minutes,
    daily_times,
    timezone_name,
):
    """Return the next scheduled instant as an aware UTC datetime."""

    now_utc = datetime.now(timezone.utc)

    if schedule_mode == "interval":
        return now_utc + timedelta(minutes=int(interval_minutes))

    if schedule_mode != "daily":
        raise ValueError("Unknown care-package schedule mode")

    zone = ZoneInfo(timezone_name)
    local_now = now_utc.astimezone(zone)
    candidates = []

    for day_offset in range(3):
        day = local_now.date() + timedelta(days=day_offset)

        for value in daily_times or []:
            hour, minute = map(int, value.split(":"))

            candidate = datetime(
                day.year,
                day.month,
                day.day,
                hour,
                minute,
                tzinfo=zone,
            )

            if candidate > local_now:
                candidates.append(candidate)

    if not candidates:
        return now_utc + timedelta(days=1)

    return min(candidates).astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# DATABASE
# ---------------------------------------------------------------------------

async def ensure_earning_tables(pool):
    await ensure_currency_tables(pool)

    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_economy_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                daily_reward BIGINT NOT NULL DEFAULT 500,
                weekly_reward BIGINT NOT NULL DEFAULT 2500,
                work_min BIGINT NOT NULL DEFAULT 100,
                work_max BIGINT NOT NULL DEFAULT 300,
                beg_min BIGINT NOT NULL DEFAULT 10,
                beg_max BIGINT NOT NULL DEFAULT 100,
                daily_cooldown INTEGER NOT NULL DEFAULT 86400,
                weekly_cooldown INTEGER NOT NULL DEFAULT 604800,
                work_cooldown INTEGER NOT NULL DEFAULT 3600,
                beg_cooldown INTEGER NOT NULL DEFAULT 1800,
                min_bet BIGINT NOT NULL DEFAULT 10,
                max_bet BIGINT NOT NULL DEFAULT 100000,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                updated_by BIGINT,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            INSERT INTO onyx_economy_settings (id)
            VALUES (1) ON CONFLICT (id) DO NOTHING
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_economy_earning_cooldowns (
                user_id BIGINT NOT NULL,
                action TEXT NOT NULL,
                next_claim_at TIMESTAMPTZ NOT NULL,
                PRIMARY KEY (user_id, action)
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_economy_drops (
                drop_id TEXT PRIMARY KEY,
                creator_id BIGINT NOT NULL,
                amount BIGINT NOT NULL,
                channel_id BIGINT NOT NULL,
                guild_id BIGINT,
                message_id BIGINT,
                status TEXT NOT NULL DEFAULT 'pending',
                winner_id BIGINT,
                expires_at TIMESTAMPTZ NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_economy_care_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                enabled BOOLEAN NOT NULL DEFAULT FALSE,
                minimum BIGINT NOT NULL DEFAULT 100,
                maximum BIGINT NOT NULL DEFAULT 500,
                updated_by BIGINT,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        await conn.execute("""
            INSERT INTO onyx_economy_care_settings (id)
            VALUES (1) ON CONFLICT (id) DO NOTHING
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_economy_care_channels (
                guild_id BIGINT NOT NULL,
                channel_id BIGINT NOT NULL,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                next_drop_at TIMESTAMPTZ NOT NULL
                    DEFAULT (CURRENT_TIMESTAMP + INTERVAL '60 minutes'),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (guild_id, channel_id)
            )
        """)

        await conn.execute("""
            ALTER TABLE onyx_economy_care_channels
            ADD COLUMN IF NOT EXISTS schedule_mode
                TEXT NOT NULL DEFAULT 'interval'
        """)

        await conn.execute("""
            ALTER TABLE onyx_economy_care_channels
            ADD COLUMN IF NOT EXISTS interval_minutes
                INTEGER NOT NULL DEFAULT 60
        """)

        await conn.execute("""
            ALTER TABLE onyx_economy_care_channels
            ADD COLUMN IF NOT EXISTS daily_times
                TEXT[] NOT NULL DEFAULT ARRAY['12:00']
        """)

        await conn.execute("""
            ALTER TABLE onyx_economy_care_channels
            ADD COLUMN IF NOT EXISTS timezone
                TEXT NOT NULL DEFAULT 'America/New_York'
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_economy_care_packages (
                package_id TEXT PRIMARY KEY,
                guild_id BIGINT NOT NULL,
                channel_id BIGINT NOT NULL,
                message_id BIGINT,
                amount BIGINT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                winner_id BIGINT,
                expires_at TIMESTAMPTZ NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


async def economy_enabled(bot):
    """Check both legacy and owner-controlled global economy switches."""

    async with bot.db.pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT enabled FROM onyx_economy_settings WHERE id = 1"
        )

    return bool(
        row and row["enabled"]
    ) and await owner_economy_is_enabled(bot.db.pool)


async def claim_cooldown(bot, user_id, action, seconds):
    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow("""
                INSERT INTO onyx_economy_earning_cooldowns (
                    user_id, action, next_claim_at
                ) VALUES (
                    $1, $2, CURRENT_TIMESTAMP + ($3 * INTERVAL '1 second')
                )
                ON CONFLICT (user_id, action) DO UPDATE
                SET next_claim_at =
                    CURRENT_TIMESTAMP + ($3 * INTERVAL '1 second')
                WHERE onyx_economy_earning_cooldowns.next_claim_at
                    <= CURRENT_TIMESTAMP
                RETURNING next_claim_at
            """, user_id, action, seconds)

            if row:
                return True, None

            next_at = await conn.fetchval("""
                SELECT next_claim_at
                FROM onyx_economy_earning_cooldowns
                WHERE user_id = $1 AND action = $2
            """, user_id, action)

            return False, next_at


def cooldown_text(next_at):
    if not next_at:
        return "Please try again shortly."

    remaining = max(
        1,
        int(
            (next_at - datetime.now(timezone.utc)).total_seconds()
        ),
    )

    minutes, seconds = divmod(remaining, 60)

    return (
        f"Try again in **{minutes}m {seconds}s**."
        if minutes
        else f"Try again in **{seconds}s**."
    )


# ---------------------------------------------------------------------------
# CLAIM BUTTON
# ---------------------------------------------------------------------------

class RewardClaimView(discord.ui.View):
    """Persistent claim button for member drops and care packages."""

    def __init__(self, cog, reward_type, reward_id):
        super().__init__(timeout=None)

        self.cog = cog
        self.reward_type = reward_type
        self.reward_id = str(reward_id)

        button = discord.ui.Button(
            label="Claim Credits",
            emoji="🎁",
            style=discord.ButtonStyle.success,
            custom_id=f"onyx:{reward_type}:{reward_id}",
        )

        button.callback = self.claim
        self.add_item(button)

    async def claim(self, interaction: discord.Interaction):
        await self.cog.claim_reward_button(
            interaction,
            self.reward_type,
            self.reward_id,
            self,
        )


# ---------------------------------------------------------------------------
# MAIN COG
# ---------------------------------------------------------------------------

class Earning(commands.Cog):
    """Extra ONYX Credits earning activities and reward drops."""

    def __init__(self, bot):
        self.bot = bot
        self.expiration_worker.start()
        self.care_package_worker.start()

    async def cog_load(self):
        if self.bot.db.backend != "postgres":
            return

        await ensure_earning_tables(self.bot.db.pool)
        await get_owner_economy_settings(self.bot.db.pool)
        await self.restore_views()

    def cog_unload(self):
        self.expiration_worker.cancel()
        self.care_package_worker.cancel()

    async def available(self, ctx):
        if self.bot.db.backend != "postgres":
            await ctx.send(
                "ONYX Credits require the PostgreSQL database."
            )
            return False

        if not await economy_enabled(self.bot):
            await ctx.send(
                "The ONYX economy is currently disabled."
            )
            return False

        return True

    async def restore_views(self):
        async with self.bot.db.pool.acquire() as conn:
            drops = await conn.fetch("""
                SELECT drop_id, message_id
                FROM onyx_economy_drops
                WHERE status = 'pending'
                  AND expires_at > CURRENT_TIMESTAMP
                  AND message_id IS NOT NULL
            """)

            packages = await conn.fetch("""
                SELECT package_id, message_id
                FROM onyx_economy_care_packages
                WHERE status = 'pending'
                  AND expires_at > CURRENT_TIMESTAMP
                  AND message_id IS NOT NULL
            """)

        for row in drops:
            self.bot.add_view(
                RewardClaimView(self, "drop", row["drop_id"]),
                message_id=int(row["message_id"]),
            )

        for row in packages:
            self.bot.add_view(
                RewardClaimView(self, "care", row["package_id"]),
                message_id=int(row["message_id"]),
            )

    # ------------------------------------------------------------------
    # RANDOM EARNING ACTIVITIES
    # ------------------------------------------------------------------

    async def run_activity(self, ctx, action):
        if not await self.available(ctx):
            return

        if not await activity_is_enabled(self.bot.db.pool, action):
            return await ctx.send(
                f"The **{action}** activity is currently disabled."
            )

        settings = await get_activity_settings(
            self.bot.db.pool,
            action,
        )

        if not settings:
            return await ctx.send(
                "These economy settings could not be loaded."
            )

        allowed, next_at = await claim_cooldown(
            self.bot,
            ctx.author.id,
            action,
            int(settings["cooldown"]),
        )

        if not allowed:
            return await ctx.send(
                f"⏳ {cooldown_text(next_at)}"
            )

        amount = random.randint(
            int(settings["minimum"]),
            int(settings["maximum"]),
        )

        activity = ACTIVITIES[action]
        description = random.choice(activity["success"])

        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                await update_discord_user_profile(
                    conn,
                    ctx.author.id,
                    display_name=ctx.author.display_name,
                    username=ctx.author.name,
                )

                result = await grant_credits(
                    conn,
                    ctx.author.id,
                    amount,
                    source=f"earning_{action}",
                    description=f"ONYX {action} activity",
                    reference_id=uuid.uuid4().hex,
                )

        if not result.get("ok"):
            return await ctx.send(
                "Something went wrong while awarding your Credits."
            )

                try:
            await record_daily_activity_success(
                self.bot,
                ctx.author.id,
                action,
            )
        except Exception:
            log.exception(
                "Could not record Daily Challenge progress "
                "for user %s, activity %s.",
                ctx.author.id,
                action,
            )

        await ctx.send(embed=make_embed(
            f"{activity['emoji']} {action.upper()}",
            f"{description}\n\n"
            f"**You earned:** {money(amount)}\n"
            f"**New balance:** {money(result['credits'])}",
        ))

    @commands.command(name="fish")
    async def fish(self, ctx):
        """Go fishing to earn ONYX Credits."""
        await self.run_activity(ctx, "fish")

    @commands.command(name="hunt")
    async def hunt(self, ctx):
        """Go hunting to earn ONYX Credits."""
        await self.run_activity(ctx, "hunt")

    @commands.command(name="search")
    async def search(self, ctx):
        """Search for hidden ONYX Credits."""
        await self.run_activity(ctx, "search")

    # ------------------------------------------------------------------
    # CRIME
    # ------------------------------------------------------------------

    @commands.command(name="crime")
    async def crime(self, ctx):
        """Attempt a risky crime for a larger Credits reward."""

        if not await self.available(ctx):
            return

        if not await activity_is_enabled(self.bot.db.pool, "crime"):
            return await ctx.send(
                "The **crime** activity is currently disabled."
            )

        settings = await get_activity_settings(
            self.bot.db.pool,
            "crime",
        )

        if not settings:
            return await ctx.send(
                "These economy settings could not be loaded."
            )

        allowed, next_at = await claim_cooldown(
            self.bot,
            ctx.author.id,
            "crime",
            int(settings["cooldown"]),
        )

        if not allowed:
            return await ctx.send(
                f"🚨 {cooldown_text(next_at)}"
            )

        success_chance = int(
            settings.get("success_chance", 60)
        )

        if random.randint(1, 100) > success_chance:
            fine = random.randint(
                int(settings["fine_minimum"]),
                int(settings["fine_maximum"]),
            )

            async with self.bot.db.pool.acquire() as conn:
                async with conn.transaction():
                    wallet = await get_credit_balance(
                        conn,
                        ctx.author.id,
                    )

                    fine = min(
                        fine,
                        int(wallet["credits"]),
                    )

                    if fine:
                        await spend_credits(
                            conn,
                            ctx.author.id,
                            fine,
                            "earning_crime_fine",
                            "Failed ONYX crime attempt",
                        )

                    balance = await get_credit_balance(
                        conn,
                        ctx.author.id,
                    )

            return await ctx.send(embed=make_embed(
                "🚔 BUSTED!",
                "Your crime attempt failed and you were caught.\n\n"
                f"**Fine:** {money(fine)}\n"
                f"**Remaining balance:** {money(balance['credits'])}",
                color=discord.Color.red(),
            ))

        amount = random.randint(
            int(settings["minimum"]),
            int(settings["maximum"]),
        )

        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                await update_discord_user_profile(
                    conn,
                    ctx.author.id,
                    display_name=ctx.author.display_name,
                    username=ctx.author.name,
                )

                result = await grant_credits(
                    conn,
                    ctx.author.id,
                    amount,
                    source="earning_crime",
                    description="Successful ONYX crime activity",
                    reference_id=uuid.uuid4().hex,
                )

        if not result.get("ok"):
            return await ctx.send(
                "Your reward could not be processed."
            )

        await ctx.send(embed=make_embed(
            "💰 CRIME SUCCESSFUL",
            "You pulled off the job and escaped!\n\n"
            f"**You earned:** {money(amount)}\n"
            f"**New balance:** {money(result['credits'])}",
        ))

    # ------------------------------------------------------------------
    # MEMBER-FUNDED DROPS
    # ------------------------------------------------------------------

    @commands.command(name="drop")
    async def drop(self, ctx, amount: int):
        """Create a member-funded Credits drop. Usage: ,drop <amount>"""

        if not await self.available(ctx):
            return

        if amount <= 0 or amount > MAX_CREDITS:
            return await ctx.send(
                "Enter a valid positive Credits amount."
            )

        drop_id = uuid.uuid4().hex

        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                result = await spend_credits(
                    conn,
                    ctx.author.id,
                    amount,
                    "member_drop",
                    f"Created ONYX Credits drop {drop_id}",
                )

                if not result.get("ok"):
                    return await ctx.send(
                        f"You need {money(amount)} to create this drop. "
                        f"Your balance is {money(result['credits'])}."
                    )

                await conn.execute("""
                    INSERT INTO onyx_economy_drops (
                        drop_id,
                        creator_id,
                        amount,
                        channel_id,
                        guild_id,
                        expires_at
                    ) VALUES (
                        $1, $2, $3, $4, $5,
                        CURRENT_TIMESTAMP + INTERVAL '60 seconds'
                    )
                """,
                    drop_id,
                    ctx.author.id,
                    amount,
                    ctx.channel.id,
                    ctx.guild.id if ctx.guild else None,
                )

        embed = make_embed(
            "🎁 ONYX CREDITS DROP",
            f"{ctx.author.mention} has dropped **{money(amount)}**!\n\n"
            "The first eligible member to claim it gets everything.\n"
            "**Time limit:** 60 seconds\n"
            "The person who created the drop cannot claim it.",
        )

        view = RewardClaimView(self, "drop", drop_id)

        try:
            message = await ctx.send(
                embed=embed,
                view=view,
            )

            async with self.bot.db.pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE onyx_economy_drops
                    SET message_id = $1
                    WHERE drop_id = $2
                    """,
                    message.id,
                    drop_id,
                )

            self.bot.add_view(
                view,
                message_id=message.id,
            )

        except Exception:
            await self.refund_drop(drop_id)
            raise

    async def refund_drop(self, drop_id):
        """Refund an unclaimed member drop exactly once."""

        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow("""
                    UPDATE onyx_economy_drops
                    SET status = 'refunded'
                    WHERE drop_id = $1 AND status = 'pending'
                    RETURNING creator_id, amount
                """, str(drop_id))

                if not row:
                    return False

                await grant_credits(
                    conn,
                    int(row["creator_id"]),
                    int(row["amount"]),
                    source="member_drop_refund",
                    description="Refund for unclaimed ONYX drop",
                    reference_id=str(drop_id),
                )

        return True

    # ------------------------------------------------------------------
    # CLAIM HANDLER
    # ------------------------------------------------------------------

    async def claim_reward_button(
        self,
        interaction,
        reward_type,
        reward_id,
        view,
    ):
        if self.bot.db.backend != "postgres":
            return await interaction.response.send_message(
                "The ONYX economy is unavailable.",
                ephemeral=True,
            )

        if not await economy_enabled(self.bot):
            return await interaction.response.send_message(
                "The ONYX economy is currently disabled.",
                ephemeral=True,
            )

        row = None
        updated = None
        result = None

        async with self.bot.db.pool.acquire() as conn:
            async with conn.transaction():

                if reward_type == "drop":
                    row = await conn.fetchrow("""
                        SELECT creator_id, amount
                        FROM onyx_economy_drops
                        WHERE drop_id = $1
                          AND status = 'pending'
                          AND expires_at > CURRENT_TIMESTAMP
                        FOR UPDATE
                    """, str(reward_id))

                    if (
                        row
                        and int(row["creator_id"]) == interaction.user.id
                    ):
                        return await interaction.response.send_message(
                            "You cannot claim your own drop!",
                            ephemeral=True,
                        )

                    if row:
                        updated = await conn.fetchrow("""
                            UPDATE onyx_economy_drops
                            SET status = 'claimed', winner_id = $1
                            WHERE drop_id = $2
                              AND status = 'pending'
                              AND expires_at > CURRENT_TIMESTAMP
                            RETURNING amount
                        """,
                            interaction.user.id,
                            str(reward_id),
                        )

                        if updated:
                            result = await grant_credits(
                                conn,
                                interaction.user.id,
                                int(updated["amount"]),
                                source="member_drop_claim",
                                description="Claimed an ONYX member drop",
                                reference_id=str(reward_id),
                            )

                elif reward_type == "care":
                    row = await conn.fetchrow("""
                        SELECT amount
                        FROM onyx_economy_care_packages
                        WHERE package_id = $1
                          AND status = 'pending'
                          AND expires_at > CURRENT_TIMESTAMP
                        FOR UPDATE
                    """, str(reward_id))

                    if row:
                        updated = await conn.fetchrow("""
                            UPDATE onyx_economy_care_packages
                            SET status = 'claimed', winner_id = $1
                            WHERE package_id = $2
                              AND status = 'pending'
                              AND expires_at > CURRENT_TIMESTAMP
                            RETURNING amount
                        """,
                            interaction.user.id,
                            str(reward_id),
                        )

                        if updated:
                            result = await grant_credits(
                                conn,
                                interaction.user.id,
                                int(updated["amount"]),
                                source="care_package_claim",
                                description="Claimed an ONYX care package",
                                reference_id=str(reward_id),
                            )

                else:
                    return await interaction.response.send_message(
                        "This reward type is not supported.",
                        ephemeral=True,
                    )

        if not row or not updated:
            view.stop()

            for child in view.children:
                child.disabled = True

            try:
                await interaction.response.edit_message(view=view)
            except discord.HTTPException:
                pass

            return

        if not result or not result.get("ok"):
            return await interaction.response.send_message(
                "Your reward could not be processed. Please contact staff.",
                ephemeral=True,
            )

        view.stop()

        for child in view.children:
            child.disabled = True

        await interaction.response.edit_message(
            embed=make_embed(
                "🎉 REWARD CLAIMED",
                f"{interaction.user.mention} claimed "
                f"**{money(updated['amount'])}**!\n\n"
                "This reward has already been claimed.",
            ),
            view=view,
        )

        try:
            await interaction.followup.send(
                f"🎉 You received {money(updated['amount'])}!",
                ephemeral=True,
            )
        except discord.HTTPException:
            pass

    # ------------------------------------------------------------------
    # EXPIRATION WORKER
    # ------------------------------------------------------------------

    @tasks.loop(seconds=10)
    async def expiration_worker(self):
        if self.bot.db.backend != "postgres":
            return

        async with self.bot.db.pool.acquire() as conn:
            expired_drops = await conn.fetch("""
                SELECT drop_id
                FROM onyx_economy_drops
                WHERE status = 'pending'
                  AND expires_at <= CURRENT_TIMESTAMP
                LIMIT 100
            """)

            expired_packages = await conn.fetch("""
                UPDATE onyx_economy_care_packages
                SET status = 'expired'
                WHERE status = 'pending'
                  AND expires_at <= CURRENT_TIMESTAMP
                RETURNING channel_id, message_id
            """)

        for row in expired_drops:
            await self.refund_drop(row["drop_id"])

        for row in expired_packages:
            await self.disable_message(
                row["channel_id"],
                row["message_id"],
                "⏰ This care package expired without being claimed.",
            )

    @expiration_worker.before_loop
    async def before_expiration_worker(self):
        await self.bot.wait_until_ready()

    async def disable_message(
        self,
        channel_id,
        message_id,
        message,
    ):
        if not message_id:
            return

        channel = self.bot.get_channel(int(channel_id))

        if not channel:
            return

        try:
            msg = await channel.fetch_message(int(message_id))
            await msg.edit(content=message, view=None)

        except (
            discord.NotFound,
            discord.Forbidden,
            discord.HTTPException,
        ):
            pass

    # ------------------------------------------------------------------
    # SCHEDULED ONYX CARE PACKAGES
    # ------------------------------------------------------------------

    @tasks.loop(seconds=30)
    async def care_package_worker(self):
        """
        Deliver scheduled care packages.

        Errors are logged instead of stopping the worker.
        Failed destinations are retried after one minute.
        """
        due = None

        try:
            if self.bot.db.backend != "postgres":
                return

            if not await economy_enabled(self.bot):
                return

            async with self.bot.db.pool.acquire() as conn:
                settings = await conn.fetchrow("""
                    SELECT enabled, minimum, maximum
                    FROM onyx_economy_care_settings
                    WHERE id = 1
                """)

            if not settings or not settings["enabled"]:
                return

            minimum = int(settings["minimum"])
            maximum = int(settings["maximum"])

            if minimum < 1 or maximum < minimum or maximum > MAX_CREDITS:
                log.error(
                    "Invalid care-package limits: minimum=%s maximum=%s",
                    minimum, maximum
                )
                return

            async with self.bot.db.pool.acquire() as conn:
                async with conn.transaction():
                    due = await conn.fetchrow("""
                        SELECT guild_id, channel_id, schedule_mode,
                               interval_minutes, daily_times, timezone
                        FROM onyx_economy_care_channels
                        WHERE enabled = TRUE
                          AND next_drop_at <= CURRENT_TIMESTAMP
                        ORDER BY next_drop_at ASC
                        FOR UPDATE SKIP LOCKED
                        LIMIT 1
                    """)

                    if not due:
                        return

                    try:
                        next_drop = calculate_next_care_drop(
                            due["schedule_mode"],
                            due["interval_minutes"],
                            due["daily_times"],
                            due["timezone"],
                        )
                    except (ValueError, TypeError, KeyError):
                        log.exception(
                            "Invalid care-package schedule for guild=%s channel=%s",
                            due["guild_id"], due["channel_id"]
                        )
                        next_drop = (
                            datetime.now(timezone.utc)
                            + timedelta(minutes=1)
                        )

                    await conn.execute("""
                        UPDATE onyx_economy_care_channels
                        SET next_drop_at = $1,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE guild_id = $2 AND channel_id = $3
                    """, next_drop, due["guild_id"], due["channel_id"])

            guild_id = int(due["guild_id"])
            channel_id = int(due["channel_id"])

            # Fetch destinations when they are missing from cache.
            guild = self.bot.get_guild(guild_id)

            if guild is None:
                await self.bot.fetch_guild(guild_id)

            channel = self.bot.get_channel(channel_id)

            if channel is None:
                channel = await self.bot.fetch_channel(channel_id)

            if not hasattr(channel, "send"):
                raise RuntimeError(
                    f"Channel {channel_id} cannot receive messages."
                )

            amount = random.randint(minimum, maximum)
            package_id = uuid.uuid4().hex

            async with self.bot.db.pool.acquire() as conn:
                await conn.execute("""
                    INSERT INTO onyx_economy_care_packages (
                        package_id, guild_id, channel_id,
                        amount, expires_at
                    ) VALUES (
                        $1, $2, $3, $4,
                        CURRENT_TIMESTAMP + INTERVAL '60 seconds'
                    )
                """, package_id, guild_id, channel_id, amount)

            embed = make_embed(
                "🎁 ONYX CARE PACKAGE",
                "ONYX has dropped a free Credits package!\n\n"
                f"**Package value:** {money(amount)}\n"
                "**Available for:** 60 seconds\n\n"
                "The first eligible member to click the button receives "
                "the entire package.",
            )

            view = RewardClaimView(self, "care", package_id)

            try:
                message = await channel.send(embed=embed, view=view)

                async with self.bot.db.pool.acquire() as conn:
                    await conn.execute("""
                        UPDATE onyx_economy_care_packages
                        SET message_id = $1
                        WHERE package_id = $2
                    """, message.id, package_id)

                self.bot.add_view(view, message_id=message.id)

                log.info(
                    "Care package sent: package=%s guild=%s channel=%s "
                    "amount=%s message=%s",
                    package_id, guild_id, channel_id, amount, message.id
                )

            except Exception:
                log.exception(
                    "Care-package delivery failed: guild=%s channel=%s",
                    guild_id, channel_id
                )

                async with self.bot.db.pool.acquire() as conn:
                    await conn.execute("""
                        UPDATE onyx_economy_care_packages
                        SET status = 'cancelled'
                        WHERE package_id = $1 AND status = 'pending'
                    """, package_id)

                    await conn.execute("""
                        UPDATE onyx_economy_care_channels
                        SET next_drop_at =
                            CURRENT_TIMESTAMP + INTERVAL '1 minute',
                            updated_at = CURRENT_TIMESTAMP
                        WHERE guild_id = $1 AND channel_id = $2
                    """, guild_id, channel_id)

        except Exception:
            log.exception(
                "Care-package worker tick failed. "
                "The worker will continue running."
            )

            if due:
                try:
                    async with self.bot.db.pool.acquire() as conn:
                        await conn.execute("""
                            UPDATE onyx_economy_care_channels
                            SET next_drop_at =
                                CURRENT_TIMESTAMP + INTERVAL '1 minute',
                                updated_at = CURRENT_TIMESTAMP
                            WHERE guild_id = $1
                              AND channel_id = $2
                              AND enabled = TRUE
                        """, int(due["guild_id"]), int(due["channel_id"]))
                except Exception:
                    log.exception("Could not schedule care-package retry.")

    @care_package_worker.before_loop
    async def before_care_package_worker(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Earning(bot))
