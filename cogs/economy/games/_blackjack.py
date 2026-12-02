
"""ONYX Casino Blackjack — configurable graphical table."""

import random
import discord

from cogs.economy.games._blackjack_art import render_blackjack_table
from cogs.economy.games._blackjack_rules import load_blackjack_rules

from cogs.economy._common import (
    PlayerView,
    money,
    pay_out,
    place_wager,
)


ONYX_TEAL = discord.Color.from_rgb(0, 210, 190)
ONYX_GREEN = discord.Color.from_rgb(20, 190, 130)
ONYX_RED = discord.Color.from_rgb(220, 70, 85)


class BlackjackView(PlayerView):
    SUITS = ("♠", "♥", "♦", "♣")
    RANKS = (
        ("2", 2), ("3", 3), ("4", 4), ("5", 5),
        ("6", 6), ("7", 7), ("8", 8), ("9", 9),
        ("10", 10), ("J", 10), ("Q", 10),
        ("K", 10), ("A", 11),
    )

    DECK_COUNT = 6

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
        self.rules = None
        self.rules_loaded = False
        self.MAX_HANDS = 4

        self.deck = self.new_shoe()

        player[:] = [self.draw_card(), self.draw_card()]
        dealer[:] = [self.draw_card(), self.draw_card()]

        self.player = player
        self.dealer = dealer

        self.hands = [
            self.make_hand(
                self.player,
                int(bet),
                int(bet) if streak_id else 0,
                0 if streak_id else int(bet),
            )
        ]

        self.active_hand = 0
        self.insurance_bet = 0
        self.insurance_settled = False

        self.dealer_checked = self.dealer[0][1] == 10
        self.dealer_blackjack = (
            self.is_natural(self.dealer)
            if self.dealer_checked
            else False
        )

        self.extra_wagers = 0
        self.extra_payouts = 0
        self.streak_return = 0
        self.wallet_return = 0
        self.round_settled = False
        self.player_blackjack = self.is_natural(self.player)

        self.insurance_error = False
        self.settlement = None

        self.refresh_controls()

    async def load_rules(self):
        """Load a snapshot of the website-configured rules."""
        self.rules = await load_blackjack_rules(self.bot)
        self.MAX_HANDS = self.rules["max_hands"]
        self.rules_loaded = True
        self.refresh_controls()
        return self.rules

    def ensure_rules(self):
        """Safety fallback if an entry point forgot to load rules."""
        if self.rules is None:
            from cogs.economy.games._blackjack_rules import (
                DEFAULT_BLACKJACK_RULES,
            )
            self.rules = dict(DEFAULT_BLACKJACK_RULES)
            self.MAX_HANDS = self.rules["max_hands"]

    @staticmethod
    def make_hand(
        cards,
        bet,
        streak_bet=0,
        wallet_bet=0,
        split=False,
        split_aces=False,
    ):
        return {
            "cards": cards,
            "bet": int(bet),
            "streak_bet": int(streak_bet),
            "wallet_bet": int(wallet_bet),
            "finished": False,
            "doubled": False,
            "surrendered": False,
            "split": bool(split),
            "split_aces": bool(split_aces),
            "result": None,
            "payout": 0,
            "streak_return": 0,
            "wallet_return": 0,
        }

    @classmethod
    def new_shoe(cls):
        cards = []
        for _ in range(cls.DECK_COUNT):
            for suit in cls.SUITS:
                for rank, value in cls.RANKS:
                    cards.append((rank, value, suit))

        random.SystemRandom().shuffle(cards)
        return cards

    @classmethod
    def draw(cls):
        rank, value = random.choice(cls.RANKS)
        suit = random.choice(cls.SUITS)
        return rank, value, suit

    def draw_card(self):
        if not self.deck:
            self.deck = self.new_shoe()
        return self.deck.pop()

    @staticmethod
    def total(hand):
        value = sum(card[1] for card in hand)
        aces = sum(1 for card in hand if card[0] == "A")

        while value > 21 and aces:
            value -= 10
            aces -= 1

        return value

    @classmethod
    def is_natural(cls, hand):
        return len(hand) == 2 and cls.total(hand) == 21

    @staticmethod
    def is_pair(hand):
        return len(hand) == 2 and hand[0][1] == hand[1][1]

    @classmethod
    def is_soft(cls, hand):
        value = sum(card[1] for card in hand)
        aces = sum(1 for card in hand if card[0] == "A")

        while value > 21 and aces:
            value -= 10
            aces -= 1

        return aces > 0 and value <= 21

    @staticmethod
    def card_display(card, hidden=False):
        if hidden:
            return "`[ ONYX ]`"
        rank, _value, suit = card
        return f"`[ {rank} {suit} ]`"

    @classmethod
    def cards_display(cls, cards, hide_second=False):
        return "   ".join(
            cls.card_display(
                card,
                hidden=hide_second and index == 1,
            )
            for index, card in enumerate(cards)
        )

    @staticmethod
    def suit_name(card):
        return card[2]

    @property
    def current(self):
        return self.hands[self.active_hand]

    @property
    def current_cards(self):
        return self.current["cards"]

    def table_embed(self, reveal=False, result=""):
        dealer_total = (
            self.total(self.dealer) if reveal else "Hidden"
        )

        embed = discord.Embed(
            title="♠  ONYX BLACKJACK",
            description=f"**WAGER**\n💰 {money(self.bet)}",
            color=ONYX_TEAL,
        )

        if self.streak_id:
            embed.description += "\n🔥 **STREAK ROUND**"

        embed.add_field(
            name="♠  DEALER",
            value=f"**Total:** {dealer_total}",
            inline=True,
        )

        embed.add_field(
            name="🎮  TABLE STATUS",
            value="🏁 Round complete" if self.finished else "Your turn",
            inline=True,
        )

        for index, hand in enumerate(self.hands):
            active = (
                index == self.active_hand
                and not self.finished
                and not hand["finished"]
            )

            total = self.total(hand["cards"])

            if hand["finished"]:
                status = str(hand["result"] or "COMPLETE").upper()
            elif active:
                status = "🟢 YOUR TURN"
            else:
                status = "▫️ WAITING"

            embed.add_field(
                name=f"🂡 HAND {index + 1} · {total}",
                value=(
                    f"**Status:** {status}\n"
                    f"**Wager:** {money(hand['bet'])}"
                ),
                inline=True,
            )

        if self.insurance_bet:
            embed.add_field(
                name="🛡️ INSURANCE",
                value=money(self.insurance_bet),
                inline=True,
            )

        if result:
            embed.add_field(
                name="📊 ROUND RESULTS",
                value=result[:900],
                inline=False,
            )

        if self.finished:
            if all(hand["result"] == "Push" for hand in self.hands):
                embed.color = ONYX_TEAL
            elif any(
                hand["result"] in ("Win", "Natural Blackjack")
                for hand in self.hands
            ):
                embed.color = ONYX_GREEN
            else:
                embed.color = ONYX_RED

        embed.set_footer(text="ONYX CASINO  •  BLACKJACK")
        return embed

    def table_file(self, reveal=False, result=""):
        hands = [
            {
                **hand,
                "total": self.total(hand["cards"]),
            }
            for hand in self.hands
        ]

        # Keep using the existing graphical Blackjack art renderer.
        return render_blackjack_table(
            dealer=self.dealer,
            hands=hands,
            active_hand=self.active_hand,
            reveal=reveal,
            wager=self.bet,
            result=result,
            streak=bool(self.streak_id),
        )

    def display(self, reveal=False, result=""):
        embed = self.table_embed(reveal=reveal, result=result)
        embed.set_image(url="attachment://onyx_blackjack.png")
        return embed

    async def check_dealer_peek(self, interaction):
        if self.dealer_checked:
            if self.dealer_blackjack:
                await self.settle_insurance()
                await self.finish(interaction, dealer_plays=False)
                return True
            return False

        self.dealer_checked = True
        self.dealer_blackjack = self.is_natural(self.dealer)

        if self.dealer_blackjack:
            await self.settle_insurance()
            await self.finish(interaction, dealer_plays=False)
            return True

        return False

    def refresh_controls(self):
        self.ensure_rules()

        hand = self.current
        cards = hand["cards"]

        can_act = (
            not self.finished
            and not self.settling
            and not hand["finished"]
            and not self.dealer_blackjack
        )

        natural = self.is_natural(cards) and not hand["split"]

        self.hit.disabled = (
            not can_act
            or natural
            or (
                hand["split_aces"]
                and not self.rules["hit_split_aces"]
            )
        )

        self.stand.disabled = not can_act

        self.double_down.disabled = not (
            can_act
            and self.rules["double_enabled"]
            and not natural
            and len(cards) == 2
            and not hand["doubled"]
            and not hand["split_aces"]
            and (
                not hand["split"]
                or self.rules["double_after_split"]
            )
        )

        self.split.disabled = not (
            can_act
            and self.rules["split_enabled"]
            and not natural
            and len(cards) == 2
            and self.is_pair(cards)
            and len(self.hands) < self.MAX_HANDS
            and (
                not hand["split_aces"]
                or self.rules["resplit_aces"]
            )
        )

        self.surrender.disabled = not (
            can_act
            and self.rules["surrender_enabled"]
            and not natural
            and len(cards) == 2
            and not hand["doubled"]
            and not hand["split"]
        )

        self.insurance.disabled = not (
            not self.finished
            and not self.settling
            and self.rules["insurance_enabled"]
            and self.active_hand == 0
            and len(cards) == 2
            and len(self.hands) == 1
            and self.dealer[0][0] == "A"
            and self.insurance_bet == 0
            and not self.insurance_settled
            and not self.dealer_checked
        )

        self.next_hand.disabled = not (
            not self.finished
            and hand["finished"]
            and any(not item["finished"] for item in self.hands)
        )

    async def update_message(self, interaction, reveal=False, result=""):
        self.refresh_controls()

        image_file = self.table_file(reveal=reveal, result=result)

        kwargs = {
            "embed": self.display(reveal=reveal, result=result),
            "view": self,
            "attachments": [image_file],
        }

        if interaction.response.is_done():
            await interaction.edit_original_response(**kwargs)
        else:
            await interaction.response.edit_message(**kwargs)

    async def wallet_wager(self, interaction, amount, source):
        amount = int(amount)
        if amount <= 0:
            return False

        result = await place_wager(
            self.bot,
            self.user_id,
            amount,
            source,
        )

        if not result.get("ok"):
            message = result.get(
                "error",
                "Unable to place that additional wager.",
            )

            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(
                    message,
                    ephemeral=True,
                )
            return False

        self.extra_wagers += amount
        return True

    async def wallet_payout(self, amount, source):
        amount = int(amount)
        if amount <= 0:
            return True

        reference = (
            f"{self.reference}:{source}:"
            f"{self.extra_payouts}:{self.extra_wagers}"
        )

        result = await pay_out(
            self.bot,
            self.user_id,
            amount,
            source,
            reference,
        )

        if result and result.get("ok"):
            self.extra_payouts += amount
            return True

        return False

    async def settle_insurance(self):
        self.ensure_rules()

        if self.insurance_settled:
            return

        self.insurance_settled = True

        if self.insurance_bet and self.dealer_blackjack:
            payout = int(
                self.insurance_bet
                * self.rules["insurance_return"]
            )

            paid = await self.wallet_payout(
                payout,
                "blackjack_insurance_payout",
            )

            if not paid:
                self.insurance_error = True

    def calculate_hand_return(self, hand, multiplier):
        multiplier = float(multiplier)

        streak_return = int(hand["streak_bet"] * multiplier)
        wallet_return = int(hand["wallet_bet"] * multiplier)

        hand["streak_return"] = streak_return
        hand["wallet_return"] = wallet_return
        hand["payout"] = streak_return + wallet_return

    def build_settlement(self):
        self.ensure_rules()

        streak_return = 0
        wallet_return = 0
        wallet_wagers = self.insurance_bet

        streak_wins = 0
        streak_losses = 0
        streak_pushes = 0

        for hand in self.hands:
            wallet_wagers += hand["wallet_bet"]
            streak_return += hand["streak_return"]
            wallet_return += hand["wallet_return"]

            if hand["streak_bet"]:
                if hand["result"] in ("Win", "Natural Blackjack"):
                    streak_wins += 1
                elif hand["result"] == "Push":
                    streak_pushes += 1
                else:
                    streak_losses += 1

        self.streak_return = streak_return
        self.wallet_return = wallet_return

        return {
            "streak_wager": int(
                self.bet if self.streak_id else 0
            ),
            "streak_return": int(streak_return),
            "wallet_wagers": int(wallet_wagers),
            "wallet_return": int(wallet_return),
            "insurance_wager": int(self.insurance_bet),
            "insurance_return": (
                int(
                    self.insurance_bet
                    * self.rules["insurance_return"]
                )
                if self.dealer_blackjack
                else 0
            ),
            "hands": [
                {
                    "result": hand["result"],
                    "wager": int(hand["bet"]),
                    "streak_wager": int(hand["streak_bet"]),
                    "wallet_wager": int(hand["wallet_bet"]),
                    "streak_return": int(hand["streak_return"]),
                    "wallet_return": int(hand["wallet_return"]),
                }
                for hand in self.hands
            ],
            "streak_wins": streak_wins,
            "streak_losses": streak_losses,
            "streak_pushes": streak_pushes,
        }

    async def finish(self, interaction, dealer_plays=True):
        if self.finished or self.settling:
            return

        self.ensure_rules()
        self.settling = True

        try:
            if not self.dealer_checked:
                self.dealer_checked = True
                self.dealer_blackjack = self.is_natural(self.dealer)

            await self.settle_insurance()

            live_hands = [
                hand for hand in self.hands
                if (
                    not hand["surrendered"]
                    and self.total(hand["cards"]) <= 21
                )
            ]

            if dealer_plays and live_hands and not self.dealer_blackjack:
                while (
                    self.total(self.dealer) < 17
                    or (
                        self.rules["dealer_hits_soft_17"]
                        and self.total(self.dealer) == 17
                        and self.is_soft(self.dealer)
                    )
                ):
                    self.dealer.append(self.draw_card())

            dealer_total = self.total(self.dealer)

            for hand in self.hands:
                if hand["finished"] and hand["result"]:
                    continue

                player_total = self.total(hand["cards"])

                if hand["surrendered"]:
                    hand["result"] = "Surrender"
                    self.calculate_hand_return(
                        hand,
                        self.rules["surrender_return"],
                    )
                    continue

                if player_total > 21:
                    hand["result"] = "Bust"
                    self.calculate_hand_return(hand, 0)
                    continue

                natural = (
                    self.is_natural(hand["cards"])
                    and not hand["split"]
                )

                if natural:
                    if self.dealer_blackjack:
                        hand["result"] = "Push"
                        self.calculate_hand_return(
                            hand,
                            self.rules["push_return"],
                        )
                    else:
                        hand["result"] = "Natural Blackjack"
                        self.calculate_hand_return(
                            hand,
                            self.rules["natural_blackjack_return"],
                        )
                    continue

                if self.dealer_blackjack:
                    hand["result"] = "Dealer Blackjack"
                    self.calculate_hand_return(hand, 0)

                elif dealer_total > 21 or player_total > dealer_total:
                    hand["result"] = "Win"
                    self.calculate_hand_return(
                        hand,
                        self.rules["regular_win_return"],
                    )

                elif player_total == dealer_total:
                    hand["result"] = "Push"
                    self.calculate_hand_return(
                        hand,
                        self.rules["push_return"],
                    )

                else:
                    hand["result"] = "Loss"
                    self.calculate_hand_return(hand, 0)

            self.finished = True
            self.round_settled = True
            self.disable_controls()

            settlement = self.build_settlement()
            self.settlement = settlement

            result_lines = [
                (
                    f"**Hand {index + 1}:** {hand['result']} — "
                    f"{money(hand['payout'])} returned"
                )
                for index, hand in enumerate(self.hands)
            ]

            total_returned = (
                settlement["streak_return"]
                + settlement["wallet_return"]
            )

            result_lines.append(
                f"**Total returned:** {money(total_returned)}"
            )

            if self.insurance_error:
                result_lines.append(
                    "⚠️ Insurance payout needs administrator review."
                )

            result = "\n".join(result_lines)
            original = self.hands[0]

            if self.streak_id:
                if original["result"] in ("Win", "Natural Blackjack"):
                    outcome = "win"
                elif original["result"] == "Push":
                    outcome = "push"
                else:
                    outcome = "loss"
            else:
                total_wager = sum(hand["bet"] for hand in self.hands)
                total_return = sum(hand["payout"] for hand in self.hands)

                if total_return > total_wager:
                    outcome = "win"
                elif total_return == total_wager:
                    outcome = "push"
                else:
                    outcome = "loss"

            if self.result_handler:
                await self.result_handler(
                    interaction,
                    self,
                    outcome,
                    int(
                        settlement["streak_return"]
                        if self.streak_id
                        else sum(hand["payout"] for hand in self.hands)
                    ),
                    result,
                )
                return

            payout = (
                settlement["streak_return"]
                + settlement["wallet_return"]
            )

            if payout:
                paid = await pay_out(
                    self.bot,
                    self.user_id,
                    payout,
                    "blackjack_payout",
                    self.reference,
                )

                if not paid or not paid.get("ok"):
                    result += (
                        "\n\n⚠️ Your payout needs administrator review."
                    )

            await self.update_message(
                interaction,
                reveal=True,
                result=result,
            )

        finally:
            self.settling = False

    async def advance_or_finish(self, interaction):
        for index, hand in enumerate(self.hands):
            if not hand["finished"]:
                self.active_hand = index
                return await self.update_message(interaction)

        await self.finish(interaction)

    @discord.ui.button(
        label="HIT",
        emoji="🃏",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def hit(self, interaction, button):
        self.ensure_rules()

        if self.finished or self.settling:
            return

        hand = self.current

        if (
            hand["split_aces"]
            and not self.rules["hit_split_aces"]
        ):
            return await interaction.response.send_message(
                "Split aces receive only one additional card.",
                ephemeral=True,
            )

        await interaction.response.defer()

        if await self.check_dealer_peek(interaction):
            return

        hand["cards"].append(self.draw_card())

        if self.total(hand["cards"]) >= 21:
            hand["finished"] = True
            await self.advance_or_finish(interaction)
        else:
            await self.update_message(interaction)

    @discord.ui.button(
        label="STAND",
        emoji="✋",
        style=discord.ButtonStyle.secondary,
        row=0,
    )
    async def stand(self, interaction, button):
        if self.finished or self.settling:
            return

        await interaction.response.defer()

        if await self.check_dealer_peek(interaction):
            return

        self.current["finished"] = True
        await self.advance_or_finish(interaction)

    @discord.ui.button(
        label="DOUBLE",
        emoji="💰",
        style=discord.ButtonStyle.success,
        row=0,
    )
    async def double_down(self, interaction, button):
        self.ensure_rules()

        if self.finished or self.settling:
            return

        hand = self.current

        if (
            not self.rules["double_enabled"]
            or len(hand["cards"]) != 2
            or hand["doubled"]
            or hand["split_aces"]
            or (
                hand["split"]
                and not self.rules["double_after_split"]
            )
        ):
            return await interaction.response.send_message(
                "Double Down is not available on this hand.",
                ephemeral=True,
            )

        await interaction.response.defer()

        if await self.check_dealer_peek(interaction):
            return

        amount = int(hand["bet"])

        if not await self.wallet_wager(
            interaction,
            amount,
            "blackjack_double",
        ):
            return

        hand["wallet_bet"] += amount
        hand["bet"] += amount
        hand["doubled"] = True
        hand["cards"].append(self.draw_card())
        hand["finished"] = True

        await self.advance_or_finish(interaction)

    @discord.ui.button(
        label="SPLIT",
        emoji="✂️",
        style=discord.ButtonStyle.success,
        row=1,
    )
    async def split(self, interaction, button):
        self.ensure_rules()

        if self.finished or self.settling:
            return

        hand = self.current

        if (
            not self.rules["split_enabled"]
            or len(hand["cards"]) != 2
            or not self.is_pair(hand["cards"])
            or len(self.hands) >= self.MAX_HANDS
            or (
                hand["split_aces"]
                and not self.rules["resplit_aces"]
            )
        ):
            return await interaction.response.send_message(
                "This hand cannot be split.",
                ephemeral=True,
            )

        await interaction.response.defer()

        if await self.check_dealer_peek(interaction):
            return

        split_bet = int(hand["bet"])

        if not await self.wallet_wager(
            interaction,
            split_bet,
            "blackjack_split",
        ):
            return

        first, second = hand["cards"]
        splitting_aces = first[0] == "A"

        hand["cards"] = [first, self.draw_card()]
        hand["split"] = True
        hand["split_aces"] = splitting_aces

        new_hand = self.make_hand(
            cards=[second, self.draw_card()],
            bet=split_bet,
            streak_bet=0,
            wallet_bet=split_bet,
            split=True,
            split_aces=splitting_aces,
        )

        if splitting_aces and not self.rules["hit_split_aces"]:
            hand["finished"] = True
            new_hand["finished"] = True

        self.hands.insert(self.active_hand + 1, new_hand)
        await self.advance_or_finish(interaction)

    @discord.ui.button(
        label="INSURANCE",
        emoji="🛡️",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def insurance(self, interaction, button):
        self.ensure_rules()

        if self.finished or self.settling:
            return

        if (
            not self.rules["insurance_enabled"]
            or self.dealer[0][0] != "A"
            or self.active_hand != 0
            or len(self.current["cards"]) != 2
            or len(self.hands) != 1
            or self.insurance_bet
            or self.dealer_checked
        ):
            return await interaction.response.send_message(
                "Insurance is not available at this stage of the hand.",
                ephemeral=True,
            )

        amount = int(self.bet) // 2

        if amount <= 0:
            return await interaction.response.send_message(
                "Your wager is too small for insurance.",
                ephemeral=True,
            )

        await interaction.response.defer()

        if not await self.wallet_wager(
            interaction,
            amount,
            "blackjack_insurance",
        ):
            return

        self.insurance_bet = amount
        self.dealer_checked = True
        self.dealer_blackjack = self.is_natural(self.dealer)

        await self.settle_insurance()

        if self.dealer_blackjack:
            await self.finish(interaction, dealer_plays=False)
        else:
            await self.update_message(interaction)

    @discord.ui.button(
        label="SURRENDER",
        emoji="🏳️",
        style=discord.ButtonStyle.danger,
        row=1,
    )
    async def surrender(self, interaction, button):
        self.ensure_rules()

        if self.finished or self.settling:
            return

        hand = self.current

        if (
            not self.rules["surrender_enabled"]
            or len(hand["cards"]) != 2
            or hand["doubled"]
            or hand["split"]
        ):
            return await interaction.response.send_message(
                "Surrender is only available on your original first two cards.",
                ephemeral=True,
            )

        await interaction.response.defer()

        if await self.check_dealer_peek(interaction):
            return

        hand["surrendered"] = True
        hand["finished"] = True
        hand["result"] = "Surrender"

        self.calculate_hand_return(
            hand,
            self.rules["surrender_return"],
        )

        await self.advance_or_finish(interaction)

    @discord.ui.button(
        label="NEXT HAND",
        emoji="➡️",
        style=discord.ButtonStyle.primary,
        row=2,
    )
    async def next_hand(self, interaction, button):
        if self.finished or self.settling:
            return

        await interaction.response.defer()

        for index, hand in enumerate(self.hands):
            if not hand["finished"]:
                self.active_hand = index
                return await self.update_message(interaction)

        await self.finish(interaction)
