
"""ONYX Baccarat with configurable payouts and shoe size."""

import random
import discord

from cogs.economy._common import PlayerView, make_embed, money
from cogs.economy.games._controls import (
    get_arcade_config,
    get_game_maximum_payout,
)


SUITS = ("♠️", "♥️", "♦️", "♣️")
RANKS = (
    "A", "2", "3", "4", "5", "6", "7",
    "8", "9", "10", "J", "Q", "K",
)

DEFAULT_DECK_COUNT = 8

# Multipliers are total returns, including the original wager.
DEFAULT_BET_OPTIONS = {
    "player": ("Player", 2.00),
    "banker": ("Banker", 1.95),
    "tie": ("Tie", 9.00),
}


async def load_baccarat_settings(bot):
    """Load Baccarat rules and returns from the owner control center."""
    config = await get_arcade_config(bot)
    settings = config.get("game_settings", {}).get("baccarat", {})
    rules = settings.get("rules", {})
    odds = settings.get("odds", {})

    def read_number(key, default):
        value = rules.get(key, odds.get(key, default))
        try:
            value = float(value)
        except (TypeError, ValueError):
            return default

        if not 0 < value < 100:
            return default

        return value

    deck_count = rules.get(
        "deck_count",
        odds.get("deck_count", DEFAULT_DECK_COUNT),
    )

    try:
        deck_count = int(deck_count)
    except (TypeError, ValueError):
        deck_count = DEFAULT_DECK_COUNT

    # Baccarat shoes should use a reasonable whole number of decks.
    if not 1 <= deck_count <= 16:
        deck_count = DEFAULT_DECK_COUNT

    return {
        "deck_count": deck_count,
        "player_return": read_number("player_return", 2.00),
        "banker_return": read_number("banker_return", 1.95),
        "tie_return": read_number("tie_return", 9.00),
    }


def build_shoe(deck_count=DEFAULT_DECK_COUNT):
    """Create and shuffle a configurable baccarat shoe."""
    shoe = []

    for _ in range(deck_count):
        for suit in SUITS:
            for rank in RANKS:
                if rank == "A":
                    value = 1
                elif rank in {"10", "J", "Q", "K"}:
                    value = 0
                else:
                    value = int(rank)

                shoe.append({
                    "rank": rank,
                    "suit": suit,
                    "value": value,
                })

    random.shuffle(shoe)
    return shoe


def hand_total(cards):
    """Return the Baccarat hand total, from zero through nine."""
    return sum(card["value"] for card in cards) % 10


def format_hand(cards):
    return "  ".join(
        f"{card['rank']}{card['suit']}" for card in cards
    )


def banker_draws(banker_total, player_third):
    """Apply the standard Baccarat Banker third-card rules."""
    if player_third is None:
        return banker_total <= 5

    if banker_total <= 2:
        return True
    if banker_total == 3:
        return player_third != 8
    if banker_total == 4:
        return 2 <= player_third <= 7
    if banker_total == 5:
        return 4 <= player_third <= 7
    if banker_total == 6:
        return player_third in {6, 7}

    return False


def play_baccarat(deck_count=DEFAULT_DECK_COUNT):
    """Deal one round without replacement from a shuffled shoe."""
    shoe = build_shoe(deck_count)

    player = [shoe.pop(), shoe.pop()]
    banker = [shoe.pop(), shoe.pop()]

    player_total = hand_total(player)
    banker_total = hand_total(banker)

    if player_total not in {8, 9} and banker_total not in {8, 9}:
        player_third = None

        if player_total <= 5:
            card = shoe.pop()
            player.append(card)
            player_third = card["value"]

        if banker_draws(banker_total, player_third):
            banker.append(shoe.pop())

    player_total = hand_total(player)
    banker_total = hand_total(banker)

    if player_total > banker_total:
        winner = "player"
    elif banker_total > player_total:
        winner = "banker"
    else:
        winner = "tie"

    return {
        "player": player,
        "banker": banker,
        "player_total": player_total,
        "banker_total": banker_total,
        "winner": winner,
    }


class BaccaratView(PlayerView):
    """Button-based Baccarat game for one ONYX player."""

    def __init__(
        self, bot, user_id, bet, reference,
        result_handler=None, streak_id=None,
    ):
        super().__init__(
            bot, user_id, bet, "baccarat", reference,
            timeout=90, streak_id=streak_id,
        )

        self.result_handler = result_handler
        self.selected_bet = None
        self.selection_buttons = {}
        self.baccarat_settings = None

        for label, bet_type in (
            ("Player", "player"),
            ("Banker", "banker"),
            ("Tie", "tie"),
        ):
            button = discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.danger,
                row=0,
                custom_id=f"onyx_baccarat_{bet_type}",
            )
            button.callback = self.make_selection_callback(bet_type)
            self.selection_buttons[bet_type] = button
            self.add_item(button)

        self.deal_button = discord.ui.Button(
            label="Deal Cards",
            emoji="🃏",
            style=discord.ButtonStyle.success,
            row=1,
            custom_id="onyx_baccarat_deal",
        )
        self.deal_button.callback = self.deal
        self.add_item(self.deal_button)

    def current_embed(self, message=None):
        settings = self.baccarat_settings or {
            "deck_count": DEFAULT_DECK_COUNT,
            "player_return": 2.00,
            "banker_return": 1.95,
            "tie_return": 9.00,
        }

        selected = (
            BET_OPTIONS[self.selected_bet][0]
            if self.selected_bet else "None"
        ) if "BET_OPTIONS" in globals() else (
            self.selected_bet.title() if self.selected_bet else "None"
        )

        description = (
            f"**Wager:** {money(self.bet)}\n"
            f"**Selected Bet:** {selected}\n\n"
            "**Total returns (including wager):**\n"
            f"🟦 Player — **{settings['player_return']:.2f}x**\n"
            f"🟥 Banker — **{settings['banker_return']:.2f}x**\n"
            f"🟩 Tie — **{settings['tie_return']:.2f}x**\n\n"
            f"**Shoe:** {settings['deck_count']} decks\n"
            "Player/Banker bets push on a tie. "
            "Standard third-card rules apply. "
            "Only the last digit of each hand total counts."
        )

        if message:
            description += f"\n\n{message}"

        return make_embed("🃏 ONYX BACCARAT", description)

    def make_selection_callback(self, bet_type):
        async def callback(interaction):
            if self.finished or self.settling:
                return await interaction.response.send_message(
                    "This Baccarat game has already ended.",
                    ephemeral=True,
                )

            if interaction.user.id != self.user_id:
                return await interaction.response.send_message(
                    "This game belongs to another player.",
                    ephemeral=True,
                )

            self.selected_bet = bet_type

            for key, button in self.selection_buttons.items():
                button.style = (
                    discord.ButtonStyle.success
                    if key == bet_type
                    else discord.ButtonStyle.danger
                )

            await interaction.response.edit_message(
                embed=self.current_embed(
                    f"Selected bet: **{bet_type.title()}**. "
                    "Press Deal Cards when ready."
                ),
                view=self,
            )

        return callback

    async def deal(self, interaction):
        if self.finished or self.settling:
            return await interaction.response.send_message(
                "This Baccarat game has already ended.",
                ephemeral=True,
            )

        if interaction.user.id != self.user_id:
            return await interaction.response.send_message(
                "This game belongs to another player.",
                ephemeral=True,
            )

        if not self.selected_bet:
            return await interaction.response.send_message(
                "Choose Player, Banker, or Tie before dealing.",
                ephemeral=True,
            )

        self.settling = True

        try:
            # Load the latest owner settings when the round is dealt.
            self.baccarat_settings = await load_baccarat_settings(
                self.bot
            )

            round_result = play_baccarat(
                self.baccarat_settings["deck_count"]
            )

            winner = round_result["winner"]
            player_cards = format_hand(round_result["player"])
            banker_cards = format_hand(round_result["banker"])
            player_total = round_result["player_total"]
            banker_total = round_result["banker_total"]

            result_text = (
                f"**PLAYER:** {player_cards}\n"
                f"Total: **{player_total}**\n\n"
                f"**BANKER:** {banker_cards}\n"
                f"Total: **{banker_total}**\n\n"
                f"🏆 Winning hand: **{winner.title()}**"
            )

            maximum_payout = await get_game_maximum_payout(
                self.bot,
                "baccarat",
            )

            if self.selected_bet == winner:
                multiplier = self.baccarat_settings[
                    f"{winner}_return"
                ]

                requested_payout = int(self.bet * multiplier)
                payout = min(requested_payout, maximum_payout)
                outcome = "win"

                result_text += (
                    f"\n\n🎉 **You won!**\n"
                    f"Multiplier: **{multiplier:.2f}x**\n"
                    f"**Total return: {money(payout)}**"
                )

                if payout < requested_payout:
                    result_text += (
                        "\n\n⚠️ Your Baccarat maximum payout "
                        "limited this return."
                    )

            elif (
                winner == "tie"
                and self.selected_bet in {"player", "banker"}
            ):
                payout = self.bet
                outcome = "push"
                result_text += (
                    "\n\n🤝 **Tie!** Your wager was returned."
                )

            else:
                payout = 0
                outcome = "loss"
                result_text += (
                    f"\n\n❌ **You lost {money(self.bet)}.**"
                )

            self.finished = True
            self.disable_controls()

            if self.result_handler:
                await self.result_handler(
                    interaction,
                    self,
                    outcome,
                    payout,
                    result_text,
                )
            else:
                await interaction.response.edit_message(
                    embed=make_embed(
                        "🃏 ONYX BACCARAT",
                        result_text,
                    ),
                    view=self,
                )

        finally:
            self.settling = False
