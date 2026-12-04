
"""ONYX Higher or Lower card game.

A standalone progressive arcade game. It deliberately does not use
streak mechanics, streak multipliers, or streak pots.
"""

import random

import discord

from cogs.economy._common import (
    PlayerView,
    make_embed,
    money,
)


SUITS = ("♠", "♥", "♦", "♣")
RANKS = (
    ("2", 2),
    ("3", 3),
    ("4", 4),
    ("5", 5),
    ("6", 6),
    ("7", 7),
    ("8", 8),
    ("9", 9),
    ("10", 10),
    ("J", 11),
    ("Q", 12),
    ("K", 13),
    ("A", 14),
)


class HigherLowerView(PlayerView):
    """Progressive Higher or Lower game with manual cash-out."""

    GAME_NAME = "higher_lower"
    STARTING_MULTIPLIER = 1.00
    MULTIPLIER_STEP = 0.50

    def __init__(
        self,
        bot,
        user_id,
        bet,
        reference,
        result_handler=None,
    ):
        super().__init__(
            bot,
            user_id,
            bet,
            self.GAME_NAME,
            reference,
            timeout=90,
            streak_id=None,
        )

        self.result_handler = result_handler

        self.deck = [
            {
                "rank": rank,
                "value": value,
                "suit": suit,
            }
            for suit in SUITS
            for rank, value in RANKS
        ]

        random.shuffle(self.deck)

        self.current_card = self.deck.pop()
        self.multiplier = self.STARTING_MULTIPLIER
        self.correct_guesses = 0
        self.last_result = "Make your first prediction!"
        self.last_guess = None

        self.update_buttons()

    @staticmethod
    def card_text(card):
        """Format a card for the game display."""

        return f"**{card['rank']}{card['suit']}**"

    @staticmethod
    def card_color(card):
        """Return a readable color name for the card."""

        return (
            "Red"
            if card["suit"] in {"♥", "♦"}
            else "Black"
        )

    def current_potential_return(self):
        """Calculate the current gross return, including the wager."""

        return int(round(self.bet * self.multiplier))

    def current_profit(self):
        """Calculate the current profit above the original wager."""

        return max(
            0,
            self.current_potential_return() - self.bet,
        )

    def get_odds(self):
        """Calculate exact next-card odds from the remaining deck."""

        total = len(self.deck)

        if total <= 0:
            return {
                "higher": 0,
                "lower": 0,
                "equal": 0,
                "total": 0,
            }

        current_value = self.current_card["value"]

        higher = sum(
            1 for card in self.deck
            if card["value"] > current_value
        )

        lower = sum(
            1 for card in self.deck
            if card["value"] < current_value
        )

        equal = sum(
            1 for card in self.deck
            if card["value"] == current_value
        )

        return {
            "higher": higher,
            "lower": lower,
            "equal": equal,
            "total": total,
        }

    def format_odds(self):
        """Format exact odds as percentages."""

        odds = self.get_odds()
        total = odds["total"]

        if total <= 0:
            return "No cards remain."

        higher_pct = odds["higher"] / total * 100
        lower_pct = odds["lower"] / total * 100
        equal_pct = odds["equal"] / total * 100

        return (
            f"⬆️ Higher: **{higher_pct:.1f}%** "
            f"({odds['higher']} cards)\n"
            f"⬇️ Lower: **{lower_pct:.1f}%** "
            f"({odds['lower']} cards)\n"
            f"➖ Tie: **{equal_pct:.1f}%** "
            f"({odds['equal']} cards)"
        )

    def update_buttons(self):
        """Enable or disable controls based on game state."""

        for child in self.children:
            if child.custom_id == "onyx_higher_lower_cashout":
                child.disabled = self.correct_guesses <= 0

            elif child.custom_id in {
                "onyx_higher_lower_higher",
                "onyx_higher_lower_lower",
            }:
                child.disabled = self.finished or not self.deck

    def current_embed(self):
        """Build the live game display."""

        potential = self.current_potential_return()
        profit = self.current_profit()

        description = (
            f"**Your wager:** {money(self.bet)}\n"
            f"**Current card:** {self.card_text(self.current_card)}\n"
            f"**Card color:** {self.card_color(self.current_card)}\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "**LIVE ODDS**\n"
            f"{self.format_odds()}\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"**Correct guesses:** {self.correct_guesses}\n"
            f"**Current multiplier:** {self.multiplier:.2f}x\n"
            f"**Potential return:** {money(potential)}\n"
            f"**Potential profit:** {money(profit)}\n\n"
            f"{self.last_result}\n\n"
            "**Choose whether the next card will be higher or lower.**"
        )

        return make_embed(
            "🃏 ONYX HIGHER OR LOWER",
            description,
        )

    async def settle_result(
        self,
        interaction,
        outcome,
        payout,
        result_text,
    ):
        """Finish the game through the normal arcade result manager."""

        if self.finished or self.settling:
            return await interaction.response.send_message(
                "This game has already ended.",
                ephemeral=True,
            )

        self.settling = True
        self.finished = True
        self.disable_controls()

        try:
            if self.result_handler:
                return await self.result_handler(
                    interaction,
                    self,
                    outcome,
                    int(payout),
                    result_text,
                )

            # This fallback is for standalone use only.
            from cogs.economy._common import pay_out

            if int(payout) > 0:
                paid = await pay_out(
                    self.bot,
                    self.user_id,
                    int(payout),
                    f"{self.GAME_NAME}_{outcome}",
                    self.reference,
                )

                if not paid or not paid.get("ok"):
                    result_text += (
                        "\n\n⚠️ Your payout needs administrator review."
                    )

            return await interaction.response.edit_message(
                embed=make_embed(
                    "🃏 ONYX HIGHER OR LOWER",
                    result_text,
                ),
                view=None,
            )

        finally:
            self.settling = False

    async def guess(self, interaction, direction):
        """Draw the next card and resolve the player's prediction."""

        if self.finished or self.settling:
            return await interaction.response.send_message(
                "This game has already ended.",
                ephemeral=True,
            )

        if not self.deck:
            return await self.settle_result(
                interaction,
                "win",
                self.current_potential_return(),
                (
                    "🏆 **You completed the deck!**\n"
                    f"Correct guesses: **{self.correct_guesses}**\n"
                    f"Final return: **{money(self.current_potential_return())}**"
                ),
            )

        self.settling = True

        try:
            previous_card = self.current_card
            next_card = self.deck.pop()

            self.current_card = next_card

            if next_card["value"] == previous_card["value"]:
                self.last_result = (
                    f"➖ **Tie!** Both cards were "
                    f"{previous_card['rank']}.\n"
                    "Your original wager is being returned."
                )

                self.settling = False

                return await self.settle_result(
                    interaction,
                    "push",
                    self.bet,
                    self.last_result,
                )

            won = (
                next_card["value"] > previous_card["value"]
                if direction == "higher"
                else next_card["value"] < previous_card["value"]
            )

            if not won:
                self.last_result = (
                    f"❌ **Wrong guess!**\n"
                    f"Previous card: {self.card_text(previous_card)}\n"
                    f"Next card: {self.card_text(next_card)}\n"
                    f"You lost your wager of {money(self.bet)}."
                )

                self.settling = False

                return await self.settle_result(
                    interaction,
                    "loss",
                    0,
                    self.last_result,
                )

            self.correct_guesses += 1
            self.multiplier += self.MULTIPLIER_STEP

            self.last_guess = direction

            self.last_result = (
                f"🎉 **Correct!** The next card was "
                f"{self.card_text(next_card)}.\n"
                f"Your multiplier increased to **{self.multiplier:.2f}x**."
            )

            self.update_buttons()

            # If all cards have been drawn, automatically settle.
            if not self.deck:
                self.settling = False

                return await self.settle_result(
                    interaction,
                    "win",
                    self.current_potential_return(),
                    (
                        f"🏆 **You completed the entire deck!**\n"
                        f"Correct guesses: **{self.correct_guesses}**\n"
                        f"Final multiplier: **{self.multiplier:.2f}x**\n"
                        f"Final return: **{money(self.current_potential_return())}**"
                    ),
                )

            self.settling = False

            return await interaction.response.edit_message(
                embed=self.current_embed(),
                view=self,
            )

        finally:
            self.settling = False

    async def cash_out(self, interaction):
        """Collect the accumulated return after at least one correct guess."""

        if self.finished or self.settling:
            return await interaction.response.send_message(
                "This game has already ended.",
                ephemeral=True,
            )

        if self.correct_guesses <= 0:
            return await interaction.response.send_message(
                "Get at least one correct guess before cashing out.",
                ephemeral=True,
            )

        payout = self.current_potential_return()

        result_text = (
            "💰 **You cashed out!**\n"
            f"Correct guesses: **{self.correct_guesses}**\n"
            f"Final multiplier: **{self.multiplier:.2f}x**\n"
            f"Original wager: **{money(self.bet)}**\n"
            f"Total return: **{money(payout)}**\n"
            f"Profit: **{money(max(0, payout - self.bet))}**"
        )

        return await self.settle_result(
            interaction,
            "win",
            payout,
            result_text,
        )

    @discord.ui.button(
        label="⬆️ Higher",
        custom_id="onyx_higher_lower_higher",
        style=discord.ButtonStyle.success,
        row=0,
    )
    async def higher(self, interaction, button):
        await self.guess(interaction, "higher")

    @discord.ui.button(
        label="⬇️ Lower",
        custom_id="onyx_higher_lower_lower",
        style=discord.ButtonStyle.danger,
        row=0,
    )
    async def lower(self, interaction, button):
        await self.guess(interaction, "lower")

    @discord.ui.button(
        label="💰 Cash Out",
        custom_id="onyx_higher_lower_cashout",
        style=discord.ButtonStyle.primary,
        row=1,
    )
    async def cashout(self, interaction, button):
        await self.cash_out(interaction)
