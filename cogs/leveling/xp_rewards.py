
"""ONYX XP Rewards

Daily and weekly XP claims, voice XP, reaction XP, and shared reward tracking.

Activity event receipts, daily limits, and XP awards are committed together
using the database transaction API.
"""

import logging
from datetime import datetime, timezone

from discord.ext import commands, tasks


log = logging.getLogger(__name__)


class DailyCapReached(Exception):
    """Raised when an activity reward would exceed its daily XP cap."""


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

        # Safely migrate older XP reward event tables.
        await self.bot.db.execute("""
            ALTER TABLE onyx_xp_reward_events
            ADD COLUMN IF NOT EXISTS base_amount INTEGER NOT NULL DEFAULT 0
        """)

        await self.bot.db.execute("""
            ALTER TABLE onyx_xp_reward_events
            ADD COLUMN IF NOT EXISTS awarded_amount INTEGER NOT NULL DEFAULT 0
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

    async def get_settings(self):
        levels = await self.get_levels()
        return await levels.get_leveling_settings()

    async def apply_double_xp(self, amount, settings=None):
        if settings is None:
            settings = await self.get_settings()

        return (
            int(amount) * 2
            if settings.get("double_xp_enabled", False)
            else int(amount)
        )

    async def record_daily_challenge_xp(self, user_id, amount):
        """Record successfully committed XP toward Daily Challenges."""

        amount = int(amount)

        if amount <= 0:
            return

        try:
            from daily_challenge_tracking import (
                record_daily_xp_earned,
            )

            await record_daily_xp_earned(
                self.bot,
                int(user_id),
                amount,
            )

        except Exception:
            log.exception(
                "Could not record Daily Challenge XP progress "
                "for user %s.",
                user_id,
            )

    @staticmethod
    def build_award_result(
        levels,
        old_row,
        new_row,
        amount,
        gained_levels,
    ):
        """Build display-ready details from the committed progression."""

        from cogs.leveling.levels import (
            MAX_LEVEL,
            MAX_MASTER_LEVEL,
            xp_needed,
        )

        master_mode = bool(new_row["master_mode"])
        level = int(new_row["level"])
        master_level = int(new_row["master_level"])
        prestige = int(new_row["prestige"])
        current_xp = int(new_row["xp"])

        if master_mode:
            progress_level = master_level
            at_cap = master_level >= MAX_MASTER_LEVEL
        else:
            progress_level = level
            at_cap = level >= MAX_LEVEL

        required_xp = (
            0 if at_cap else int(xp_needed(progress_level))
        )

        if master_mode:
            rank_text = f"Prestige Master • Level {master_level:,}"
        elif prestige:
            rank_text = f"Prestige {prestige} • Level {level}"
        else:
            rank_text = f"Level {level}"

        return {
            "awarded": True,
            "amount": int(amount),
            "level": level,
            "master_level": master_level,
            "prestige": prestige,
            "master_mode": master_mode,
            "current_xp": current_xp,
            "required_xp": required_xp,
            "lifetime_xp": int(new_row["lifetime_xp"]),
            "gained_levels": int(gained_levels),
            "rank_text": rank_text,
            "at_cap": at_cap,
            "old_level": int(old_row["level"]),
            "old_master_level": int(old_row["master_level"]),
        }

    async def award_activity(
        self,
        user_id,
        reward_key,
        base_amount,
        event_key=None,
        daily_cap=None,
    ):
        """Atomically award activity XP and return committed award details.

        Returns False when disabled, capped, or already awarded.
        Successful arcade awards return a dictionary containing the actual
        amount and the player's updated global progression.
        """

        user_id = int(user_id)
        levels = await self.get_levels()

        if not await levels.feature_enabled("leveling"):
            return False

        settings = await levels.get_leveling_settings()

        activity_settings = {
            "voice": (
                "voice_enabled",
                "voice_xp",
                "voice_daily_cap",
            ),
            "reaction": (
                "reaction_enabled",
                "reaction_xp",
                "reaction_daily_cap",
            ),
        }

        if reward_key in activity_settings:
            enabled_key, amount_key, cap_key = activity_settings[reward_key]

            if not settings.get(enabled_key, True):
                return False

            base_amount = settings.get(amount_key, base_amount)
            daily_cap = settings.get(cap_key, daily_cap)

        elif reward_key == "arcade":
            if not settings.get("arcade_enabled", True):
                return False

        base_amount = int(base_amount)

        if base_amount <= 0:
            return False

        if event_key is None:
            event_key = (
                f"{reward_key}:{user_id}:"
                f"{datetime.now(timezone.utc).timestamp()}"
            )

        event_key = str(event_key).strip()

        if not event_key:
            raise ValueError("Activity event_key cannot be blank.")

        amount = await self.apply_double_xp(base_amount, settings)

        period_key = utc_day() if daily_cap is not None else None
        cap = max(0, int(daily_cap)) if daily_cap is not None else None

        if cap is not None:
            amount = min(amount, cap)

            if amount <= 0:
                return False

        old_row = None
        new_row = None
        gained_levels = 0

        # Shared XP lock first, then database transaction.
        async with levels._xp_lock:
            try:
                async with self.bot.db.transaction() as tx:

                    inserted = await tx.fetchone(
                        """
                        INSERT INTO onyx_xp_reward_events
                            (event_key, user_id, reward_key,
                             base_amount, awarded_amount)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(event_key) DO NOTHING
                        RETURNING event_key
                        """,
                        (
                            event_key,
                            user_id,
                            reward_key,
                            base_amount,
                            amount,
                        ),
                    )

                    if not inserted:
                        return False

                    # Reserve the daily allowance atomically.
                    if cap is not None:
                        reserved = await tx.fetchone(
                            """
                            INSERT INTO onyx_xp_reward_limits
                                (user_id, reward_key, period_key, amount)
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT(user_id, reward_key, period_key)
                            DO UPDATE SET amount =
                                onyx_xp_reward_limits.amount + excluded.amount
                            WHERE
                                onyx_xp_reward_limits.amount + excluded.amount
                                <= ?
                            RETURNING amount
                            """,
                            (
                                user_id,
                                reward_key,
                                period_key,
                                amount,
                                cap,
                            ),
                        )

                        if not reserved:
                            raise DailyCapReached()

                    old_row, new_row, gained_levels = (
                        await levels.add_xp_in_transaction(
                            tx,
                            user_id,
                            amount,
                            event_key=f"activity:{event_key}",
                        )
                    )

            except DailyCapReached:
                return False

        # Transaction committed and XP lock released.
        actual_awarded = (
            int(new_row["lifetime_xp"])
            - int(old_row["lifetime_xp"])
        )

        if actual_awarded > 0:
            await self.record_daily_challenge_xp(
                user_id,
                actual_awarded,
            )

        if gained_levels:
            await levels.sync_achievement_progress(user_id)

        if reward_key == "arcade":
            return self.build_award_result(
                levels,
                old_row,
                new_row,
                amount,
                gained_levels,
            )

        return True

    async def claim_period_reward(
        self,
        ctx,
        reward_key,
        period_key,
        amount,
        label,
    ):
        """Claim a daily or weekly reward atomically and only once."""

        user_id = int(ctx.author.id)
        levels = await self.get_levels()

        if not await levels.feature_enabled("leveling"):
            return await ctx.send(
                "Global leveling is currently disabled."
            )

        settings = await levels.get_leveling_settings()

        reward_settings = {
            "daily": ("daily_enabled", "daily_xp"),
            "weekly": ("weekly_enabled", "weekly_xp"),
        }

        if reward_key not in reward_settings:
            return await ctx.send(
                "This XP reward is not configured."
            )

        enabled_key, amount_key = reward_settings[reward_key]

        if not settings.get(enabled_key, True):
            return await ctx.send(
                f"The **{label} XP reward** is currently disabled."
            )

        amount = int(settings.get(amount_key, amount))

        if amount <= 0:
            return await ctx.send(
                f"The **{label} XP reward** is currently set to 0."
            )

        awarded = await self.apply_double_xp(amount, settings)

        event_key = (
            f"period-reward:{user_id}:{reward_key}:{period_key}"
        )

        gained_levels = 0
        already_claimed = False
        old_row = None
        new_row = None

        # Claim receipt and XP award commit or roll back together.
        async with levels._xp_lock:
            async with self.bot.db.transaction() as tx:
                inserted = await tx.fetchone(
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
                    already_claimed = True
                else:
                    old_row, new_row, gained_levels = (
                        await levels.add_xp_in_transaction(
                            tx,
                            user_id,
                            awarded,
                            event_key=event_key,
                        )
                    )

        # The transaction has committed and the shared lock is released.
        if already_claimed:
            return await ctx.send(
                f"You have already claimed your **{label} XP** "
                "reward for this period."
            )

        actual_awarded = 0

        if old_row is not None and new_row is not None:
            actual_awarded = (
                int(new_row["lifetime_xp"])
                - int(old_row["lifetime_xp"])
            )

        if actual_awarded > 0:
            await self.record_daily_challenge_xp(
                user_id,
                actual_awarded,
            )

        if gained_levels:
            await levels.sync_achievement_progress(user_id)

        await ctx.send(
            f"🎉 {ctx.author.mention}, you claimed your **{label} reward!**\n"
            f"✨ You earned **{awarded:,} XP**."
        )

    @commands.command(name="xpdaily")
    async def xpdaily(self, ctx):
        """Claim your daily XP reward."""

        try:
            await self.claim_period_reward(
                ctx,
                "daily",
                utc_day(),
                250,
                "Daily",
            )
        except Exception:
            log.exception(
                "Daily XP claim failed | user=%s",
                ctx.author.id,
            )
            raise

    @commands.command(name="xpweekly")
    async def xpweekly(self, ctx):
        """Claim your weekly XP reward."""

        try:
            await self.claim_period_reward(
                ctx,
                "weekly",
                utc_week(),
                800,
                "Weekly",
            )
        except Exception:
            log.exception(
                "Weekly XP claim failed | user=%s",
                ctx.author.id,
            )
            raise

    @tasks.loop(seconds=30)
    async def voice_rewards(self):
        """Award XP to eligible members connected to voice."""

        try:
            levels = await self.get_levels()

            if not await levels.feature_enabled("leveling"):
                return

            settings = await levels.get_leveling_settings()

            if not settings.get("voice_enabled", True):
                return

            interval_minutes = max(
                1,
                int(settings.get("voice_interval_minutes", 5)),
            )

            interval_seconds = interval_minutes * 60

            interval_bucket = (
                int(datetime.now(timezone.utc).timestamp())
                // interval_seconds
            )

            for guild in self.bot.guilds:
                for channel in guild.voice_channels:
                    for member in channel.members:
                        if member.bot:
                            continue

                        voice = member.voice

                        if voice is None:
                            continue

                        if voice.self_deaf or voice.deaf:
                            continue

                        if (
                            guild.afk_channel
                            and channel.id == guild.afk_channel.id
                        ):
                            continue

                        try:
                            await self.award_activity(
                                member.id,
                                "voice",
                                settings.get("voice_xp", 25),
                                event_key=(
                                    f"voice:{member.id}:{interval_bucket}"
                                ),
                                daily_cap=settings.get(
                                    "voice_daily_cap",
                                    240,
                                ),
                            )

                        except Exception:
                            log.exception(
                                "Could not award voice XP to user %s",
                                member.id,
                            )

        except Exception:
            log.exception(
                "The ONYX voice XP reward loop encountered an error."
            )

    @voice_rewards.before_loop
    async def before_voice_rewards(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction, user):
        """Award XP for adding a reaction."""

        if user.bot:
            return

        if not reaction.message.guild:
            return

        try:
            await self.award_activity(
                user.id,
                "reaction",
                10,
                event_key=(
                    f"reaction:{reaction.message.id}:"
                    f"{user.id}:{reaction.emoji}"
                ),
                daily_cap=50,
            )

        except Exception:
            log.exception(
                "Could not award reaction XP to user %s",
                user.id,
            )


async def setup(bot):
    await bot.add_cog(XPRewards(bot))
