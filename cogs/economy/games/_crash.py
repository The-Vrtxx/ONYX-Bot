"""ONYX Crash game with a live multiplier and cash-out button."""

import asyncio
import math
import random
import time
import discord

from cogs.economy._common import PlayerView, make_embed, money
from cogs.economy.games._controls import get_game_maximum_payout

GROWTH_RATE = 0.12
UPDATE_INTERVAL = 0.9
MAX_CRASH_MULTIPLIER = 50.0
MIN_CRASH_MULTIPLIER = 1.50


class _MessageResponse:
    def is_done(self):
        return True


class _MessageInteraction:
    def __init__(self, user, message):
        self.user = user
        self.message = message
        self.response = _MessageResponse()

    async def edit_original_response(self, **kwargs):
        return await self.message.edit(**kwargs)


class CrashView(PlayerView):
    """Live Crash round for one Discord player."""

    def __init__(
        self, bot, user, bet, reference,
        result_handler=None, streak_id=None,
    ):
        super().__init__(
            bot, user.id, bet, "crash", reference,
            timeout=180, streak_id=streak_id,
        )
        self.player = user
        self.result_handler = result_handler
        random_value = random.random()
        crash_point = 0.99 / max(0.000001, 1 - random_value)
        self.crash_multiplier = min(
            MAX_CRASH_MULTIPLIER,
            max(
                MIN_CRASH_MULTIPLIER,
                math.floor(crash_point * 100) / 100,
            ),
        )
        self.started_at = None
        self.current_multiplier = 1.00
        self.current_payout = 0
        self.message = None
        self.animation_task = None
        self.cashout_button = discord.ui.Button(
            label="Cash Out", emoji="💰",
            style=discord.ButtonStyle.success, row=0,
        )
        self.cashout_button.callback = self.cash_out
        self.add_item(self.cashout_button)

    def start(self, message):
        self.message = message
        self.started_at = time.monotonic()
        self.animation_task = asyncio.create_task(self.run_animation())

    def calculate_multiplier(self):
        if self.started_at is None:
            return 1.00
        elapsed = time.monotonic() - self.started_at
        return round(math.exp(GROWTH_RATE * elapsed), 2)

    async def update_payout(self):
        calculated = int(self.bet * self.current_multiplier)
        maximum = await get_game_maximum_payout(self.bot, "crash")
        self.current_payout = min(calculated, maximum)

    def current_embed(self, result=None):
        multiplier_text = (
            f"**{self.current_multiplier:.2f}x**"
            if self.finished else f"# 🚀 {self.current_multiplier:.2f}x"
        )
        description = (
            f"**Wager:** {money(self.bet)}\n"
            f"**Current Multiplier:** {multiplier_text}\n"
            f"**Cash-Out Value:** {money(self.current_payout)}\n\n"
            "The multiplier keeps climbing until the round crashes.\n"
            "**Cash out before it crashes to secure your payout!**"
        )
        if result:
            description += f"\n\n{result}"
        return make_embed("🚀 ONYX CRASH", description)

    async def run_animation(self):
        try:
            while not self.finished and not self.settling:
                self.current_multiplier = self.calculate_multiplier()
                if self.current_multiplier >= self.crash_multiplier:
                    self.current_multiplier = self.crash_multiplier
                    await self.crash_round()
                    return
                await self.update_payout()
                if self.message:
                    try:
                        await self.message.edit(
                            embed=self.current_embed(), view=self
                        )
                    except discord.NotFound:
                        await self.refund()
                        return
                    except discord.HTTPException:
                        pass
                await asyncio.sleep(UPDATE_INTERVAL)
        except asyncio.CancelledError:
            return
        except Exception:
            if not self.finished:
                try:
                    await self.refund()
                except Exception:
                    pass

    async def crash_round(self):
        if self.finished or self.settling:
            return
        self.settling = True
        try:
            self.finished = True
            self.disable_controls()
            result = (
                f"💥 **CRASH!** The round ended at "
                f"**{self.crash_multiplier:.2f}x**.\n"
                f"You lost your wager of **{money(self.bet)}**."
            )
            if self.result_handler and self.message:
                interaction = _MessageInteraction(self.player, self.message)
                await self.result_handler(
                    interaction, self, "loss", 0, result
                )
            elif self.message:
                await self.message.edit(
                    embed=self.current_embed(result), view=self
                )
        finally:
            self.settling = False

    async def cash_out(self, interaction):
        if self.finished or self.settling:
            return await interaction.response.send_message(
                "This Crash round has already ended.", ephemeral=True
            )
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message(
                "This game belongs to another player.", ephemeral=True
            )
        self.settling = True
        try:
            self.current_multiplier = self.calculate_multiplier()
            if self.current_multiplier >= self.crash_multiplier:
                self.current_multiplier = self.crash_multiplier
                self.finished = True
                self.disable_controls()
                result = (
                    f"💥 **CRASH!** The round ended at "
                    f"**{self.crash_multiplier:.2f}x**.\n"
                    f"You lost **{money(self.bet)}**."
                )
                if self.result_handler:
                    await self.result_handler(
                        interaction, self, "loss", 0, result
                    )
                else:
                    await interaction.response.edit_message(
                        embed=self.current_embed(result), view=self
                    )
                return

            await self.update_payout()
            payout = int(self.current_payout)
            self.finished = True
            self.disable_controls()
            if self.animation_task:
                self.animation_task.cancel()
            result = (
                f"💰 **CASHED OUT!**\n"
                f"Multiplier: **{self.current_multiplier:.2f}x**\n"
                f"Payout: **{money(payout)}**"
            )
            if self.result_handler:
                await self.result_handler(
                    interaction, self, "win", payout, result
                )
            else:
                await interaction.response.edit_message(
                    embed=self.current_embed(result), view=self
                )
        finally:
            self.settling = False

    async def on_timeout(self):
        if self.animation_task:
            self.animation_task.cancel()
        await super().on_timeout()
