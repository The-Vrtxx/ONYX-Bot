"""
ONYX XP Rewards
----------------
Additional global XP activities. All rewards route through the existing
Levels.add_xp() method and read the existing global Double XP setting.

Install as: cogs/leveling/xp_rewards.py
The bot's recursive cog loader should discover this file automatically.
"""

from datetime import datetime, timezone, timedelta
import asyncio

import discord
from discord.ext import commands, tasks


# Reward values are the NORMAL amounts. Double XP is applied exactly once
# inside award_xp() for every reward granted by this cog.
XP_REWARDS = {
    "daily": 250,
    "weekly": 800,
    "voice_interval": 25,       # every 5 qualifying minutes
    "reaction": 10,
    "invite": 200,               # helper for a verified invite integration
    "first_boost": 500,
}

VOICE_INTERVAL_SECONDS = 300
VOICE_DAILY_CAP = 240
REACTION_DAILY_CAP = 50


def utc_now():
    return datetime.now(timezone.utc)


def utc_day():
    return utc_now().date().isoformat()


def utc_week():
    now = utc_now()
    monday = (now - timedelta(days=now.weekday())).date()
    return monday.isoformat()


class XPRewards(commands.Cog):
    """Daily, weekly, voice, reaction, and reusable activity XP rewards."""

    def __init__(self, bot):
        self.bot = bot
        self._voice_sessions = {}
        self._voice_award_lock = asyncio.Lock()
        self._reaction_lock = asyncio.Lock()
        self.voice_reward_worker.start()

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
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    def cog_unload(self):
        self.voice_reward_worker.cancel()

    async def _levels_cog(self):
        levels = self.bot.get_cog("Levels")
        if levels is None:
            raise RuntimeError("The Levels cog must be loaded before XPRewards.")
        return levels

    async def award_xp(self, user_id: int, base_amount: int, source: str):
        """
        Central award entry point for activity XP.

        Reads the current persisted Double XP toggle, doubles the reward once,
        then calls Levels.add_xp. Never use this for owner/admin manual grants.
        """
        if base_amount <= 0:
            return 0, 0

        levels = await self._levels_cog()
        settings = await levels.get_leveling_settings()
        amount = int(base_amount)
        if settings.get("double_xp_enabled", False):
            amount *= 2

        _, new_row, gained_levels = await levels.add_xp(int(user_id), amount)
        return amount, gained_levels

    async def _claim_once(self, user_id: int, reward_key: str, period_key: str):
        row = await self.bot.db.fetchone(
            """
            INSERT INTO onyx_xp_reward_claims(user_id, reward_key, period_key)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, reward_key, period_key) DO NOTHING
            RETURNING user_id
            """,
            (int(user_id), reward_key, period_key),
        )
        return row is not None

    async def _limited_award(self, user_id, reward_key, base_amount, cap, period):
        """Atomic daily cap for repeatable rewards."""
        async with self._reaction_lock:
            row = await self.bot.db.fetchone(
                """
                INSERT INTO onyx_xp_reward_limits(user_id, reward_key, period_key, amount)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, reward_key, period_key)
                DO UPDATE SET amount =
                    onyx_xp_reward_limits.amount + excluded.amount
                WHERE onyx_xp_reward_limits.amount + excluded.amount <= ?
                RETURNING amount
                """,
                (int(user_id), reward_key, period, int(base_amount), int(cap)),
            )
            if row is None:
                return 0
            amount, _ = await self.award_xp(user_id, base_amount, reward_key)
            return amount

    @commands.command(name="daily")
    async def daily(self, ctx):
        """Claim your daily global XP reward."""
        if not await self._claim_once(ctx.author.id, "daily", utc_day()):
            return await ctx.send("⏳ You've already claimed your daily XP reward. Come back tomorrow!")

        amount, gained = await self.award_xp(
            ctx.author.id, XP_REWARDS["daily"], "daily"
        )
        await ctx.send(
            f"🎁 **Daily reward claimed!** You earned **{amount:,} XP**."
            + (f" You gained **{gained} level(s)**!" if gained else "")
        )

    @commands.command(name="weekly")
    async def weekly(self, ctx):
        """Claim your weekly global XP reward."""
        if not await self._claim_once(ctx.author.id, "weekly", utc_week()):
            return await ctx.send("⏳ You've already claimed your weekly XP reward. Come back next week!")

        amount, gained = await self.award_xp(
            ctx.author.id, XP_REWARDS["weekly"], "weekly"
        )
        await ctx.send(
            f"🏆 **Weekly reward claimed!** You earned **{amount:,} XP**."
            + (f" You gained **{gained} level(s)**!" if gained else "")
        )

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member.bot or member.guild is None:
            return
        was_active = before.channel is not None and not before.afk
        is_active = after.channel is not None and not after.afk
        key = (member.guild.id, member.id)

        if is_active and not was_active:
            self._voice_sessions[key] = utc_now()
        elif was_active and not is_active:
            self._voice_sessions.pop(key, None)

    @tasks.loop(seconds=VOICE_INTERVAL_SECONDS)
    async def voice_reward_worker(self):
        """Award active, non-AFK voice members with a daily XP cap."""
        for guild in list(self.bot.guilds):
            for channel in list(guild.voice_channels):
                for member in list(channel.members):
                    if member.bot or member.voice is None or member.voice.afk:
                        continue
                    try:
                        await self._limited_award(
                            member.id,
                            "voice",
                            XP_REWARDS["voice_interval"],
                            VOICE_DAILY_CAP,
                            utc_day(),
                        )
                    except Exception:
                        # One user's failed award must not stop the worker.
                        continue

    @voice_reward_worker.before_loop
    async def before_voice_reward_worker(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction, user):
        """Award small XP for reactions, with a strict daily cap."""
        if user.bot or reaction.message.author.bot:
            return
        try:
            await self._limited_award(
                user.id,
                "reaction",
                XP_REWARDS["reaction"],
                REACTION_DAILY_CAP,
                utc_day(),
            )
        except Exception:
            return

    async def award_activity(self, user_id: int, reward_key: str, base_amount=None,
                             event_key=None):
        """
        Public integration helper for other cogs.

        Example:
            rewards = bot.get_cog("XPRewards")
            await rewards.award_activity(
                user_id, "arcade_win", 30,
                event_key=f"blackjack:{game_id}:{user_id}"
            )

        event_key makes a reward idempotent, preventing duplicate payouts when
        a game callback or achievement event fires more than once.
        """
        if base_amount is None:
            base_amount = XP_REWARDS.get(reward_key)
        if base_amount is None or int(base_amount) <= 0:
            raise ValueError("A positive base_amount is required for this reward.")

        if event_key:
            inserted = await self.bot.db.fetchone(
                """
                INSERT INTO onyx_xp_reward_events(event_key, user_id, reward_key)
                VALUES (?, ?, ?)
                ON CONFLICT(event_key) DO NOTHING
                RETURNING event_key
                """,
                (str(event_key), int(user_id), reward_key),
            )
            if inserted is None:
                return 0, 0

        return await self.award_xp(int(user_id), int(base_amount), reward_key)


async def setup(bot):
    await bot.add_cog(XPRewards(bot))
