
"""ONYX Casino Blackjack engine."""

import random
import discord

from cogs.economy._common import (
    PlayerView,
    make_embed,
    money,
    pay_out,
    place_wager,
)


class BlackjackView(PlayerView):
    """Six-deck casino Blackjack with split-hand support."""

    SUITS = ("♠", "♥", "♦", "♣")
    RANKS = (
        ("2", 2), ("3", 3), ("4", 4), ("5", 5),
        ("6", 6), ("7", 7), ("8", 8), ("9", 9),
        ("10", 10), ("J", 10), ("Q", 10),
        ("K", 10), ("A", 11),
    )

    DECK_COUNT = 6
    MAX_HANDS = 4

    def __init__(
        self,
        bot,
        user_id,
        bet,
        reference,
        player,
        dealer,
        result_handler=None,
        streak_id=None,
    ):
        super().__init__(
            bot,
            user_id,
            bet,
            "blackjack",
            reference,
            timeout=180,
            streak_id=streak_id,
        )

        self.result_handler = result_handler

        # Build and shuffle a genuine six-deck shoe.
        self.deck = self.new_shoe()

        # Deal fresh cards from the shoe. Mutating the original lists
        # preserves compatibility with the existing economy callers.
        dealt_player = [self.draw_card(), self.draw_card()]
        dealt_dealer = [self.draw_card(), self.draw_card()]

        player[:] = dealt_player
        dealer[:] = dealt_dealer

        self.player = player
        self.dealer = dealer

        self.hands = [
            {
                "cards": self.player,
                "bet": int(bet),
                "origin": "streak" if streak_id else "wallet",
                "finished": False,
                "doubled": False,
                "surrendered": False,
                "result": None,
                "payout": 0,
            }
        ]

        self.active_hand = 0
        self.insurance_bet = 0
        self.insurance_settled = False
        self.dealer_checked = False
        self.dealer_blackjack = False
        self.round_settled = False
        self.extra_wagers = 0
        self.extra_payouts = 0

        self.player_blackjack = self.is_natural(self.player)

        if self.streak_id:
            # Streak wagers remain in the streak pot.
            # Additional wagers are funded separately from the wallet.
            self.double_down.disabled = False
        self.refresh_controls()

    @classmethod
    def new_shoe(cls):
        """Create and shuffle six complete standard decks."""

        cards = []

        for _ in range(cls.DECK_COUNT):
            for suit in cls.SUITS:
                for rank, value in cls.RANKS:
                    cards.append((rank, value, suit))

        random.SystemRandom().shuffle(cards)
        return cards

    @classmethod
    def draw(cls):
        """Compatibility helper for existing callers."""

        rank, value = random.choice(cls.RANKS)
        suit = random.choice(cls.SUITS)
        return rank, value, suit

    def draw_card(self):
        """Draw one unique card from this round's shoe."""

        if not self.deck:
            self.deck = self.new_shoe()

        return self.deck.pop()

    @staticmethod
    def total(hand):
        total = sum(card[1] for card in hand)
        aces = sum(1 for card in hand if card[0] == "A")

        while total > 21 and aces:
            total -= 10
            aces -= 1

        return total

    @classmethod
    def is_natural(cls, hand):
        return len(hand) == 2 and cls.total(hand) == 21

    @classmethod
    def is_pair(cls, hand):
        if len(hand) != 2:
            return False

        # Casino splitting is based on matching rank values.
        return hand[0][1] == hand[1][1]

    @classmethod
    def is_soft(cls, hand):
        total = sum(card[1] for card in hand)
        aces = sum(1 for card in hand if card[0] == "A")

        while total > 21 and aces:
            total -= 10
            aces -= 1

        return aces > 0 and total <= 21

    @staticmethod
    def format_hand(hand, hide_second=False):
        displayed = []

        for index, card in enumerate(hand):
            if hide_second and index == 1:
                displayed.append("`[ ?? ]`")
            else:
                rank, _value, suit = card
                displayed.append(f"`[ {rank} {suit} ]`")

        return "　".join(displayed)

    @property
    def current(self):
        return self.hands[self.active_hand]

    @property
    def current_cards(self):
        return self.current["cards"]

    def refresh_controls(self):
        hand = self.current
        cards = hand["cards"]
        can_act = not self.finished and not hand["finished"]

        self.hit.disabled = not can_act
        self.stand.disabled = not can_act

        self.double_down.disabled = not (
            can_act and len(cards) == 2 and not hand["doubled"]
        )

        self.split.disabled = not (
            can_act
            and len(cards) == 2
            and self.is_pair(cards)
            and len(self.hands) < self.MAX_HANDS
        )

        self.surrender.disabled = not (
            can_act
            and len(cards) == 2
            and not hand["doubled"]
        )

        self.insurance.disabled = not (
            can_act
            and self.active_hand == 0
            and len(self.player) == 2
            and self.dealer[0][0] == "A"
            and self.insurance_bet == 0
            and not self.insurance_settled
        )

        self.next_hand.disabled = not (
            not self.finished
            and hand["finished"]
            and any(not item["finished"] for item in self.hands)
        )

    def display(self, reveal=False, result=""):
        dealer_total = self.total(self.dealer) if reveal else None

        embed = make_embed(
            "🃏 ONYX BLACKJACK",
            (
                f"**Original wager:** {money(self.bet)}\n"
                f"**Hands:** {len(self.hands)}/{self.MAX_HANDS}\n"
                "━━━━━━━━━━━━━━━━━━━━"
            ),
        )

        embed.add_field(
            name=(
                f"DEALER — {dealer_total}"
                if reveal
                else "DEALER — Hidden"
            ),
            value=self.format_hand(
                self.dealer,
                hide_second=not reveal,
            ),
            inline=False,
        )

        for index, hand in enumerate(self.hands):
            total = self.total(hand["cards"])
            active = " ◀ CURRENT HAND" if (
                index == self.active_hand and not self.finished
            ) else ""

            status = ""

            if hand["finished"]:
                status = f"\n**Status:** {hand['result'] or 'Complete'}"

            embed.add_field(
                name=(
                    f"HAND {index + 1} — {total}"
                    f"{active}"
                ),
                value=(
                    f"{self.format_hand(hand['cards'])}\n"
                    f"**Wager:** {money(hand['bet'])}"
                    f"{status}"
                ),
                inline=False,
            )

        if self.insurance_bet:
            embed.add_field(
                name="INSURANCE",
                value=money(self.insurance_bet),
                inline=False,
            )

        if result:
            embed.add_field(
                name="ROUND RESULT",
                value=result,
                inline=False,
            )

        if not self.finished:
            embed.set_footer(
                text=(
                    "Hit • Stand • Double • Split • "
                    "Insurance • Surrender"
                )
            )
        else:
            embed.set_footer(text="ONYX Casino • Blackjack")

        return embed

    async def update_message(
        self,
        interaction,
        reveal=False,
        result="",
    ):
        self.refresh_controls()

        await interaction.response.edit_message(
            embed=self.display(reveal=reveal, result=result),
            view=self,
            attachments=[],
        )

    async def wallet_wager(self, interaction, amount, source):
        """Fund an additional wager from the regular Credits wallet."""

        result = await place_wager(
            self.bot,
            self.user_id,
            int(amount),
            source,
        )

        if not result.get("ok"):
            await interaction.response.send_message(
                result.get("error", "Unable to place that additional wager."),
                ephemeral=True,
            )
            return False

        self.extra_wagers += int(amount)
        return True

    async def wallet_payout(self, amount, source):
        """Pay an additional hand or side bet to the regular wallet."""

        amount = int(amount)

        if amount <= 0:
            return True

        result = await pay_out(
            self.bot,
            self.user_id,
            amount,
            source,
            f"{self.reference}:{source}:{self.extra_payouts}",
        )

        if result and result.get("ok"):
            self.extra_payouts += amount
            return True

        return False

    async def settle_insurance(self):
        if self.insurance_settled:
            return

        self.insurance_settled = True

        if not self.insurance_bet:
            return

        if self.dealer_blackjack:
            await self.wallet_payout(
                self.insurance_bet * 3,
                "blackjack_insurance_payout",
            )

    async def handle_win(self, interaction, payout, result):
        if self.result_handler:
            await self.result_handler(
                interaction,
                self,
                "win",
                int(payout),
                result,
            )
            return

        paid = await pay_out(
            self.bot,
            self.user_id,
            payout,
            "blackjack_payout",
            self.reference,
        )

        if not paid or not paid.get("ok"):
            result += "\n\n⚠️ Your payout needs administrator review."

        await self.update_message(interaction, reveal=True, result=result)

    async def handle_loss(self, interaction, result):
        if self.result_handler:
            await self.result_handler(
                interaction,
                self,
                "loss",
                0,
                result,
            )
            return

        await self.update_message(interaction, reveal=True, result=result)

    async def finish(self, interaction, dealer_plays=True):
        if self.finished or self.settling:
            return

        self.settling = True

        try:
            # Dealer checks for blackjack before player actions.
            if not self.dealer_checked:
                self.dealer_blackjack = self.is_natural(self.dealer)
                self.dealer_checked = True

            await self.settle_insurance()

            if dealer_plays:
                while self.total(self.dealer) < 17:
                    self.dealer.append(self.draw_card())

            dealer_total = self.total(self.dealer)

            for hand in self.hands:
                if hand["finished"]:
                    continue

                player_total = self.total(hand["cards"])
                wager = int(hand["bet"])

                if hand["surrendered"]:
                    hand["result"] = "Surrendered"
                    hand["payout"] = wager // 2
                    continue

                if player_total > 21:
                    hand["result"] = "Bust"
                    hand["payout"] = 0
                    continue

                if self.is_natural(hand["cards"]) and not hand.get("split", False):
                    if self.dealer_blackjack:
                        hand["result"] = "Push — both have Blackjack"
                        hand["payout"] = wager
                    else:
                        hand["result"] = "Natural Blackjack"
                        hand["payout"] = int(wager * 2.5)
                    continue

                if self.dealer_blackjack:
                    hand["result"] = "Dealer Blackjack"
                    hand["payout"] = 0
                elif dealer_total > 21 or player_total > dealer_total:
                    hand["result"] = "Win"
                    hand["payout"] = wager * 2
                elif player_total == dealer_total:
                    hand["result"] = "Push"
                    hand["payout"] = wager
                else:
                    hand["result"] = "Loss"
                    hand["payout"] = 0

            self.finished = True
            self.round_settled = True
            self.disable_controls()

            # The manager will be updated in the next file to settle
            # each hand and preserve streak accounting independently.
            wins = sum(
                1 for hand in self.hands
                if hand["result"] in ("Win", "Natural Blackjack")
            )
            losses = sum(
                1 for hand in self.hands
                if hand["result"] in ("Loss", "Bust", "Dealer Blackjack")
            )
            pushes = sum(
                1 for hand in self.hands
                if hand["result"] and "Push" in hand["result"]
            )

            total_payout = sum(hand["payout"] for hand in self.hands)
            result = "\n".join(
                f"**Hand {i + 1}:** {hand['result']} — "
                f"{money(hand['payout'])} returned"
                for i, hand in enumerate(self.hands)
            )

            result += (
                f"\n\n**Hands won:** {wins}"
                f"\n**Hands lost:** {losses}"
                f"\n**Pushes:** {pushes}"
                f"\n**Total hand returns:** {money(total_payout)}"
            )

            outcome = (
                "win" if wins > losses
                else "loss" if losses > wins
                else "push"
            )

            if self.result_handler:
                await self.result_handler(
                    interaction,
                    self,
                    outcome,
                    total_payout,
                    result,
                )
                return

            if total_payout:
                paid = await pay_out(
                    self.bot,
                    self.user_id,
                    total_payout,
                    "blackjack_payout",
                    self.reference,
                )

                if not paid or not paid.get("ok"):
                    result += "\n\n⚠️ Payout needs administrator review."

            await self.update_message(
                interaction,
                reveal=True,
                result=result,
            )

        finally:
            self.settling = False

    @discord.ui.button(
        label="Hit",
        emoji="🃏",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def hit(self, interaction, button):
        if self.finished or self.settling:
            return

        self.current_cards.append(self.draw_card())

        if self.total(self.current_cards) >= 21:
            self.current["finished"] = True
            await self.advance_or_finish(interaction)
        else:
            await self.update_message(interaction)

    @discord.ui.button(
        label="Stand",
        emoji="✋",
        style=discord.ButtonStyle.secondary,
        row=0,
    )
    async def stand(self, interaction, button):
        if self.finished or self.settling:
            return

        self.current["finished"] = True
        await self.advance_or_finish(interaction)

    @discord.ui.button(
        label="Double Down",
        emoji="💰",
        style=discord.ButtonStyle.success,
        row=0,
    )
    async def double_down(self, interaction, button):
        if self.finished or self.settling:
            return

        hand = self.current

        if len(hand["cards"]) != 2 or hand["doubled"]:
            return await interaction.response.send_message(
                "Double Down is only available on the first two cards.",
                ephemeral=True,
            )

        if not await self.wallet_wager(
            interaction,
            hand["bet"],
            "blackjack_double",
        ):
            return

        hand["bet"] *= 2
        hand["doubled"] = True
        hand["cards"].append(self.draw_card())
        hand["finished"] = True

        await self.advance_or_finish(interaction)

    @discord.ui.button(
        label="Split",
        emoji="✂️",
        style=discord.ButtonStyle.success,
        row=1,
    )
    async def split(self, interaction, button):
        if self.finished or self.settling:
            return

        hand = self.current

        if (
            len(hand["cards"]) != 2
            or not self.is_pair(hand["cards"])
            or len(self.hands) >= self.MAX_HANDS
        ):
            return await interaction.response.send_message(
                "This hand cannot be split.",
                ephemeral=True,
            )

        split_bet = int(hand["bet"])

        if not await self.wallet_wager(
            interaction,
            split_bet,
            "blackjack_split",
        ):
            return

        first, second = hand["cards"]

        hand["cards"] = [first, self.draw_card()]
        hand["split"] = True

        new_hand = {
            "cards": [second, self.draw_card()],
            "bet": split_bet,
            "origin": "wallet",
            "finished": False,
            "doubled": False,
            "surrendered": False,
            "split": True,
            "result": None,
            "payout": 0,
        }

        self.hands.insert(self.active_hand + 1, new_hand)

        await self.update_message(interaction)

    @discord.ui.button(
        label="Insurance",
        emoji="🛡️",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def insurance(self, interaction, button):
        if self.finished or self.settling:
            return

        insurance_amount = self.bet // 2

        if insurance_amount <= 0:
            return await interaction.response.send_message(
                "Your wager is too small for insurance.",
                ephemeral=True,
            )

        if not await self.wallet_wager(
            interaction,
            insurance_amount,
            "blackjack_insurance",
        ):
            return

        self.insurance_bet = insurance_amount
        self.dealer_blackjack = self.is_natural(self.dealer)
        self.dealer_checked = True

        await self.settle_insurance()

        if self.dealer_blackjack:
            self.finished = True
            self.disable_controls()
            await self.finish(interaction, dealer_plays=False)
        else:
            await self.update_message(interaction)

    @discord.ui.button(
        label="Surrender",
        emoji="🏳️",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def surrender(self, interaction, button):
        if self.finished or self.settling:
            return

        hand = self.current

        if len(hand["cards"]) != 2 or hand["doubled"]:
            return await interaction.response.send_message(
                "Surrender is only available on your first two cards.",
                ephemeral=True,
            )

        # Late surrender is not allowed if the dealer has blackjack.
        self.dealer_blackjack = self.is_natural(self.dealer)
        self.dealer_checked = True

        if self.dealer_blackjack:
            return await self.finish(interaction, dealer_plays=False)

        hand["surrendered"] = True
        hand["finished"] = True
        hand["result"] = "Surrendered"
        hand["payout"] = hand["bet"] // 2

        await self.advance_or_finish(interaction)

    @discord.ui.button(
        label="Next Hand",
        emoji="➡️",
        style=discord.ButtonStyle.primary,
        row=2,
    )
    async def next_hand(self, interaction, button):
        if self.finished or self.settling:
            return

        for index, hand in enumerate(self.hands):
            if not hand["finished"]:
                self.active_hand = index
                return await self.update_message(interaction)

        await self.finish(interaction)

    async def advance_or_finish(self, interaction):
        for index, hand in enumerate(self.hands):
            if not hand["finished"]:
                self.active_hand = index
                return await self.update_message(interaction)

        await self.finish(interaction)
