
"""ONYX XP Rewards
Daily and weekly XP claims, voice XP, reaction XP, and shared reward tracking.
Uses the existing global Levels cog and respects the global Double XP setting.
"""

import logging
from datetime import datetime, timezone

import discord
from discord.ext import commands, tasks


log = logging.getLogger(__name__)

DAILY_XP = 250
WEEKLY_XP = 800

VOICE_XP = 25
VOICE_INTERVAL_MINUTES = 5
VOICE_DAILY_CAP = 240

REACTION_XP = 10
REACTION_DAILY_CAP = 50


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


def utc_week():
    now = datetime.now(timezone.utc)
    year, week, _ = now.isocalendar()
    return f"{year}-W{week:02d}"


class XPRewards(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        await self.bot.db.execute("""
            CREATE TABLE IF NOT EXISTS onyx_xp_reward_claims (
                user_id BIGINT NOT NULL,
                reward_key TEXT NOT NULL,
                period_key TEXT NOT NULL,
                claimed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, reward_key, period_key)
            )
        """)

        await self.bot.db.execute("""
            CREATE TABLE IF NOT EXISTS onyx_xp_reward_limits (
                user_id BIGINT NOT NULL,
                reward_key TEXT NOT NULL,
                period_key TEXT NOT NULL,
                amount INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, reward_key, period_key)
            )
        """)

        await self.bot.db.execute("""
            CREATE TABLE IF NOT EXISTS onyx_xp_reward_events (
                event_key TEXT PRIMARY KEY,
                user_id BIGINT NOT NULL,
                reward_key TEXT NOT NULL,
                base_amount INTEGER NOT NULL,
                awarded_amount INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        if not self.voice_rewards.is_running():
            self.voice_rewards.start()

        log.info("ONYX XP Rewards loaded.")

    def cog_unload(self):
        self.voice_rewards.cancel()

    async def get_levels(self):
        levels = self.bot.get_cog("Levels")
        if levels is None:
            raise RuntimeError("The ONYX Levels cog is not loaded.")
        return levels

    async def apply_double_xp(self, amount):
        levels = await self.get_levels()
        settings = await levels.get_leveling_settings()
        return amount * 2 if settings.get("double_xp_enabled") else amount

    async def award_activity(
        self,
        user_id,
        reward_key,
        base_amount,
        event_key=None,
        daily_cap=None,
    ):
        """Award XP once per event, optionally respecting a daily cap."""

        user_id = int(user_id)
        base_amount = int(base_amount)

        if base_amount <= 0:
            return False

        if not await self.bot.get_cog("Levels").feature_enabled("leveling"):
            return False

        if event_key is None:
            event_key = (
                f"{reward_key}:{user_id}:{datetime.now(timezone.utc).timestamp()}"
            )

        existing = await self.bot.db.fetchone(
            "SELECT event_key FROM onyx_xp_reward_events WHERE event_key=?",
            (event_key,),
        )

        if existing:
            return False

        amount = await self.apply_double_xp(base_amount)

        if daily_cap is not None:
            day = utc_day()

            current = await self.bot.db.fetchone(
                """
                SELECT amount
                FROM onyx_xp_reward_limits
                WHERE user_id=? AND reward_key=? AND period_key=?
                """,
                (user_id, reward_key, day),
            )

            already_earned = int(current["amount"]) if current else 0
            remaining = max(0, int(daily_cap) - already_earned)

            amount = min(amount, remaining)

            if amount <= 0:
                return False

        inserted = await self.bot.db.fetchone(
            """
            INSERT INTO onyx_xp_reward_events
                (event_key, user_id, reward_key, base_amount, awarded_amount)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(event_key) DO NOTHING
            RETURNING event_key
            """,
            (event_key, user_id, reward_key, base_amount, amount),
        )

        if not inserted:
            return False

        if daily_cap is not None:
            await self.bot.db.execute(
                """
                INSERT INTO onyx_xp_reward_limits
                    (user_id, reward_key, period_key, amount)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, reward_key, period_key)
                DO UPDATE SET amount =
                    onyx_xp_reward_limits.amount + excluded.amount
                """,
                (user_id, reward_key, utc_day(), amount),
            )

        levels = await self.get_levels()
        await levels.add_xp(user_id, amount)

        return True

    async def claim_period_reward(
        self,
        ctx,
        reward_key,
        period_key,
        amount,
        label,
    ):
        user_id = ctx.author.id

        inserted = await self.bot.db.fetchone(
            """
            INSERT INTO onyx_xp_reward_claims
                (user_id, reward_key, period_key)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, reward_key, period_key) DO NOTHING
            RETURNING user_id
            """,
            (user_id, reward_key, period_key),
        )

        if not inserted:
            return await ctx.send(
                f"You have already claimed your **{label} XP** reward "
                f"for this period."
            )

        awarded = await self.apply_double_xp(amount)

        levels = await self.get_levels()
        await levels.add_xp(user_id, awarded)

        await ctx.send(
            f"🎉 {ctx.author.mention}, you claimed your **{label} reward!**\n"
            f"✨ You earned **{awarded:,} XP**."
        )

    @commands.command(name="daily")
    async def daily(self, ctx):
        """Claim your daily XP reward."""
        await self.claim_period_reward(
            ctx,
            "daily",
            utc_day(),
            DAILY_XP,
            "Daily",
        )

    @commands.command(name="weekly")
    async def weekly(self, ctx):
        """Claim your weekly XP reward."""
        await self.claim_period_reward(
            ctx,
            "weekly",
            utc_week(),
            WEEKLY_XP,
            "Weekly",
        )

    @tasks.loop(minutes=VOICE_INTERVAL_MINUTES)
    async def voice_rewards(self):
        """Award XP to non-bot members actively connected to voice."""

        if not await self.bot.get_cog("Levels").feature_enabled("leveling"):
            return

        for guild in self.bot.guilds:
            for channel in guild.voice_channels:
                for member in channel.members:
                    if member.bot:
                        continue

                    if member.voice is None:
                        continue

                    if member.voice.self_deaf or member.voice.deaf:
                        continue

                    if member.voice.afk:
                        continue

                    try:
                        await self.award_activity(
                            member.id,
                            "voice",
                            VOICE_XP,
                            event_key=(
                                f"voice:{member.id}:"
                                f"{int(datetime.now(timezone.utc).timestamp()) // "
                                f"(VOICE_INTERVAL_MINUTES * 60)}"
                            ),
                            daily_cap=VOICE_DAILY_CAP,
                        )
                    except Exception:
                        log.exception(
                            "Could not award voice XP to user %s",
                            member.id,
                        )

    @voice_rewards.before_loop
    async def before_voice_rewards(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction, user):
        """Award small amounts of XP for adding reactions."""

        if user.bot:
            return

        if not reaction.message.guild:
            return

        try:
            await self.award_activity(
                user.id,
                "reaction",
                REACTION_XP,
                event_key=(
                    f"reaction:{reaction.message.id}:"
                    f"{user.id}:{reaction.emoji}"
                ),
                daily_cap=REACTION_DAILY_CAP,
            )
        except Exception:
            log.exception(
                "Could not award reaction XP to user %s",
                user.id,
            )


async def setup(bot):
    await bot.add_cog(XPRewards(bot))
