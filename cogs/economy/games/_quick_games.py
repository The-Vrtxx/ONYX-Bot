
"""ONYX Dice and Betflip with owner-configurable odds and payouts."""

import random

import discord

from cogs.economy._common import (
    PlayerView,
    make_embed,
    money,
    pay_out,
)
from cogs.economy.games._controls import get_arcade_config


class QuickGameView(PlayerView):
    """Shared button-based view for Dice and Betflip."""

    DEFAULT_WIN_CHANCE = 49
    DEFAULT_TOTAL_RETURN = 2.0

    def __init__(
        self,
        bot,
        user_id,
        bet,
        game,
        reference,
        result_handler=None,
        streak_id=None,
    ):
        game = str(game).casefold()

        if game not in {"dice", "betflip"}:
            raise ValueError(
                "QuickGameView only supports Dice and Betflip."
            )

        super().__init__(
            bot,
            user_id,
            bet,
            game,
            reference,
            timeout=90,
            streak_id=streak_id,
        )

        self.result_handler = result_handler
        self.win_chance = self.DEFAULT_WIN_CHANCE
        self.total_return = self.DEFAULT_TOTAL_RETURN

        for child in self.children:
            if child.custom_id in {
                "onyx_quick_heads",
                "onyx_quick_tails",
            }:
                child.disabled = game != "betflip"

            elif child.custom_id in {
                "onyx_quick_high",
                "onyx_quick_low",
            }:
                child.disabled = game != "dice"

    async def load_game_settings(self):
        """Load the saved owner settings for this game."""

        config = await get_arcade_config(self.bot)

        settings = (
            config.get("game_settings", {}).get(self.game, {})
        )

        odds = settings.get("odds", {})
        rules = settings.get("rules", {})

        raw_chance = odds.get(
            "win_chance",
            self.DEFAULT_WIN_CHANCE,
        )

        raw_return = rules.get(
            "total_return",
            odds.get(
                "total_return",
                self.DEFAULT_TOTAL_RETURN,
            ),
        )

        try:
            chance = int(raw_chance)
        except (TypeError, ValueError):
            chance = self.DEFAULT_WIN_CHANCE

        try:
            total_return = float(raw_return)
        except (TypeError, ValueError):
            total_return = self.DEFAULT_TOTAL_RETURN

        # A maximum of 50% prevents overlapping Dice outcomes
        # and prevents Betflip from having negative edge outcomes.
        self.win_chance = max(1, min(chance, 50))

        # Keep multipliers within a reasonable configuration range.
        self.total_return = max(
            0.0,
            min(total_return, 100.0),
        )

    def format_multiplier(self):
        return f"{self.total_return:.2f}x"

    def get_payout(self):
        return int(round(self.bet * self.total_return))

    async def settle(self, interaction, choice):
        """Resolve the game using its saved win chance and payout."""

        if self.finished or self.settling:
            return await interaction.response.send_message(
                "This game has already ended.",
                ephemeral=True,
            )

        self.settling = True

        try:
            await self.load_game_settings()

            chance = self.win_chance
            roll = random.randint(1, 100)

            if self.game == "betflip":
                if roll <= chance:
                    result = "heads"
                elif roll <= chance * 2:
                    result = "tails"
                else:
                    result = "house edge"

                won = choice == result

                result_text = (
                    result.title()
                    if result != "house edge"
                    else f"House edge ({chance * 2 + 1}–100)"
                )

                title = "🪙 ONYX BETFLIP"

                odds_text = (
                    f"Win chance: **{chance}%** · "
                    f"Total return: **{self.format_multiplier()}**"
                )

            else:
                low_wins = roll <= chance
                high_wins = roll >= (101 - chance)

                won = (
                    low_wins
                    if choice == "low"
                    else high_wins
                )

                result_text = str(roll)
                title = "🎲 ONYX DICE"

                odds_text = (
                    f"Low wins on **1–{chance}**; "
                    f"High wins on **{101 - chance}–100**. "
                    f"Win chance: **{chance}%** · "
                    f"Total return: **{self.format_multiplier()}**"
                )

            self.finished = True
            self.disable_controls()

            if won:
                payout = self.get_payout()

                message = (
                    f"🎉 **You won {money(payout)}!**\n"
                    f"Result: **{result_text}**\n"
                    f"{odds_text}"
                )

                if self.result_handler:
                    await self.result_handler(
                        interaction,
                        self,
                        "win",
                        payout,
                        message,
                    )
                    return

                paid = await pay_out(
                    self.bot,
                    self.user_id,
                    payout,
                    f"{self.game}_payout",
                    self.reference,
                )

                if not paid or not paid.get("ok"):
                    message += (
                        "\n\n⚠️ Your payout needs administrator review."
                    )

            else:
                message = (
                    f"❌ **You lost {money(self.bet)}.**\n"
                    f"Result: **{result_text}**\n"
                    f"{odds_text}"
                )

                if self.result_handler:
                    await self.result_handler(
                        interaction,
                        self,
                        "loss",
                        0,
                        message,
                    )
                    return

            await interaction.response.edit_message(
                embed=make_embed(title, message),
                view=self,
            )

        finally:
            self.settling = False

    @discord.ui.button(
        label="Heads",
        custom_id="onyx_quick_heads",
        style=discord.ButtonStyle.primary,
    )
    async def heads(self, interaction, button):
        if self.game != "betflip":
            return await interaction.response.send_message(
                "That choice isn't available in this game.",
                ephemeral=True,
            )

        await self.settle(interaction, "heads")

    @discord.ui.button(
        label="Tails",
        custom_id="onyx_quick_tails",
        style=discord.ButtonStyle.primary,
    )
    async def tails(self, interaction, button):
        if self.game != "betflip":
            return await interaction.response.send_message(
                "That choice isn't available in this game.",
                ephemeral=True,
            )

        await self.settle(interaction, "tails")

    @discord.ui.button(
        label="Low (1–49)",
        custom_id="onyx_quick_low",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def low(self, interaction, button):
        if self.game != "dice":
            return await interaction.response.send_message(
                "That choice isn't available in this game.",
                ephemeral=True,
            )

        await self.settle(interaction, "low")

    @discord.ui.button(
        label="High (52–100)",
        custom_id="onyx_quick_high",
        style=discord.ButtonStyle.success,
        row=1,
    )
    async def high(self, interaction, button):
        if self.game != "dice":
            return await interaction.response.send_message(
                "That choice isn't available in this game.",
                ephemeral=True,
            )

        await self.settle(interaction, "high")
