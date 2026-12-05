
"""ONYX Higher or Lower three-card casino table artwork."""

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
FONT_LABEL = load_font(18, True)
FONT_SMALL = load_font(17, True)
FONT_VALUE = load_font(25, True)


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
    """Render the ONYX three-card Higher or Lower casino table."""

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

    # THREE-CARD PROGRESSION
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
            210,
            label,
            FONT_LABEL,
            WHITE,
        )

    # LEFT: Previous card, or starting card before the first guess.
    left_card = previous_card or current_card

    draw_card(
        draw,
        positions[0],
        card_y,
        left_card,
        scale=card_scale,
    )

    # MIDDLE: Newly revealed current card.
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

    # RIGHT: Always a hidden ONYX card back during the game.
    draw_card(
        draw,
        positions[2],
        card_y,
        ("ONYX", 0, "♠"),
        scale=card_scale,
        hidden=True,
    )

    # STATUS PANEL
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

    # CLEAN FOOTER — no result text or overlapping lettering.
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
