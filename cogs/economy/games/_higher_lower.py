
"""ONYX Higher or Lower card game.

Uses the ONYX Casino table renderer and deliberately has no ONYX streak
mechanics. Ace is the lowest card.
"""

import random

import discord

from cogs.economy._common import (
    PlayerView,
    money,
)

from cogs.economy.games._higher_lower_art import (
    render_higher_lower_table,
)


SUITS = ("♠", "♥", "♦", "♣")
RANKS = (
    ("A", 1),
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
)

MILESTONES = {
    3: "🔥 3 CORRECT!",
    5: "⭐ 5 CORRECT!",
    7: "💎 7 CORRECT!",
    10: "👑 10 CORRECT!",
}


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
        self.previous_card = None
        self.revealed_card = None

        self.multiplier = self.STARTING_MULTIPLIER
        self.correct_guesses = 0
        self.last_result = "Make your first prediction!"
        self.last_guess = None

        # Visual-only progression history. This is not an ONYX streak.
        self.card_history = [
            self.card_history_text(self.current_card)
        ]

        self.milestone_message = None

        self.update_buttons()

    @staticmethod
    def card_text(card):
        return f"**{card['rank']}{card['suit']}**"

    @staticmethod
    def card_history_text(card):
        return f"{card['rank']}{card['suit']}"

    @staticmethod
    def card_color(card):
        return (
            "Red"
            if card["suit"] in {"♥", "♦"}
            else "Black"
        )

    @staticmethod
    def card_art_tuple(card):
        """Convert a game card into the artwork renderer format."""
        return (
            card["rank"],
            card["value"],
            card["suit"],
        )

    def current_potential_return(self):
        return int(round(self.bet * self.multiplier))

    def current_profit(self):
        return max(
            0,
            self.current_potential_return() - self.bet,
        )

    def next_multiplier_value(self):
        return self.multiplier + self.MULTIPLIER_STEP

    def next_potential_return(self):
        return int(
            round(self.bet * self.next_multiplier_value())
        )

    def get_odds(self):
        """Calculate exact odds using the cards still in the deck."""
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
            1
            for card in self.deck
            if card["value"] > current_value
        )

        lower = sum(
            1
            for card in self.deck
            if card["value"] < current_value
        )

        equal = sum(
            1
            for card in self.deck
            if card["value"] == current_value
        )

        return {
            "higher": higher,
            "lower": lower,
            "equal": equal,
            "total": total,
        }

    def get_risk_level(self):
        """Estimate risk using the better of the two available choices.

        A tie is not counted as a successful Higher or Lower prediction.
        This is a best-choice indicator, not a prediction of which button
        the player will select.
        """
        odds = self.get_odds()
        total = odds["total"]

        if total <= 0:
            return "N/A"

        best_direction = max(
            odds["higher"],
            odds["lower"],
        )

        best_chance = best_direction / total

        if best_chance >= 0.65:
            return "LOW"

        if best_chance >= 0.45:
            return "MODERATE"

        return "HIGH"

    def format_odds(self):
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

    def table_file(self, result=""):
        """Render the current casino table image."""
        return render_higher_lower_table(
            current_card=self.card_art_tuple(
                self.current_card
            ),
            wager=self.bet,
            multiplier=self.multiplier,
            potential=self.current_potential_return(),
            profit=self.current_profit(),
            odds=self.get_odds(),
            previous_card=(
                self.card_art_tuple(self.previous_card)
                if self.previous_card
                else None
            ),
            next_card=(
                self.card_art_tuple(self.revealed_card)
                if self.revealed_card
                else None
            ),
            result=result,
            card_history=self.card_history[-5:],
            next_multiplier=self.next_multiplier_value(),
            next_potential=self.next_potential_return(),
            risk_level=self.get_risk_level(),
            milestone=self.milestone_message,
        )

    def current_embed(self, result=""):
        """Build the embed that displays the casino table."""
        odds = self.get_odds()

        embed = discord.Embed(
            title="🃏 ONYX HIGHER OR LOWER",
            description=(
                f"**Wager:** {money(self.bet)}\n"
                f"**Current card:** "
                f"{self.card_text(self.current_card)}\n"
                "**Card order:** "
                "A, 2, 3, 4, 5, 6, 7, 8, 9, 10, J, Q, K\n\n"
                f"**Correct guesses:** {self.correct_guesses}\n"
                f"**Multiplier:** {self.multiplier:.2f}x\n"
                f"**Current return:** "
                f"{money(self.current_potential_return())}\n"
                f"**Current profit:** "
                f"{money(self.current_profit())}\n\n"
                f"**Next multiplier:** "
                f"{self.next_multiplier_value():.2f}x\n"
                f"**Next correct return:** "
                f"{money(self.next_potential_return())}\n"
                f"**Best-choice risk:** {self.get_risk_level()}\n\n"
                f"{self.format_odds()}\n\n"
                f"{result or self.last_result}\n"
                f"{self.milestone_message or ''}\n\n"
                "**Choose Higher or Lower.**"
            ),
            color=discord.Color.from_rgb(20, 150, 85),
        )

        embed.set_image(
            url="attachment://onyx_higher_lower.png"
        )

        embed.set_footer(
            text="ONYX CASINO • ACE LOW • KING HIGH"
        )

        return embed

    def update_buttons(self):
        for child in self.children:
            if child.custom_id == "onyx_higher_lower_cashout":
                child.disabled = (
                    self.correct_guesses <= 0
                    or self.finished
                )

            elif child.custom_id in {
                "onyx_higher_lower_higher",
                "onyx_higher_lower_lower",
            }:
                child.disabled = (
                    self.finished
                    or not self.deck
                )

    async def update_game_message(
        self,
        interaction,
        result="",
    ):
        """Update the live message and replace its table artwork."""
        self.update_buttons()

        image_file = self.table_file(result=result)
        embed = self.current_embed(result=result)

        if interaction.response.is_done():
            await interaction.edit_original_response(
                embed=embed,
                attachments=[image_file],
                view=self,
            )
        else:
            await interaction.response.edit_message(
                embed=embed,
                attachments=[image_file],
                view=self,
            )

    async def settle_result(
        self,
        interaction,
        outcome,
        payout,
        result_text,
    ):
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

            image_file = self.table_file(result=result_text)
            embed = self.current_embed(result=result_text)

            if interaction.response.is_done():
                return await interaction.edit_original_response(
                    embed=embed,
                    attachments=[image_file],
                    view=None,
                )

            return await interaction.response.edit_message(
                embed=embed,
                attachments=[image_file],
                view=None,
            )

        finally:
            self.settling = False

    async def guess(self, interaction, direction):
        if self.finished or self.settling:
            return await interaction.response.send_message(
                "This game has already ended.",
                ephemeral=True,
            )

        if direction not in {"higher", "lower"}:
            return await interaction.response.send_message(
                "That is not a valid prediction.",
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
                    f"Final return: "
                    f"{money(self.current_potential_return())}"
                ),
            )

        self.settling = True

        try:
            previous_card = self.current_card
            next_card = self.deck.pop()

            self.previous_card = previous_card
            self.revealed_card = next_card
            self.current_card = next_card

            self.card_history.append(
                self.card_history_text(next_card)
            )
            self.card_history = self.card_history[-20:]

            # Clear the previous celebration before evaluating this draw.
            self.milestone_message = None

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
                    "❌ **Wrong guess!**\n"
                    f"Previous card: "
                    f"{self.card_text(previous_card)}\n"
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

            self.milestone_message = MILESTONES.get(
                self.correct_guesses
            )

            self.last_result = (
                f"🎉 **Correct!** The next card was "
                f"{self.card_text(next_card)}.\n"
                f"Your multiplier increased to "
                f"**{self.multiplier:.2f}x**."
            )

            if self.milestone_message:
                self.last_result += (
                    f"\n\n{self.milestone_message}"
                )

            self.update_buttons()

            if not self.deck:
                self.settling = False

                return await self.settle_result(
                    interaction,
                    "win",
                    self.current_potential_return(),
                    (
                        "🏆 **You completed the entire deck!**\n"
                        f"Correct guesses: "
                        f"**{self.correct_guesses}**\n"
                        f"Final multiplier: "
                        f"**{self.multiplier:.2f}x**\n"
                        f"Final return: "
                        f"{money(self.current_potential_return())}"
                    ),
                )

            self.settling = False

            return await self.update_game_message(
                interaction,
                result=self.last_result,
            )

        finally:
            self.settling = False

    async def cash_out(self, interaction):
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
