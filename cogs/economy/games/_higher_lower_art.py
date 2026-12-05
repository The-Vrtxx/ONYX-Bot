
"""ONYX Higher or Lower premium casino table artwork."""

from io import BytesIO

import discord
from PIL import Image, ImageDraw

from cogs.economy.games._blackjack_art import (
    WIDTH,
    HEIGHT,
    WHITE,
    GOLD,
    GOLD_LIGHT,
    create_background,
    draw_card,
    centered,
    load_font,
)


FONT_BRAND = load_font(29, True)
FONT_TITLE = load_font(38, True)
FONT_LABEL = load_font(17, True)
FONT_SMALL = load_font(15, True)
FONT_VALUE = load_font(23, True)
FONT_HISTORY = load_font(17, True)


def render_higher_lower_table(
    current_card,
    wager=0,
    multiplier=1.0,
    potential=0,
    profit=0,
    odds=None,
    previous_card=None,
    next_card=None,
    result="",
    card_history=None,
    next_multiplier=None,
    next_potential=None,
    risk_level=None,
    milestone=None,
):
    """Render the ONYX three-card Higher or Lower casino table."""

    image = create_background()
    draw = ImageDraw.Draw(image)

    card_history = card_history or []

    # ---------------------------------------------------------
    # HEADER
    # ---------------------------------------------------------

    draw.text(
        (105, 25),
        "ONYX",
        font=FONT_BRAND,
        fill=WHITE,
    )

    draw.text(
        (205, 34),
        "CASINO",
        font=FONT_SMALL,
        fill=(225, 238, 220),
    )

    draw.rounded_rectangle(
        (690, 20, 895, 68),
        radius=16,
        fill=(8, 69, 47),
        outline=(40, 153, 113),
        width=2,
    )

    draw.text(
        (710, 33),
        f"BET  {int(wager):,}",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    centered(
        draw,
        WIDTH // 2,
        100,
        "HIGHER OR LOWER",
        FONT_TITLE,
        GOLD_LIGHT,
    )

    centered(
        draw,
        WIDTH // 2,
        151,
        "ACE LOW  •  KING HIGH",
        FONT_SMALL,
        WHITE,
    )

    # ---------------------------------------------------------
    # MILESTONE BANNER
    # ---------------------------------------------------------

    if milestone:
        draw.rounded_rectangle(
            (280, 177, 720, 211),
            radius=13,
            fill=(105, 75, 18),
            outline=GOLD_LIGHT,
            width=2,
        )

        centered(
            draw,
            WIDTH // 2,
            182,
            str(milestone).upper(),
            FONT_SMALL,
            WHITE,
        )

    # ---------------------------------------------------------
    # THREE-CARD PROGRESSION
    # ---------------------------------------------------------

    card_y = 250
    card_scale = 1.35
    card_width = int(116 * card_scale)
    card_height = int(162 * card_scale)

    positions = (
        105,
        422,
        739,
    )

    if previous_card is None:
        left_label = "CURRENT"
        middle_label = "NEXT"
    else:
        left_label = "PREVIOUS"
        middle_label = "CURRENT"

    labels = (
        (left_label, positions[0]),
        (middle_label, positions[1]),
        ("MYSTERY", positions[2]),
    )

    for label, x in labels:
        centered(
            draw,
            x + card_width // 2,
            220,
            label,
            FONT_LABEL,
            WHITE,
        )

    # LEFT: Previous card, or starting card.
    left_card = previous_card or current_card

    draw_card(
        draw,
        positions[0],
        card_y,
        left_card,
        scale=card_scale,
    )

    # MIDDLE: Revealed card after a guess.
    if previous_card is not None:
        draw_card(
            draw,
            positions[1],
            card_y,
            current_card,
            scale=card_scale,
        )
    else:
        draw.rounded_rectangle(
            (
                positions[1],
                card_y,
                positions[1] + card_width,
                card_y + card_height,
            ),
            radius=12,
            fill=(8, 69, 47),
            outline=(90, 164, 106),
            width=3,
        )

        centered(
            draw,
            positions[1] + card_width // 2,
            card_y + 90,
            "READY",
            FONT_SMALL,
            GOLD_LIGHT,
        )

    # RIGHT: Hidden mystery card.
    draw_card(
        draw,
        positions[2],
        card_y,
        ("ONYX", 0, "♠"),
        scale=card_scale,
        hidden=True,
    )

    # ---------------------------------------------------------
    # RECENT CARD HISTORY
    # ---------------------------------------------------------

    draw.text(
        (110, 480),
        "RECENT CARDS",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    if card_history:
        history_text = "   •   ".join(
            str(card) for card in card_history[-5:]
        )
    else:
        history_text = "Your revealed cards will appear here"

    draw.text(
        (270, 480),
        history_text,
        font=FONT_HISTORY,
        fill=WHITE,
    )

    # ---------------------------------------------------------
    # STATUS PANEL
    # ---------------------------------------------------------

    draw.rounded_rectangle(
        (105, 515, 895, 720),
        radius=22,
        fill=(8, 69, 47),
        outline=GOLD,
        width=3,
    )

    # Current multiplier
    draw.text(
        (130, 540),
        "MULTIPLIER",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (130, 570),
        f"{float(multiplier):.2f}x",
        font=FONT_VALUE,
        fill=WHITE,
    )

    # Current potential return
    draw.text(
        (330, 540),
        "CURRENT RETURN",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (330, 570),
        f"{int(potential):,}",
        font=FONT_VALUE,
        fill=WHITE,
    )

    # Next successful guess
    draw.text(
        (550, 540),
        "NEXT RETURN",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    next_return_value = (
        int(next_potential)
        if next_potential is not None
        else int(potential)
    )

    draw.text(
        (550, 570),
        f"{next_return_value:,}",
        font=FONT_VALUE,
        fill=WHITE,
    )

    # Current profit
    draw.text(
        (755, 540),
        "PROFIT",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (755, 570),
        f"{int(profit):,}",
        font=FONT_VALUE,
        fill=WHITE,
    )

    # Next multiplier and risk
    next_mult = (
        float(next_multiplier)
        if next_multiplier is not None
        else float(multiplier)
    )

    draw.text(
        (135, 635),
        f"NEXT MULTIPLIER: {next_mult:.2f}x",
        font=FONT_SMALL,
        fill=WHITE,
    )

    if risk_level:
        risk_text = f"RISK: {str(risk_level).upper()}"
    else:
        risk_text = "RISK: CALCULATED FROM REMAINING CARDS"

    draw.text(
        (550, 635),
        risk_text,
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    # ---------------------------------------------------------
    # LIVE ODDS
    # ---------------------------------------------------------

    if odds:
        total = max(1, int(odds.get("total", 0)))

        higher = int(odds.get("higher", 0))
        lower = int(odds.get("lower", 0))
        equal = int(odds.get("equal", 0))

        odds_text = (
            f"HIGHER  {higher / total * 100:.1f}%"
            f"     LOWER  {lower / total * 100:.1f}%"
            f"     TIE  {equal / total * 100:.1f}%"
        )
    else:
        odds_text = "Make your prediction."

    centered(
        draw,
        WIDTH // 2,
        755,
        odds_text,
        FONT_SMALL,
        WHITE,
    )

    # ---------------------------------------------------------
    # CLEAN FOOTER
    # ---------------------------------------------------------

    draw.rounded_rectangle(
        (250, 805, 750, 846),
        radius=14,
        fill=(8, 69, 47),
        outline=(40, 153, 113),
        width=2,
    )

    centered(
        draw,
        WIDTH // 2,
        815,
        "ONYX CASINO  •  HIGHER OR LOWER",
        FONT_SMALL,
        WHITE,
    )

    # ---------------------------------------------------------
    # EXPORT
    # ---------------------------------------------------------

    output = BytesIO()

    image.save(
        output,
        format="PNG",
        optimize=True,
    )

    output.seek(0)

    return discord.File(
        output,
        filename="onyx_higher_lower.png",
    )
