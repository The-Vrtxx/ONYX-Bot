"""ONYX animated Slots game with owner-configurable odds and paytable."""

import asyncio
import random

import discord

from cogs.economy._common import (
    PlayerView,
    make_embed,
    money,
    pay_out,
)
from cogs.economy.games._controls import get_arcade_config
from cogs.economy.games._streaks import cancel_streak_round


SLOT_SYMBOLS = ("🍒", "🍋", "🍇", "🔔", "💎", "7️⃣")

# Defaults preserve the existing six equally likely symbols and paytable.
DEFAULT_SYMBOL_WEIGHTS = {symbol: 1 for symbol in SLOT_SYMBOLS}
DEFAULT_PAYOUTS = {
    "triple_seven": 10,
    "triple_other": 5,
    "any_pair": 2,
}


class SlotsView(PlayerView):
    """Animated ONYX slot machine."""

    SPIN_FRAMES = 5
    FRAME_DELAY = 0.45
    STOP_DELAY = 0.55

    def __init__(
        self,
        bot,
        user_id,
        bet,
        reference,
        result_handler=None,
        streak_id=None,
    ):
        super().__init__(
            bot,
            user_id,
            bet,
            "slots",
            reference,
            timeout=90,
            streak_id=streak_id,
        )

        self.spinning = False
        self.result_handler = result_handler
        self.settlement_started = False
        self.symbol_weights = dict(DEFAULT_SYMBOL_WEIGHTS)
        self.payouts = dict(DEFAULT_PAYOUTS)

    async def load_game_settings(self):
        """Load a snapshot of Slots odds and payouts for this round."""
        config = await get_arcade_config(self.bot)
        settings = config.get("game_settings", {}).get("slots", {})
        odds = settings.get("odds", {})
        rules = settings.get("rules", {})

        raw_weights = odds.get("symbol_weights", {})
        if isinstance(raw_weights, dict):
            weights = {}
            for symbol in SLOT_SYMBOLS:
                try:
                    weight = int(raw_weights.get(symbol, DEFAULT_SYMBOL_WEIGHTS[symbol]))
                except (TypeError, ValueError):
                    weight = DEFAULT_SYMBOL_WEIGHTS[symbol]
                weights[symbol] = max(1, min(weight, 1_000_000))
            self.symbol_weights = weights

        raw_payouts = rules.get("payouts", odds.get("payouts", {}))
        if isinstance(raw_payouts, dict):
            payouts = {}
            for key, default in DEFAULT_PAYOUTS.items():
                try:
                    value = int(raw_payouts.get(key, default))
                except (TypeError, ValueError):
                    value = default
                payouts[key] = max(0, min(value, 1000))
            self.payouts = payouts

    def spin_symbol(self):
        symbols = tuple(self.symbol_weights)
        weights = tuple(self.symbol_weights[symbol] for symbol in symbols)
        return random.choices(symbols, weights=weights, k=1)[0]

    def slot_embed(self, reels, status=""):
        display = "　|　".join(
            f"**{symbol}**" for symbol in reels
        )

        embed = make_embed(
            "🎰 ONYX ARCADE SLOTS",
            (
                f"**Wager:** {money(self.bet)}\n\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"# {display}\n"
                "━━━━━━━━━━━━━━━━━━━━\n\n"
                f"{status}"
            ),
        )

        embed.set_footer(text="ONYX Arcade • Slot Machine")
        return embed

    def calculate_multiplier(self, reels):
        """Return the configured total-return multiplier."""
        if reels == ["7️⃣", "7️⃣", "7️⃣"]:
            return self.payouts["triple_seven"]

        if len(set(reels)) == 1:
            return self.payouts["triple_other"]

        if len(set(reels)) == 2:
            return self.payouts["any_pair"]

        return 0

    async def finish_result(self, interaction, reels, multiplier):
        """Settle a completed spin exactly once."""
        if multiplier:
            winnings = self.bet * multiplier
            result = (
                f"🎉 **YOU WON!**\n\n"
                f"Multiplier: **{multiplier}x**\n"
                f"Payout: **{money(winnings)}**"
            )

            if self.result_handler:
                self.settlement_started = True
                await self.result_handler(
                    interaction, self, "win", winnings, result
                )
                return

            self.settlement_started = True
            paid = await pay_out(
                self.bot,
                self.user_id,
                winnings,
                "slots_payout",
                self.reference,
            )
            if not paid or not paid.get("ok"):
                result += "\n\n⚠️ Your payout needs administrator review."
            color = discord.Color.gold()
        else:
            result = (
                f"❌ **No win this time.**\n\n"
                f"You lost **{money(self.bet)}**."
            )

            if self.result_handler:
                self.settlement_started = True
                await self.result_handler(
                    interaction, self, "loss", 0, result
                )
                return

            self.settlement_started = True
            color = discord.Color.red()

        final_embed = self.slot_embed(reels, result)
        final_embed.color = color
        await interaction.edit_original_response(
            embed=final_embed,
            view=self,
        )

    async def recover_failed_spin(self):
        """Refund or release a spin that failed before settlement began."""
        if self.streak_id:
            await cancel_streak_round(
                self.bot, self.user_id, self.streak_id
            )
            return

        await pay_out(
            self.bot,
            self.user_id,
            self.bet,
            "slots_refund",
            f"{self.reference}:refund",
        )

    @discord.ui.button(
        label="Spin",
        emoji="🎰",
        style=discord.ButtonStyle.success,
    )
    async def spin(self, interaction, button):
        if self.spinning or self.finished or self.settling:
            return await interaction.response.send_message(
                "This slot machine is already spinning or finished.",
                ephemeral=True,
            )

        self.spinning = True
        self.settling = True
        self.finished = True
        button.disabled = True

        try:
            await self.load_game_settings()
            final_reels = [self.spin_symbol() for _ in range(3)]
            multiplier = self.calculate_multiplier(final_reels)

            await interaction.response.edit_message(
                embed=self.slot_embed(
                    ["❔", "❔", "❔"], "🎰 **Spinning...**"
                ),
                view=self,
            )

            for _ in range(self.SPIN_FRAMES):
                animated_reels = [self.spin_symbol() for _ in range(3)]
                await interaction.edit_original_response(
                    embed=self.slot_embed(
                        animated_reels, "🎰 **Reels spinning...**"
                    ),
                    view=self,
                )
                await asyncio.sleep(self.FRAME_DELAY)

            displayed_reels = [self.spin_symbol() for _ in range(3)]
            for stopped in range(1, 4):
                displayed_reels[stopped - 1] = final_reels[stopped - 1]
                status = (
                    f"🎰 **Reel {stopped} stopped!**"
                    if stopped < 3
                    else "🎰 **All reels stopped!**"
                )
                await interaction.edit_original_response(
                    embed=self.slot_embed(displayed_reels, status),
                    view=self,
                )
                await asyncio.sleep(self.STOP_DELAY)

            await self.finish_result(interaction, final_reels, multiplier)

        except Exception:
            if not self.settlement_started:
                try:
                    await self.recover_failed_spin()
                    self.settlement_started = True
                except Exception:
                    pass
            raise
        finally:
            self.settling = False
