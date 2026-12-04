
"""ONYX arcade streak decision and game-selection views."""

import logging

import discord

from currency_system import MAX_CREDITS
from cogs.economy._common import make_embed, money
from cogs.economy.games._controls import get_arcade_config
from cogs.economy.games._streaks import cash_out_streak


log = logging.getLogger(__name__)


async def get_streak_xp_earned(bot, user_id, streak_id):
    """Return the actual XP awarded across every round in this streak."""

    try:
        row = await bot.db.fetchone(
            """
            SELECT COALESCE(SUM(awarded_amount), 0) AS total
            FROM onyx_xp_reward_events
            WHERE user_id=?
              AND reward_key='arcade'
              AND event_key LIKE ?
            """,
            (
                int(user_id),
                f"arcade:{str(streak_id)}:%",
            ),
        )

        return int(row["total"] or 0) if row else 0

    except Exception:
        log.exception(
            "Could not retrieve arcade XP total for user %s, streak %s",
            user_id,
            streak_id,
        )
        return 0


class StreakDecisionView(discord.ui.View):
    """Let a player cash out or continue an arcade streak."""

    GAMES = (
        "blackjack", "slots", "dice", "betflip",
        "mines", "roulette", "baccarat",
    )

    def __init__(self, bot, user_id, streak, launch_game, timeout=180):
        super().__init__(timeout=timeout)
        self.bot = bot
        self.user_id = int(user_id)
        self.streak = dict(streak)
        self.launch_game = launch_game
        self.finished = False
        self.processing = False

    async def interaction_check(self, interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "This streak belongs to another player.",
                ephemeral=True,
            )
            return False

        if self.finished or self.processing:
            await interaction.response.send_message(
                "This streak decision has already been handled.",
                ephemeral=True,
            )
            return False

        return True

    async def refresh_controls(self):
        config = await get_arcade_config(self.bot)

        pot = int(self.streak["pot"])
        multiplier = int(self.streak["next_multiplier"])
        wins = int(self.streak["streak_wins"])

        maximum_wins = int(config["maximum_streak_wins"])
        maximum_payout = int(config["maximum_payout"])

        can_continue = (
            bool(config["enabled"])
            and bool(config["streaks_enabled"])
            and wins < maximum_wins
            and pot * multiplier <= maximum_payout
            and pot * multiplier <= MAX_CREDITS
            and any(
                config["games"].get(game, False)
                and config["streak_games"].get(game, False)
                for game in self.GAMES
            )
        )

        self.continue_streak.disabled = not can_continue

        return {
            "can_continue": can_continue,
            "maximum_wins": maximum_wins,
            "maximum_payout": maximum_payout,
        }

    async def decision_embed(self):
        pot = int(self.streak["pot"])
        wins = int(self.streak["streak_wins"])
        multiplier = int(self.streak["next_multiplier"])

        limits = await self.refresh_controls()

        description = (
            f"**Current Streak:** {wins} win(s)\n"
            f"**Streak Pot:** {money(pot)}\n"
            f"**Next Win Multiplier:** {multiplier}x\n\n"
            "Your winnings are waiting.\n"
            "Cash out to keep them, or risk the entire pot on another game."
        )

        if not limits["can_continue"]:
            if wins >= limits["maximum_wins"]:
                reason = (
                    f"You reached the maximum of "
                    f"{limits['maximum_wins']} streak wins."
                )
            else:
                reason = (
                    "Streak continuation is disabled, no eligible games "
                    "are available, or the next payout exceeds the "
                    "current limit."
                )

            description += f"\n\n⚠️ **Cashout required.** {reason}"

        return make_embed("🔥 ONYX STREAK", description)

    @discord.ui.button(
        label="Cash Out",
        emoji="💰",
        style=discord.ButtonStyle.success,
    )
    async def cash_out(self, interaction, button):
        if self.processing or self.finished:
            return

        self.processing = True

        try:
            display_name = (
                getattr(interaction.user, "global_name", None)
                or interaction.user.name
            )

            result = await cash_out_streak(
                self.bot,
                self.user_id,
                display_name=display_name,
                username=interaction.user.name,
            )

            if not result.get("ok"):
                self.processing = False
                return await interaction.response.send_message(
                    result.get(
                        "error",
                        "Unable to cash out this streak.",
                    ),
                    ephemeral=True,
                )

            # Read the actual XP event records for every round in this streak.
            xp_earned = await get_streak_xp_earned(
                self.bot,
                self.user_id,
                self.streak["streak_id"],
            )

            self.finished = True

            for child in self.children:
                child.disabled = True

            description = (
                f"🎉 You secured **{money(result['amount'])} Credits!**\n\n"
                f"**Streak Wins:** {result['streak_wins']}\n"
                f"**New Balance:** {money(result['credits'])}\n\n"
                f"✨ **GLOBAL XP EARNED:** +{xp_earned:,} XP\n\n"
                "Your ONYX streak is complete."
            )

            await interaction.response.edit_message(
                embed=make_embed(
                    "💰 STREAK CASHED OUT",
                    description,
                ),
                view=self,
            )

        except Exception:
            self.processing = False
            log.exception(
                "Could not complete streak cashout display for user %s.",
                self.user_id,
            )
            raise

    @discord.ui.button(
        label="Continue Streak",
        emoji="🔥",
        style=discord.ButtonStyle.primary,
    )
    async def continue_streak(self, interaction, button):
        if self.processing or self.finished:
            return

        limits = await self.refresh_controls()

        if not limits["can_continue"]:
            button.disabled = True
            return await interaction.response.edit_message(
                embed=await self.decision_embed(),
                view=self,
            )

        self.processing = True

        view = StreakGameSelectView(
            bot=self.bot,
            user_id=self.user_id,
            streak=self.streak,
            launch_game=self.launch_game,
        )

        await interaction.response.edit_message(
            embed=make_embed(
                "🔥 CONTINUE YOUR STREAK",
                (
                    f"**Pot at Risk:** {money(self.streak['pot'])}\n"
                    f"**Next Win:** "
                    f"{self.streak['next_multiplier']}x the pot\n\n"
                    "Choose which game you want to play."
                ),
            ),
            view=view,
        )

        self.finished = True


class StreakGameSelectView(discord.ui.View):
    """Choose an eligible arcade game for the next streak round."""

    GAMES = (
        "blackjack", "slots", "dice", "betflip",
        "mines", "roulette", "baccarat",
    )

    def __init__(self, bot, user_id, streak, launch_game, timeout=120):
        super().__init__(timeout=timeout)
        self.bot = bot
        self.user_id = int(user_id)
        self.streak = dict(streak)
        self.launch_game = launch_game
        self.finished = False
        self.processing = False

    async def interaction_check(self, interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "This streak belongs to another player.",
                ephemeral=True,
            )
            return False

        if self.finished or self.processing:
            await interaction.response.send_message(
                "This game selection has already been handled.",
                ephemeral=True,
            )
            return False

        return True

    async def refresh_game_buttons(self):
        config = await get_arcade_config(self.bot)

        for game in self.GAMES:
            button = getattr(self, game)

            button.disabled = (
                not config["enabled"]
                or not config["streaks_enabled"]
                or not config["games"].get(game, False)
                or not config["streak_games"].get(game, False)
                or game == "crash"
            )

    async def choose(self, interaction, game):
        if self.finished or self.processing:
            return

        await self.refresh_game_buttons()

        button = getattr(self, game)

        if button.disabled:
            return await interaction.response.send_message(
                f"ONYX {game.title()} is currently unavailable for streaks.",
                ephemeral=True,
            )

        self.processing = True

        try:
            await self.launch_game(interaction, game)
            self.finished = True

        except Exception:
            self.processing = False

            if not interaction.response.is_done():
                await interaction.response.send_message(
                    "I couldn't start that game. "
                    "Your streak should remain available.",
                    ephemeral=True,
                )

            raise

    @discord.ui.button(
        label="Blackjack",
        emoji="🃏",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def blackjack(self, interaction, button):
        await self.choose(interaction, "blackjack")

    @discord.ui.button(
        label="Slots",
        emoji="🎰",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def slots(self, interaction, button):
        await self.choose(interaction, "slots")

    @discord.ui.button(
        label="Dice",
        emoji="🎲",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def dice(self, interaction, button):
        await self.choose(interaction, "dice")

    @discord.ui.button(
        label="Betflip",
        emoji="🪙",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def betflip(self, interaction, button):
        await self.choose(interaction, "betflip")

    @discord.ui.button(
        label="Mines",
        emoji="💣",
        style=discord.ButtonStyle.primary,
        row=1,
    )
    async def mines(self, interaction, button):
        await self.choose(interaction, "mines")

    @discord.ui.button(
        label="Roulette",
        emoji="🎡",
        style=discord.ButtonStyle.primary,
        row=1,
    )
    async def roulette(self, interaction, button):
        await self.choose(interaction, "roulette")

    @discord.ui.button(
        label="Baccarat",
        emoji="🃏",
        style=discord.ButtonStyle.primary,
        row=1,
    )
    async def baccarat(self, interaction, button):
        await self.choose(interaction, "baccarat")
