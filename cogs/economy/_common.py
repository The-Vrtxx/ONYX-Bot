
"""Shared utilities for the ONYX global economy and arcade games."""

import uuid
from datetime import datetime, timezone

import discord

from currency_system import (
    MAX_CREDITS,
    get_credit_balance,
    grant_credits,
    spend_credits,
    update_discord_user_profile,
)

from cogs.economy.games._streaks import cancel_streak_round
from cogs.economy.games._controls import (
    get_arcade_config,
    game_is_enabled,
    validate_wager,
    get_game_maximum_payout,
)


COLOR = discord.Color.from_rgb(25, 190, 190)
ARCADE_GAMES = {
    "blackjack", "slots", "dice", "betflip",
    "mines", "roulette", "crash", "baccarat",
    "higher_lower",
}


def _game_from_source(source):
    """Resolve a game name from ledger source identifiers."""
    source_name = str(source).casefold()
    for game in ARCADE_GAMES:
        if source_name == game or source_name.startswith(f"{game}_"):
            return game
    return None


def money(amount):
    """Format an amount of Credits."""
    return f"{int(amount):,} Credits"


def make_embed(title, description, color=COLOR):
    """Create a consistent ONYX economy embed."""
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_footer(text="ONYX • GLOBAL ECONOMY")
    return embed


async def get_balance(bot, user_id):
    """Get the current global Credits balance."""
    async with bot.db.pool.acquire() as conn:
        wallet = await get_credit_balance(conn, user_id)
    return int(wallet["credits"])


async def balance_line(bot, user_id):
    """Return a formatted current balance line."""
    balance = await get_balance(bot, user_id)
    return f"**Current Balance:** {money(balance)}"


async def place_wager(bot, user_id, amount, source):
    """Validate and deduct a wager using that game's live owner controls."""
    try:
        if isinstance(amount, bool):
            raise ValueError
        amount = int(amount)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Enter a valid wager amount."}

    if amount <= 0 or amount > MAX_CREDITS:
        return {"ok": False, "error": "Enter a valid positive wager."}

    game = _game_from_source(source)
    if not game:
        return {"ok": False, "error": "This arcade game is not recognized."}

    validation = await validate_wager(bot, amount, game=game)
    if not validation.get("ok"):
        return validation

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            settings = await conn.fetchrow("""
                SELECT enabled
                FROM onyx_economy_settings
                WHERE id=1
            """)
            if not settings or not settings["enabled"]:
                return {"ok": False, "error": "The ONYX economy is disabled."}

            return await spend_credits(
                conn,
                user_id,
                amount,
                source,
                "ONYX Arcade wager",
            )


async def pay_out(
    bot,
    user_id,
    amount,
    source,
    reference=None,
    display_name=None,
    username=None,
):
    """Pay a game result, limiting winnings to the active payout ceiling.

    Refunds and pushes return the player's own wager and are exempt from
    payout ceilings. Normal winnings are capped rather than rejected, so
    a valid game result cannot become an unpaid payout just because the
    configured ceiling is lower than the calculated result.

    The returned result includes requested_amount, paid_amount, and
    capped so callers can display the actual amount when needed.
    """
    try:
        if isinstance(amount, bool):
            raise ValueError
        requested_amount = int(amount)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Payout must be a valid amount."}

    if requested_amount <= 0:
        return {"ok": False, "error": "Payout must be positive."}

    if requested_amount > MAX_CREDITS:
        return {
            "ok": False,
            "error": "Payout exceeds the maximum Credits limit.",
        }

    source_name = str(source).casefold()
    is_return = (
        source_name.endswith("_refund")
        or source_name.endswith("_push")
    )

    amount = requested_amount
    maximum_payout = None

    game = _game_from_source(source)

    if not is_return and game:
        maximum_payout = int(
            await get_game_maximum_payout(bot, game)
        )
        amount = min(amount, maximum_payout)

    elif not is_return and not game:
        config = await get_arcade_config(bot)
        maximum_payout = int(config["maximum_payout"])
        amount = min(amount, maximum_payout)

    if amount <= 0:
        return {
            "ok": False,
            "error": "The configured payout limit does not allow this payout.",
        }

    reference = str(reference or uuid.uuid4().hex)

    async with bot.db.pool.acquire() as conn:
        async with conn.transaction():
            try:
                await update_discord_user_profile(
                    conn,
                    int(user_id),
                    display_name=display_name,
                    username=username,
                )

                result = await grant_credits(
                    conn,
                    user_id,
                    amount,
                    source=source,
                    description="ONYX Arcade payout",
                    reference_id=reference,
                )

                if not result or not result.get("ok"):
                    return result or {
                        "ok": False,
                        "error": "The payout could not be processed.",
                    }

                result["requested_amount"] = requested_amount
                result["paid_amount"] = amount
                result["capped"] = amount < requested_amount
                result["maximum_payout"] = maximum_payout

                return result

            except ValueError as error:
                return {"ok": False, "error": str(error)}


class PlayerView(discord.ui.View):
    """Base view that restricts game controls to one player."""

    def __init__(
        self,
        bot,
        user_id,
        bet,
        game,
        reference,
        timeout=90,
        streak_id=None,
    ):
        super().__init__(timeout=timeout)
        self.bot = bot
        self.user_id = int(user_id)
        self.bet = int(bet)
        self.game = str(game)
        self.reference = str(reference)
        self.streak_id = str(streak_id) if streak_id is not None else None
        self.finished = False
        self.settling = False

    async def interaction_check(self, interaction):
        """Prevent other members from using another player's game."""
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "This game belongs to another player.",
                ephemeral=True,
            )
            return False

        if self.finished or self.settling:
            await interaction.response.send_message(
                "This game has already ended or is being settled.",
                ephemeral=True,
            )
            return False

        return True

    async def current_balance_text(self):
        return await balance_line(self.bot, self.user_id)

    def disable_controls(self):
        """Disable every button in this game."""
        for child in self.children:
            child.disabled = True

    async def refund(self):
        """Refund a normal wager or release an unfinished streak round."""
        if self.finished or self.settling:
            return

        self.settling = True

        try:
            if self.streak_id:
                await cancel_streak_round(
                    self.bot,
                    self.user_id,
                    self.streak_id,
                )
                self.finished = True
                self.disable_controls()
                return

            result = await pay_out(
                self.bot,
                self.user_id,
                self.bet,
                f"{self.game}_refund",
                f"{self.reference}:refund",
                display_name=getattr(self, "display_name", None),
                username=getattr(self, "username", None),
            )

            if result and result.get("ok"):
                self.finished = True
                self.disable_controls()

        finally:
            self.settling = False

    async def on_timeout(self):
        """Refund or release an unfinished game when the controls expire."""
        try:
            await self.refund()
        except Exception:
            pass
