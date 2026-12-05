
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
FONT_RESULT = load_font(25, True)


RESULT_STYLES = {
    "win": {
        "title": "YOU WIN!",
        "subtitle": "PAYOUT AWARDED",
        "fill": (10, 91, 55),
        "outline": (90, 220, 145),
        "text": (205, 255, 215),
    },
    "loss": {
        "title": "GAME OVER",
        "subtitle": "WAGER LOST",
        "fill": (105, 28, 35),
        "outline": (235, 95, 95),
        "text": (255, 210, 210),
    },
    "push": {
        "title": "PUSH",
        "subtitle": "WAGER RETURNED",
        "fill": (27, 66, 105),
        "outline": (105, 180, 245),
        "text": (215, 235, 255),
    },
    "cashout": {
        "title": "CASHED OUT",
        "subtitle": "WIN SECURED",
        "fill": (105, 75, 18),
        "outline": GOLD_LIGHT,
        "text": (255, 235, 175),
    },
}


def classify_result(result):
    """Identify the final outcome from the result text supplied by the game."""
    text = str(result or "").lower()

    if not text:
        return None

    if "cashed out" in text:
        return "cashout"

    if "tie!" in text or "push" in text:
        return "push"

    if "wrong guess" in text or "lost your wager" in text:
        return "loss"

    if (
        "completed the entire deck" in text
        or "completed the deck" in text
        or "deck cleared" in text
    ):
        return "win"

    return None


def draw_result_tile(draw, x, y, width, height, style):
    """Draw a distinct result panel in place of the mystery card."""
    draw.rounded_rectangle(
        (x, y, x + width, y + height),
        radius=15,
        fill=style["fill"],
        outline=style["outline"],
        width=4,
    )

    inset = 10

    draw.rounded_rectangle(
        (
            x + inset,
            y + inset,
            x + width - inset,
            y + height - inset,
        ),
        radius=10,
        outline=style["outline"],
        width=2,
    )

    centered(
        draw,
        x + width // 2,
        y + 70,
        style["title"],
        FONT_RESULT,
        style["text"],
    )

    centered(
        draw,
        x + width // 2,
        y + 116,
        style["subtitle"],
        FONT_SMALL,
        WHITE,
    )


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
    result_type = classify_result(result)
    result_style = RESULT_STYLES.get(result_type)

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
    # RESULT OR MILESTONE BANNER
    # ---------------------------------------------------------

    if result_style:
        draw.rounded_rectangle(
            (280, 177, 720, 211),
            radius=13,
            fill=result_style["fill"],
            outline=result_style["outline"],
            width=2,
        )

        centered(
            draw,
            WIDTH // 2,
            182,
            result_style["title"],
            FONT_SMALL,
            result_style["text"],
        )

    elif milestone:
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

    right_label = (
        "FINAL RESULT"
        if result_style
        else "MYSTERY"
    )

    labels = (
        (left_label, positions[0]),
        (middle_label, positions[1]),
        (right_label, positions[2]),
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

    # RIGHT: Mystery card during play, result panel after settlement.
    if result_style:
        draw_result_tile(
            draw,
            positions[2],
            card_y,
            card_width,
            card_height,
            result_style,
        )
    else:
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

    panel_outline = (
        result_style["outline"]
        if result_style
        else GOLD
    )

    draw.rounded_rectangle(
        (105, 515, 895, 720),
        radius=22,
        fill=(8, 69, 47),
        outline=panel_outline,
        width=3,
    )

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

    if result_style:
        risk_text = "GAME SETTLED"
    elif risk_level:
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

    if odds and not result_style:
        total = max(1, int(odds.get("total", 0)))

        higher = int(odds.get("higher", 0))
        lower = int(odds.get("lower", 0))
        equal = int(odds.get("equal", 0))

        odds_text = (
            f"HIGHER  {higher / total * 100:.1f}%"
            f"     LOWER  {lower / total * 100:.1f}%"
            f"     TIE  {equal / total * 100:.1f}%"
        )

    elif result_style:
        odds_text = result_style["subtitle"]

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
    # FOOTER
    # ---------------------------------------------------------

    footer_outline = (
        result_style["outline"]
        if result_style
        else (40, 153, 113)
    )

    draw.rounded_rectangle(
        (250, 805, 750, 846),
        radius=14,
        fill=(8, 69, 47),
        outline=footer_outline,
        width=2,
    )

    footer_text = (
        f"ONYX CASINO  •  {result_style['title']}"
        if result_style
        else "ONYX CASINO  •  HIGHER OR LOWER"
    )

    centered(
        draw,
        WIDTH // 2,
        815,
        footer_text,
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
