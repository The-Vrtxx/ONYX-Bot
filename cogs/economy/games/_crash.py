
"""ONYX Crash game with configurable live settings."""

import asyncio
import math
import random
import time
import discord

from cogs.economy._common import PlayerView, make_embed, money
from cogs.economy.games._controls import (
    get_arcade_config,
    get_game_maximum_payout,
)

DEFAULT_GROWTH_RATE = 0.12
DEFAULT_UPDATE_INTERVAL = 0.9
DEFAULT_MAX_CRASH_MULTIPLIER = 50.0
DEFAULT_MIN_CRASH_MULTIPLIER = 1.50
DEFAULT_HOUSE_EDGE = 0.99


async def load_crash_settings(bot):
    """Load live Crash settings from the owner control center."""
    config = await get_arcade_config(bot)
    settings = config.get("game_settings", {}).get("crash", {})
    rules = settings.get("rules", {})
    odds = settings.get("odds", {})

    def read_float(source, key, default, minimum, maximum):
        try:
            value = float(source.get(key, default))
        except (TypeError, ValueError):
            return default

        if not math.isfinite(value):
            return default

        return max(minimum, min(maximum, value))

    growth_rate = read_float(
        rules,
        "growth_rate",
        DEFAULT_GROWTH_RATE,
        0.01,
        2.0,
    )

    update_interval = read_float(
        rules,
        "update_interval",
        DEFAULT_UPDATE_INTERVAL,
        0.25,
        5.0,
    )

    minimum_crash = read_float(
        rules,
        "minimum_crash_multiplier",
        DEFAULT_MIN_CRASH_MULTIPLIER,
        1.01,
        100.0,
    )

    maximum_crash = read_float(
        rules,
        "maximum_crash_multiplier",
        DEFAULT_MAX_CRASH_MULTIPLIER,
        1.01,
        1000.0,
    )

    house_edge = read_float(
        odds,
        "house_edge",
        DEFAULT_HOUSE_EDGE,
        0.50,
        1.0,
    )

    if maximum_crash < minimum_crash:
        maximum_crash = max(
            DEFAULT_MAX_CRASH_MULTIPLIER,
            minimum_crash,
        )

    return {
        "growth_rate": growth_rate,
        "update_interval": update_interval,
        "minimum_crash_multiplier": minimum_crash,
        "maximum_crash_multiplier": maximum_crash,
        "house_edge": house_edge,
    }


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
        self,
        bot,
        user,
        bet,
        reference,
        result_handler=None,
        streak_id=None,
    ):
        # Crash is never eligible for streak mechanics.
        if streak_id is not None:
            raise ValueError(
                "Crash cannot be played as a streak game."
            )

        super().__init__(
            bot,
            user.id,
            bet,
            "crash",
            reference,
            timeout=180,
            streak_id=None,
        )

        self.player = user
        self.result_handler = result_handler

        self.settings = None
        self.settings_loaded = False

        self.growth_rate = DEFAULT_GROWTH_RATE
        self.update_interval = DEFAULT_UPDATE_INTERVAL
        self.maximum_crash_multiplier = (
            DEFAULT_MAX_CRASH_MULTIPLIER
        )
        self.minimum_crash_multiplier = (
            DEFAULT_MIN_CRASH_MULTIPLIER
        )
        self.house_edge = DEFAULT_HOUSE_EDGE

        # Initial value is replaced by the configured distribution
        # immediately before the round begins.
        self.crash_multiplier = DEFAULT_MIN_CRASH_MULTIPLIER

        self.started_at = None
        self.current_multiplier = 1.00
        self.current_payout = 0
        self.message = None
        self.animation_task = None

        self.cashout_button = discord.ui.Button(
            label="Cash Out",
            emoji="💰",
            style=discord.ButtonStyle.success,
            row=0,
        )

        self.cashout_button.callback = self.cash_out
        self.add_item(self.cashout_button)

    async def load_settings(self):
        """Load settings and determine the round's crash point."""
        if self.settings_loaded:
            return

        self.settings = await load_crash_settings(self.bot)

        self.growth_rate = self.settings["growth_rate"]
        self.update_interval = self.settings["update_interval"]
        self.minimum_crash_multiplier = (
            self.settings["minimum_crash_multiplier"]
        )
        self.maximum_crash_multiplier = (
            self.settings["maximum_crash_multiplier"]
        )
        self.house_edge = self.settings["house_edge"]

        random_value = random.random()

        crash_point = (
            self.house_edge
            / max(0.000001, 1 - random_value)
        )

        self.crash_multiplier = min(
            self.maximum_crash_multiplier,
            max(
                self.minimum_crash_multiplier,
                math.floor(crash_point * 100) / 100,
            ),
        )

        self.settings_loaded = True

    def start(self, message):
        """Start the live multiplier animation."""
        if not self.settings_loaded:
            raise RuntimeError(
                "Crash settings must be loaded before starting."
            )

        self.message = message
        self.started_at = time.monotonic()
        self.animation_task = asyncio.create_task(
            self.run_animation()
        )

    def calculate_multiplier(self):
        if self.started_at is None:
            return 1.00

        elapsed = time.monotonic() - self.started_at

        return round(
            math.exp(self.growth_rate * elapsed),
            2,
        )

    async def update_payout(self):
        calculated = int(
            self.bet * self.current_multiplier
        )

        maximum = await get_game_maximum_payout(
            self.bot,
            "crash",
        )

        self.current_payout = min(
            calculated,
            maximum,
        )

    def current_embed(self, result=None):
        multiplier_text = (
            f"**{self.current_multiplier:.2f}x**"
            if self.finished
            else f"# 🚀 {self.current_multiplier:.2f}x"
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

        return make_embed(
            "🚀 ONYX CRASH",
            description,
        )

    async def run_animation(self):
        try:
            while not self.finished and not self.settling:
                self.current_multiplier = (
                    self.calculate_multiplier()
                )

                if (
                    self.current_multiplier
                    >= self.crash_multiplier
                ):
                    self.current_multiplier = (
                        self.crash_multiplier
                    )
                    await self.crash_round()
                    return

                await self.update_payout()

                if self.message:
                    try:
                        await self.message.edit(
                            embed=self.current_embed(),
                            view=self,
                        )

                    except discord.NotFound:
                        await self.refund()
                        return

                    except discord.HTTPException:
                        pass

                await asyncio.sleep(self.update_interval)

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
                interaction = _MessageInteraction(
                    self.player,
                    self.message,
                )

                await self.result_handler(
                    interaction,
                    self,
                    "loss",
                    0,
                    result,
                )

            elif self.message:
                await self.message.edit(
                    embed=self.current_embed(result),
                    view=self,
                )

        finally:
            self.settling = False

    async def cash_out(self, interaction):
        if self.finished or self.settling:
            return await interaction.response.send_message(
                "This Crash round has already ended.",
                ephemeral=True,
            )

        if interaction.user.id != self.user_id:
            return await interaction.response.send_message(
                "This game belongs to another player.",
                ephemeral=True,
            )

        self.settling = True

        try:
            self.current_multiplier = (
                self.calculate_multiplier()
            )

            if (
                self.current_multiplier
                >= self.crash_multiplier
            ):
                self.current_multiplier = (
                    self.crash_multiplier
                )

                self.finished = True
                self.disable_controls()

                result = (
                    f"💥 **CRASH!** The round ended at "
                    f"**{self.crash_multiplier:.2f}x**.\n"
                    f"You lost **{money(self.bet)}**."
                )

                if self.result_handler:
                    await self.result_handler(
                        interaction,
                        self,
                        "loss",
                        0,
                        result,
                    )

                else:
                    await interaction.response.edit_message(
                        embed=self.current_embed(result),
                        view=self,
                    )

                if self.animation_task:
                    self.animation_task.cancel()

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
                    interaction,
                    self,
                    "win",
                    payout,
                    result,
                )

            else:
                await interaction.response.edit_message(
                    embed=self.current_embed(result),
                    view=self,
                )

        finally:
            self.settling = False

    async def on_timeout(self):
        if self.animation_task:
            self.animation_task.cancel()

        await super().on_timeout()
