
"""ONYX arcade manager.

Connects game results, Credits payouts, persistent statistics,
background achievements, graphical Blackjack artwork, and streaks.
"""

import uuid
import logging

from cogs.economy._common import make_embed, money, pay_out
from cogs.economy.games._blackjack import BlackjackView
from cogs.economy.games._quick_games import QuickGameView
from cogs.economy.games._slots import SlotsView
from cogs.economy.games._mines import MinesView
from cogs.economy.games._roulette import RouletteView
from cogs.economy.games._crash import CrashView
from cogs.economy.games._baccarat import BaccaratView
from cogs.economy.games._streak_views import StreakDecisionView
from cogs.economy.games._streaks import (
    begin_streak_round,
    cancel_streak_round,
    create_streak,
    get_streak,
    lose_streak,
    record_streak_win,
)
from cogs.economy.games._stats import record_arcade_round
from cogs.economy.games._controls import (
    game_is_enabled,
    get_arcade_config,
    get_game_maximum_payout,
)


log = logging.getLogger(__name__)


GAME_NAMES = {
    "blackjack": "🃏 ONYX BLACKJACK",
    "slots": "🎰 ONYX SLOTS",
    "dice": "🎲 ONYX DICE",
    "betflip": "🪙 ONYX BETFLIP",
    "mines": "💣 ONYX MINES",
    "roulette": "🎡 ONYX ROULETTE",
    "crash": "🚀 ONYX CRASH",
    "baccarat": "🃏 ONYX BACCARAT",
    "higher_lower": "🃏 ONYX HIGHER OR LOWER",
}


def format_arcade_xp_result(xp_result):
    """Format an arcade XP award for the game-result embed."""

    if not isinstance(xp_result, dict):
        return ""

    if not xp_result.get("awarded"):
        return ""

    from cogs.leveling.levels import progress_bar

    amount = int(xp_result.get("amount", 0))
    current_xp = int(xp_result.get("current_xp", 0))
    required_xp = int(xp_result.get("required_xp", 0))
    rank_text = xp_result.get("rank_text", "Level")

    if xp_result.get("at_cap"):
        progress_text = "**MAX LEVEL REACHED**"
    else:
        bar = progress_bar(current_xp, required_xp)
        progress_text = (
            f"`{bar}`\n"
            f"**{current_xp:,} / {required_xp:,} XP**"
        )

    level_message = ""

    gained_levels = int(xp_result.get("gained_levels", 0))
    if gained_levels > 0:
        level_message = (
            f"\n🎉 **Level Up!** You gained "
            f"**{gained_levels}** level"
            f"{'s' if gained_levels != 1 else ''}!"
        )

    return (
        "\n\n━━━━━━━━━━━━━━━━━━━━\n"
        "✨ **GLOBAL XP EARNED**\n"
        f"**+{amount:,} XP**\n"
        f"🏆 {rank_text}\n"
        f"{progress_text}"
        f"{level_message}"
    )


async def edit_game_message(interaction, **kwargs):
    """Edit a game message and safely attach newly generated files.

    discord.py interaction edit methods accept attachments=, not file=.
    Convert a single newly generated file into the attachments list.
    """

    image_file = kwargs.pop("file", None)

    if image_file is not None:
        attachments = list(kwargs.pop("attachments", []) or [])
        attachments.append(image_file)
        kwargs["attachments"] = attachments

    if interaction.response.is_done():
        return await interaction.edit_original_response(**kwargs)

    return await interaction.response.edit_message(**kwargs)


def game_result_embed(game_view, game, result_text):
    """Build the final result embed."""

    if game == "blackjack":
        return game_view.display(
            reveal=True,
            result=result_text,
        )

    if game == "higher_lower":
        return game_view.current_embed(
            result=result_text,
        )

    return make_embed(
        GAME_NAMES.get(game, "ONYX ARCADE"),
        result_text,
    )


def game_result_file(game_view, game, result_text):
    """Attach the generated game artwork to the result message."""

    if game == "blackjack":
        return {
            "file": game_view.table_file(
                reveal=True,
                result=result_text,
            ),
            "attachments": [],
        }

    if game == "higher_lower":
        return {
            "file": game_view.table_file(
                result=result_text,
            ),
            "attachments": [],
        }

    return {}


def blackjack_display_files(game_view, reveal=False, result=""):
    """Build attachment arguments for a Blackjack message."""

    if game_view is None:
        return {}

    if getattr(game_view, "game", None) != "blackjack":
        return {}

    return {
        "file": game_view.table_file(
            reveal=reveal,
            result=result,
        ),
        "attachments": [],
    }


class ArcadeManager:
    def __init__(self, bot):
        self.bot = bot

    async def record_stats(self, game_view, outcome, payout=0):
        """Record a settled game, award XP, and update achievements."""

        try:
            recorded = await record_arcade_round(
                self.bot.db.pool,
                reference=game_view.reference,
                user_id=game_view.user_id,
                game=game_view.game,
                wager=game_view.bet,
                outcome=outcome,
                payout=payout,
            )
        except Exception:
            log.exception("Could not record ONYX arcade round.")
            return False

        # Never award XP twice for an already-recorded game.
        if not recorded:
            return None

        try:
            from daily_challenge_tracking import (
                record_daily_arcade_result,
            )

            await record_daily_arcade_result(
                self.bot,
                game_view.user_id,
                outcome,
            )

        except Exception:
            log.exception(
                "Could not record Daily Challenge arcade progress."
            )

        xp_result = None

        try:
            levels = self.bot.get_cog("Levels")
            xp_rewards = self.bot.get_cog("XPRewards")

            if levels is not None and xp_rewards is not None:
                settings = await levels.get_leveling_settings()

                if settings.get("arcade_enabled", True):
                    outcome_key = {
                        "win": "arcade_win_xp",
                        "loss": "arcade_loss_xp",
                        "push": "arcade_push_xp",
                    }.get(
                        str(outcome).casefold(),
                        "arcade_loss_xp",
                    )

                    base_xp = int(settings.get(outcome_key, 0))

                    if base_xp > 0:
                        xp_result = await xp_rewards.award_activity(
                            user_id=game_view.user_id,
                            reward_key="arcade",
                            base_amount=base_xp,
                            event_key=(
                                f"arcade:{game_view.reference}:{outcome}"
                            ),
                        )

        except Exception:
            log.exception("Could not award ONYX arcade XP.")

        try:
            from cogs.achievements.arcade_bridge import (
                record_arcade_result,
            )

            await record_arcade_result(
                self.bot,
                user_id=game_view.user_id,
                game=game_view.game,
                wager=game_view.bet,
                outcome=outcome,
                payout=payout,
                reference=game_view.reference,
            )

        except Exception:
            log.exception(
                "Could not update ONYX arcade achievement progress."
            )

        return xp_result

    async def result_handler(
        self,
        interaction,
        game_view,
        outcome,
        payout,
        result_text,
    ):
        user_id = int(game_view.user_id)

        display_name = (
            getattr(interaction.user, "global_name", None)
            or interaction.user.name
        )
        username = interaction.user.name

        game = str(game_view.game).casefold()
        streak_id = getattr(game_view, "streak_id", None)
        payout = max(0, int(payout))

        # Apply global and per-game payout ceilings before recording
        # a normal result or opening a new streak.
        if outcome != "push" and not streak_id and payout > 0:
            arcade_config = await get_arcade_config(self.bot)
            game_limit = await get_game_maximum_payout(self.bot, game)
            payout_limit = min(
                int(arcade_config["maximum_payout"]),
                int(game_limit),
            )

            if payout > payout_limit:
                original_payout = payout
                payout = payout_limit
                result_text += (
                    f"\n\n⚠️ **Payout limit applied:** "
                    f"{money(original_payout)} was limited to "
                    f"{money(payout)} by the current arcade settings."
                )

        # Higher or Lower is deliberately a non-streak game.
        # Settle its Credits directly and record the result through the
        # normal XP/achievement/statistics pipeline. Never create,
        # advance, cash out, or lose a streak from this game.
        if game == "higher_lower":
            settlement_source = {
                "win": "higher_lower_payout",
                "push": "higher_lower_push",
            }.get(outcome)

            if settlement_source:
                paid = await pay_out(
                    self.bot,
                    user_id,
                    payout,
                    settlement_source,
                    game_view.reference,
                    display_name=display_name,
                    username=username,
                )

                if paid and paid.get("ok"):
                    actual_payout = int(
                        paid.get("paid_amount", payout)
                    )

                    if paid.get("capped"):
                        result_text += (
                            "\n\n⚠️ **Payout limit applied:** "
                            f"Your return was capped at "
                            f"{money(actual_payout)}."
                        )

                    xp_result = await self.record_stats(
                        game_view,
                        outcome,
                        actual_payout,
                    )
                    result_text += format_arcade_xp_result(xp_result)

                else:
                    result_text += (
                        "\n\n⚠️ Your Credits payout could not be "
                        "processed. Please contact an ONYX administrator."
                    )

            else:
                xp_result = await self.record_stats(
                    game_view,
                    outcome,
                    0,
                )
                result_text += format_arcade_xp_result(xp_result)

            return await edit_game_message(
                interaction,
                embed=game_result_embed(
                    game_view, game, result_text
                ),
                **game_result_file(
                    game_view, game, result_text
                ),
                view=None,
            )

        blackjack_settlement = (
            getattr(game_view, "settlement", None)
            if game == "blackjack"
            else None
        )

        # Pay wallet-funded split and double-down returns separately
        # from the original streak pot.
        if streak_id and blackjack_settlement:
            wallet_return = int(
                blackjack_settlement.get("wallet_return", 0)
            )

            if wallet_return > 0:
                wallet_paid = await pay_out(
                    self.bot,
                    user_id,
                    wallet_return,
                    "blackjack_streak_sidehand_payout",
                    f"{game_view.reference}:wallet-sidehands",
                    display_name=display_name,
                    username=username,
                )

                if not wallet_paid or not wallet_paid.get("ok"):
                    result_text += (
                        "\n\n⚠️ Wallet-funded hand returns need "
                        "administrator review."
                    )

        # A push leaves a continued streak pot unchanged.
        if outcome == "push":
            if streak_id:
                await cancel_streak_round(
                    self.bot,
                    user_id,
                    streak_id,
                )

                xp_result = await self.record_stats(
                    game_view,
                    "push",
                    int(game_view.bet),
                )

                result_text += format_arcade_xp_result(xp_result)

                streak = await get_streak(self.bot, user_id)

                if streak:
                    return await self.show_decision(
                        interaction,
                        streak,
                        game,
                        prefix=(
                            f"{result_text}\n\n"
                            "Your streak pot is unchanged."
                        ),
                        game_view=game_view,
                    )

                result_text += (
                    "\n\n⚠️ Your streak could not be recovered. "
                    "Please contact an ONYX administrator."
                )

                return await edit_game_message(
                    interaction,
                    embed=game_result_embed(
                        game_view, game, result_text
                    ),
                    **game_result_file(
                        game_view, game, result_text
                    ),
                    view=None,
                )

            paid = await pay_out(
                self.bot,
                user_id,
                int(payout),
                f"{game}_push",
                game_view.reference,
                display_name=display_name,
                username=username,
            )

            if paid.get("ok"):
                xp_result = await self.record_stats(
                    game_view,
                    "push",
                    int(payout),
                )
                result_text += format_arcade_xp_result(xp_result)
            else:
                result_text += (
                    "\n\n⚠️ The wager return could not be processed. "
                    "Please contact an ONYX administrator."
                )

            return await edit_game_message(
                interaction,
                embed=game_result_embed(
                    game_view, game, result_text
                ),
                **game_result_file(
                    game_view, game, result_text
                ),
                view=None,
            )

        # A regular Blackjack round can be a net loss while one split
        # hand still returns Credits.
        if outcome == "loss" and not streak_id and blackjack_settlement:
            partial_return = int(payout)

            if partial_return > 0:
                partial_paid = await pay_out(
                    self.bot,
                    user_id,
                    partial_return,
                    "blackjack_partial_hand_returns",
                    f"{game_view.reference}:partial-returns",
                    display_name=display_name,
                    username=username,
                )

                if not partial_paid or not partial_paid.get("ok"):
                    result_text += (
                        "\n\n⚠️ Some winning hand returns need "
                        "administrator review."
                    )

        # A loss ends a continued streak.
        if outcome == "loss":
            if streak_id:
                lost = await lose_streak(
                    self.bot,
                    user_id,
                    streak_id,
                )

                if lost.get("ok"):
                    result_text += (
                        "\n\n🔥 **Your streak has ended.**\n"
                        f"You lost the entire "
                        f"**{money(lost['lost_amount'])}** streak pot."
                    )
                else:
                    result_text += (
                        "\n\n⚠️ Streak settlement needs "
                        "administrator review."
                    )

            xp_result = await self.record_stats(
                game_view,
                "loss",
                0,
            )
            result_text += format_arcade_xp_result(xp_result)

            return await edit_game_message(
                interaction,
                embed=game_result_embed(
                    game_view, game, result_text
                ),
                **game_result_file(
                    game_view, game, result_text
                ),
                view=None,
            )

        # A continued streak win multiplies the entire current pot.
        if streak_id:
            updated = await record_streak_win(
                self.bot,
                user_id,
                streak_id,
            )

            if not updated.get("ok"):
                await cancel_streak_round(
                    self.bot,
                    user_id,
                    streak_id,
                )

                streak = await get_streak(self.bot, user_id)

                if streak:
                    return await self.show_decision(
                        interaction,
                        streak,
                        game,
                        prefix=(
                            f"{result_text}\n\n"
                            "⚠️ Your current streak pot has been preserved. "
                            "The next payout exceeds a configured arcade "
                            "limit, so you must cash out."
                        ),
                        game_view=game_view,
                    )

                result_text += (
                    "\n\n⚠️ The streak could not be advanced. "
                    "Please contact an ONYX administrator."
                )

                return await edit_game_message(
                    interaction,
                    embed=game_result_embed(
                        game_view, game, result_text
                    ),
                    **game_result_file(
                        game_view, game, result_text
                    ),
                    view=None,
                )

            streak = updated["streak"]

            xp_result = await self.record_stats(
                game_view,
                "win",
                0,
            )
            result_text += format_arcade_xp_result(xp_result)

            return await self.show_decision(
                interaction,
                streak,
                game,
                prefix=(
                    f"{result_text}\n\n"
                    f"🔥 Streak multiplier: "
                    f"**{updated['multiplier_used']}x**\n"
                    f"New streak pot: **{money(updated['new_pot'])}**"
                ),
                game_view=game_view,
            )

        # First win: hold the winnings in a new optional streak.
        created = await create_streak(
            self.bot,
            user_id,
            int(payout),
            game,
            reference=game_view.reference,
        )

        if not created.get("ok"):
            paid = await pay_out(
                self.bot,
                user_id,
                int(payout),
                f"{game}_payout",
                game_view.reference,
                display_name=display_name,
                username=username,
            )

            if paid.get("ok"):
                xp_result = await self.record_stats(
                    game_view,
                    "win",
                    int(payout),
                )
                result_text += format_arcade_xp_result(xp_result)
                result_text += (
                    "\n\nYour winnings have been added to your wallet. "
                    "A streak could not be opened."
                )
            else:
                result_text += (
                    "\n\n⚠️ Your winnings need administrator review."
                )

            return await edit_game_message(
                interaction,
                embed=game_result_embed(
                    game_view, game, result_text
                ),
                **game_result_file(
                    game_view, game, result_text
                ),
                view=None,
            )

        xp_result = await self.record_stats(
            game_view,
            "win",
            int(payout),
        )
        result_text += format_arcade_xp_result(xp_result)

        return await self.show_decision(
            interaction,
            created["streak"],
            game,
            prefix=result_text,
            game_view=game_view,
        )

    async def show_decision(
        self,
        interaction,
        streak,
        previous_game=None,
        prefix="",
        game_view=None,
    ):
        view = StreakDecisionView(
            bot=self.bot,
            user_id=interaction.user.id,
            streak=streak,
            launch_game=self.launch_streak_game,
        )

        decision_embed = await view.decision_embed()

        if (
            game_view is not None
            and getattr(game_view, "game", None) == "blackjack"
            and callable(getattr(game_view, "display", None))
        ):
            embed = game_view.display(
                reveal=True,
                result=prefix or "Blackjack round complete.",
            )

            embed.add_field(
                name="🔥 STREAK OPTIONS",
                value=(
                    decision_embed.description
                    or "Choose your next action."
                ),
                inline=False,
            )
        else:
            embed = decision_embed

            if prefix:
                embed.description = (
                    f"{prefix}\n\n"
                    "━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"{embed.description}"
                )

        return await edit_game_message(
            interaction,
            embed=embed,
            view=view,
            **blackjack_display_files(
                game_view,
                reveal=True,
                result=prefix or "Blackjack round complete.",
            ),
        )

    async def launch_streak_game(self, interaction, game):
        game = str(game).casefold()

        if game not in GAME_NAMES:
            raise ValueError("Unsupported ONYX arcade game.")

        if not await game_is_enabled(self.bot, game):
            return await interaction.response.send_message(
                f"ONYX {game.title()} is currently disabled.",
                ephemeral=True,
            )

        started = await begin_streak_round(
            self.bot,
            interaction.user.id,
            game,
        )

        if not started.get("ok"):
            return await interaction.response.send_message(
                started.get(
                    "error",
                    "Unable to continue this streak.",
                ),
                ephemeral=True,
            )

        wager = int(started["wager"])
        streak_id = started["streak_id"]
        reference = f"{streak_id}:{uuid.uuid4().hex}"

        try:
            if game == "blackjack":
                player = [
                    BlackjackView.draw(),
                    BlackjackView.draw(),
                ]
                dealer = [
                    BlackjackView.draw(),
                    BlackjackView.draw(),
                ]

                view = BlackjackView(
                    self.bot,
                    interaction.user.id,
                    wager,
                    reference,
                    player,
                    dealer,
                    result_handler=self.result_handler,
                    streak_id=streak_id,
                )

                await view.load_rules()
                player_total = view.total(player)
                dealer_showing_ace = dealer[0][0] == "A"

                player_natural_ready = (
                    player_total == 21
                    and (
                        view.dealer_checked
                        or not dealer_showing_ace
                    )
                )

                if player_natural_ready:
                    view.finished = True
                    view.disable_controls()

                    if view.dealer_blackjack:
                        await self.result_handler(
                            interaction,
                            view,
                            "push",
                            wager,
                            (
                                "🤝 Both you and the dealer have blackjack. "
                                "Your streak pot is unchanged."
                            ),
                        )
                        return

                    await self.result_handler(
                        interaction,
                        view,
                        "win",
                        int(wager * view.rules["natural_blackjack_return"]),
                        "🌟 **Natural Blackjack!** You won this streak round.",
                    )
                    return

                if view.dealer_checked and view.dealer_blackjack:
                    view.finished = True
                    view.disable_controls()

                    await self.result_handler(
                        interaction,
                        view,
                        "loss",
                        0,
                        "Dealer has blackjack. You lost this streak round.",
                    )
                    return

                return await edit_game_message(
                    interaction,
                    embed=view.display(),
                    view=view,
                    file=view.table_file(),
                    attachments=[],
                )

            if game == "slots":
                view = SlotsView(
                    self.bot,
                    interaction.user.id,
                    wager,
                    reference,
                    result_handler=self.result_handler,
                    streak_id=streak_id,
                )

                return await edit_game_message(
                    interaction,
                    embed=view.slot_embed(
                        ["❔", "❔", "❔"],
                        "Press Spin to risk your streak pot.",
                    ),
                    view=view,
                )

            if game == "mines":
                view = MinesView(
                    self.bot,
                    interaction.user.id,
                    wager,
                    reference,
                    result_handler=self.result_handler,
                    streak_id=streak_id,
                )

                return await edit_game_message(
                    interaction,
                    embed=view.current_embed(
                        "🔥 Streak round! Your entire streak pot is at risk."
                    ),
                    view=view,
                )

            if game == "roulette":
                view = RouletteView(
                    self.bot,
                    interaction.user.id,
                    wager,
                    reference,
                    result_handler=self.result_handler,
                    streak_id=streak_id,
                )

                return await edit_game_message(
                    interaction,
                    embed=view.current_embed(
                        "🔥 Streak round! Your entire streak pot is at risk."
                    ),
                    view=view,
                )

            if game == "baccarat":
                view = BaccaratView(
                    self.bot,
                    interaction.user.id,
                    wager,
                    reference,
                    result_handler=self.result_handler,
                    streak_id=streak_id,
                )

                return await edit_game_message(
                    interaction,
                    embed=view.current_embed(
                        "🔥 Streak round! Your entire streak pot is at risk."
                    ),
                    view=view,
                )

            if game == "crash":
                view = CrashView(
                    self.bot,
                    interaction.user,
                    wager,
                    reference,
                    result_handler=self.result_handler,
                    streak_id=streak_id,
                )

                await edit_game_message(
                    interaction,
                    embed=view.current_embed(
                        "🔥 Streak round! Your entire streak pot is at risk. "
                        "Cash out before the multiplier crashes."
                    ),
                    view=view,
                )

                message = await interaction.original_response()
                view.start(message)
                return

            view = QuickGameView(
                self.bot,
                interaction.user.id,
                wager,
                game,
                reference,
                result_handler=self.result_handler,
                streak_id=streak_id,
            )

            if game == "dice":
                description = (
                    f"**Streak Pot at Risk:** {money(wager)}\n\n"
                    "Choose Low (1–3) or High (4–6)."
                )
            else:
                description = (
                    f"**Streak Pot at Risk:** {money(wager)}\n\n"
                    "Choose Heads or Tails."
                )

            return await edit_game_message(
                interaction,
                embed=make_embed(
                    GAME_NAMES[game],
                    description,
                ),
                view=view,
            )

        except Exception:
            await cancel_streak_round(
                self.bot,
                interaction.user.id,
                streak_id,
            )
            raise

    async def get_player_streak(self, user_id):
        return await get_streak(self.bot, user_id)
