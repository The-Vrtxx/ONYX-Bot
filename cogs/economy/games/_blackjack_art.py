
"""ONYX Blackjack — premium casino table artwork."""

from io import BytesIO
import random

import discord
from PIL import Image, ImageDraw, ImageFont, ImageFilter


WIDTH = 1200
HEIGHT = 800

# ONYX casino palette
BACKGROUND = (5, 12, 19)
RAIL_DARK = (12, 17, 23)
RAIL_LIGHT = (37, 49, 54)
RAIL_EDGE = (0, 190, 173)

FELT_DARK = (8, 67, 49)
FELT_LIGHT = (13, 91, 63)
FELT_LINE = (75, 137, 105)

TEAL = (0, 224, 197)
WHITE = (246, 248, 246)
MUTED = (177, 199, 188)
RED = (205, 49, 62)

CARD_WHITE = (253, 253, 249)
CARD_BORDER = (221, 226, 219)
CARD_BLACK = (24, 34, 38)


def load_font(size, bold=False):
    paths = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]
    )

    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue

    return ImageFont.load_default()


FONT_TINY = load_font(17)
FONT_SMALL = load_font(22)
FONT_MEDIUM = load_font(28, True)
FONT_HEADER = load_font(37, True)
FONT_CARD = load_font(42, True)
FONT_SUIT = load_font(49)


def rounded(draw, box, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(
        box,
        radius=radius,
        fill=fill,
        outline=outline,
        width=width,
    )


def centered_text(draw, center_x, y, text, font, fill):
    box = draw.textbbox((0, 0), text, font=font)
    text_width = box[2] - box[0]

    draw.text(
        (center_x - text_width / 2, y),
        text,
        font=font,
        fill=fill,
    )


def draw_background():
    image = Image.new(
        "RGB",
        (WIDTH, HEIGHT),
        BACKGROUND,
    )

    draw = ImageDraw.Draw(image)

    # Outer leather table rail.
    draw.ellipse(
        (15, 25, WIDTH - 15, HEIGHT - 5),
        fill=RAIL_DARK,
        outline=RAIL_EDGE,
        width=5,
    )

    draw.ellipse(
        (29, 39, WIDTH - 29, HEIGHT - 19),
        outline=RAIL_LIGHT,
        width=15,
    )

    draw.ellipse(
        (48, 58, WIDTH - 48, HEIGHT - 38),
        fill=FELT_DARK,
        outline=(3, 42, 34),
        width=4,
    )

    # Subtle felt texture.
    texture = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    texture_draw = ImageDraw.Draw(texture)

    rng = random.Random(42)

    for _ in range(9500):
        x = rng.randint(55, WIDTH - 55)
        y = rng.randint(65, HEIGHT - 55)

        shade = rng.choice([
            (110, 155, 125, 9),
            (0, 0, 0, 10),
            (75, 125, 95, 8),
        ])

        texture_draw.point(
            (x, y),
            fill=shade,
        )

    image = Image.alpha_composite(
        image.convert("RGBA"),
        texture,
    ).convert("RGB")

    # Fine inner teal stitching.
    draw = ImageDraw.Draw(image)

    draw.ellipse(
        (61, 71, WIDTH - 61, HEIGHT - 51),
        outline=(27, 105, 79),
        width=2,
    )

    return image


def draw_table_branding(draw, wager, streak):
    """Draw subtle branding on the table rail and felt."""

    # Small header on upper rail.
    draw.text(
        (91, 75),
        "ONYX",
        font=FONT_HEADER,
        fill=TEAL,
    )

    draw.text(
        (220, 84),
        "BLACKJACK",
        font=FONT_MEDIUM,
        fill=WHITE,
    )

    # Bet indicator on the right.
    bet_text = f"{int(wager):,} CREDITS"

    rounded(
        draw,
        (WIDTH - 340, 73, WIDTH - 83, 122),
        19,
        (13, 30, 30),
        outline=(35, 116, 98),
        width=2,
    )

    draw.text(
        (WIDTH - 318, 87),
        "BET",
        font=FONT_TINY,
        fill=MUTED,
    )

    bet_box = draw.textbbox(
        (0, 0),
        bet_text,
        font=FONT_SMALL,
    )

    bet_width = bet_box[2] - bet_box[0]

    draw.text(
        (WIDTH - 104 - bet_width, 85),
        bet_text,
        font=FONT_SMALL,
        fill=TEAL,
    )

    # Subtle center branding.
    centered_text(
        draw,
        WIDTH // 2,
        405,
        "ONYX",
        load_font(86, True),
        (19, 94, 68),
    )

    centered_text(
        draw,
        WIDTH // 2,
        484,
        "CASINO",
        load_font(25, True),
        (28, 108, 77),
    )

    if streak:
        centered_text(
            draw,
            WIDTH // 2,
            545,
            "STREAK TABLE",
            FONT_TINY,
            (37, 135, 100),
        )


def draw_card(draw, x, y, card=None, hidden=False, scale=1.0):
    width = int(140 * scale)
    height = int(190 * scale)

    radius = max(8, int(12 * scale))

    # Card shadow.
    rounded(
        draw,
        (
            x + 6,
            y + 8,
            x + width + 6,
            y + height + 8,
        ),
        radius,
        (2, 7, 6),
    )

    if hidden:
        rounded(
            draw,
            (x, y, x + width, y + height),
            radius,
            (13, 39, 47),
            outline=TEAL,
            width=3,
        )

        rounded(
            draw,
            (
                x + 10,
                y + 10,
                x + width - 10,
                y + height - 10,
            ),
            max(5, radius - 4),
            (16, 54, 53),
            outline=(46, 123, 105),
            width=2,
        )

        centered_text(
            draw,
            x + width // 2,
            y + height // 2 - 18,
            "ONYX",
            FONT_MEDIUM,
            TEAL,
        )

        return width, height

    rank, _value, suit = card

    color = (
        RED
        if suit in ("♥", "♦")
        else CARD_BLACK
    )

    rounded(
        draw,
        (x, y, x + width, y + height),
        radius,
        CARD_WHITE,
        outline=CARD_BORDER,
        width=2,
    )

    # Upper-left corner.
    draw.text(
        (x + 12 * scale, y + 5 * scale),
        str(rank),
        font=FONT_CARD,
        fill=color,
    )

    draw.text(
        (x + 12 * scale, y + 48 * scale),
        suit,
        font=FONT_SUIT,
        fill=color,
    )

    # Center suit.
    suit_box = draw.textbbox(
        (0, 0),
        suit,
        font=FONT_SUIT,
    )

    suit_width = suit_box[2] - suit_box[0]
    suit_height = suit_box[3] - suit_box[1]

    draw.text(
        (
            x + (width - suit_width) / 2,
            y + (height - suit_height) / 2 - 2,
        ),
        suit,
        font=FONT_SUIT,
        fill=color,
    )

    # Lower-right corner.
    rank_box = draw.textbbox(
        (0, 0),
        str(rank),
        font=FONT_CARD,
    )

    rank_width = rank_box[2] - rank_box[0]

    draw.text(
        (
            x + width - rank_width - 12 * scale,
            y + height - 52 * scale,
        ),
        str(rank),
        font=FONT_CARD,
        fill=color,
    )

    return width, height


def draw_card_row(
    draw,
    cards,
    x,
    y,
    max_width,
    scale=1.0,
    hide_second=False,
):
    card_width = int(140 * scale)
    gap = int(15 * scale)

    max_cards = max(
        1,
        int((max_width + gap) // (card_width + gap)),
    )

    for index, card in enumerate(cards[:max_cards]):
        draw_card(
            draw,
            x + index * (card_width + gap),
            y,
            card=card,
            hidden=hide_second and index == 1,
            scale=scale,
        )

    if len(cards) > max_cards:
        draw.text(
            (
                x + max_width - 45,
                y + 10,
            ),
            f"+{len(cards) - max_cards}",
            font=FONT_SMALL,
            fill=MUTED,
        )


def draw_section_label(draw, x, y, text, color=WHITE):
    draw.text(
        (x, y),
        text,
        font=FONT_MEDIUM,
        fill=color,
    )


def draw_dealer(draw, dealer, reveal):
    """Draw dealer cards at the upper part of the felt."""

    draw_section_label(
        draw,
        105,
        145,
        "DEALER",
    )

    if reveal:
        dealer_total = sum(card[1] for card in dealer)

        aces = sum(
            1 for card in dealer if card[0] == "A"
        )

        while dealer_total > 21 and aces:
            dealer_total -= 10
            aces -= 1

        total_text = str(dealer_total)
    else:
        total_text = "?"

    draw.text(
        (WIDTH - 145, 149),
        total_text,
        font=FONT_HEADER,
        fill=TEAL,
    )

    draw_card_row(
        draw,
        dealer[:8],
        x=105,
        y=190,
        max_width=WIDTH - 210,
        scale=1.0,
        hide_second=not reveal,
    )


def draw_player_hands(draw, hands, active_hand, result):
    """Draw player hands in individual felt betting positions."""

    count = max(1, len(hands))

    if count == 1:
        positions = [(WIDTH // 2, 525)]
        panel_width = 760
        panel_height = 215
    elif count == 2:
        positions = [
            (320, 535),
            (880, 535),
        ]
        panel_width = 510
        panel_height = 205
    else:
        positions = [
            (320, 465),
            (880, 465),
            (320, 650),
            (880, 650),
        ]
        panel_width = 510
        panel_height = 165

    for index, hand in enumerate(hands[:4]):
        center_x, y = positions[index]

        active = (
            index == active_hand
            and not hand.get("finished", False)
            and not result
        )

        left = center_x - panel_width // 2
        right = center_x + panel_width // 2

        # Soft translucent betting position.
        fill = (
            (7, 43, 36)
            if active
            else (7, 53, 40)
        )

        outline = (
            TEAL
            if active
            else (44, 116, 82)
        )

        rounded(
            draw,
            (
                left,
                y,
                right,
                y + panel_height,
            ),
            24,
            fill,
            outline=outline,
            width=3 if active else 2,
        )

        label = (
            "PLAYER"
            if count == 1
            else f"HAND {index + 1}"
        )

        draw.text(
            (left + 19, y + 12),
            label,
            font=FONT_MEDIUM,
            fill=TEAL if active else WHITE,
        )

        total_text = str(hand.get("total", 0))

        total_box = draw.textbbox(
            (0, 0),
            total_text,
            font=FONT_HEADER,
        )

        total_width = total_box[2] - total_box[0]

        draw.text(
            (
                right - total_width - 20,
                y + 7,
            ),
            total_text,
            font=FONT_HEADER,
            fill=TEAL if active else WHITE,
        )

        cards = hand.get("cards", [])

        if count == 1:
            card_scale = 0.88
            card_y = y + 53
        elif count == 2:
            card_scale = 0.68
            card_y = y + 49
        else:
            card_scale = 0.55
            card_y = y + 43

        draw_card_row(
            draw,
            cards,
            x=left + 20,
            y=card_y,
            max_width=panel_width - 40,
            scale=card_scale,
        )

        status = hand.get("result")

        if status:
            status_text = str(status).upper()
            status_color = (
                TEAL
                if status in (
                    "Win",
                    "Natural Blackjack",
                    "Push",
                )
                else (225, 125, 132)
            )
        elif active:
            status_text = "YOUR TURN"
            status_color = TEAL
        elif hand.get("finished"):
            status_text = "COMPLETE"
            status_color = MUTED
        else:
            status_text = ""

            status_color = MUTED

        if status_text:
            draw.text(
                (
                    left + 20,
                    y + panel_height - 29,
                ),
                status_text,
                font=FONT_TINY,
                fill=status_color,
            )


def draw_footer(draw, streak):
    footer = (
        "ONYX CASINO  •  STREAK ROUND"
        if streak
        else "ONYX CASINO"
    )

    centered_text(
        draw,
        WIDTH // 2,
        HEIGHT - 39,
        footer,
        FONT_TINY,
        MUTED,
    )


def render_blackjack_table(
    dealer,
    hands,
    active_hand=0,
    reveal=False,
    wager=0,
    result="",
    streak=False,
):
    """Return a Discord File containing the ONYX casino table."""

    image = draw_background()
    draw = ImageDraw.Draw(image)

    draw_table_branding(
        draw,
        wager,
        streak,
    )

    draw_dealer(
        draw,
        dealer,
        reveal,
    )

    draw_player_hands(
        draw,
        hands,
        active_hand,
        result,
    )

    draw_footer(
        draw,
        streak,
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
        filename="onyx_blackjack.png",
    )
