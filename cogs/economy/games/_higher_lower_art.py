
"""ONYX Higher or Lower casino table artwork."""

from io import BytesIO

import discord
from PIL import Image, ImageDraw

from cogs.economy.games._blackjack_art import (
    WIDTH,
    HEIGHT,
    WHITE,
    GOLD,
    GOLD_LIGHT,
    TEAL,
    create_background,
    draw_card,
    centered,
    load_font,
)


FONT_BRAND = load_font(29, True)
FONT_TITLE = load_font(38, True)
FONT_LABEL = load_font(23, True)
FONT_SMALL = load_font(18, True)
FONT_VALUE = load_font(27, True)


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
):
    """Render the ONYX Higher or Lower casino table."""

    image = create_background()
    draw = ImageDraw.Draw(image)

    # ONYX CASINO HEADER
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

    # CARD AREA
    draw.text(
        (180, 220),
        "PREVIOUS",
        font=FONT_LABEL,
        fill=WHITE,
    )

    draw.text(
        (650, 220),
        "NEXT CARD",
        font=FONT_LABEL,
        fill=WHITE,
    )

    if previous_card is not None:
        draw_card(
            draw,
            205,
            265,
            previous_card,
            scale=1.35,
        )
    else:
        draw_card(
            draw,
            205,
            265,
            current_card,
            scale=1.35,
        )

    if next_card is not None:
        draw_card(
            draw,
            650,
            265,
            next_card,
            scale=1.35,
        )
    else:
        draw_card(
            draw,
            650,
            265,
            ("ONYX", 0, "♠"),
            scale=1.35,
            hidden=True,
        )

    centered(
        draw,
        WIDTH // 2,
        330,
        "VS",
        FONT_TITLE,
        GOLD_LIGHT,
    )

    # GAME STATUS PANEL
    draw.rounded_rectangle(
        (105, 515, 895, 720),
        radius=22,
        fill=(8, 69, 47),
        outline=GOLD,
        width=3,
    )

    draw.text(
        (135, 540),
        "MULTIPLIER",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (135, 570),
        f"{float(multiplier):.2f}x",
        font=FONT_VALUE,
        fill=WHITE,
    )

    draw.text(
        (390, 540),
        "POTENTIAL RETURN",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (390, 570),
        f"{int(potential):,} Credits",
        font=FONT_VALUE,
        fill=WHITE,
    )

    draw.text(
        (680, 540),
        "PROFIT",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (680, 570),
        f"{int(profit):,}",
        font=FONT_VALUE,
        fill=WHITE,
    )

    # LIVE ODDS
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

    if result:
        centered(
            draw,
            WIDTH // 2,
            795,
            result[:90],
            FONT_SMALL,
            GOLD_LIGHT,
        )

    centered(
        draw,
        WIDTH // 2,
        835,
        "ONYX CASINO  •  HIGHER OR LOWER",
        FONT_SMALL,
        (225, 238, 220),
    )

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
