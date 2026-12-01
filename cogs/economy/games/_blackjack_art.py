
"""ONYX Casino — redesigned Blackjack table."""

from io import BytesIO
import random

import discord
from PIL import Image, ImageDraw, ImageFont, ImageFilter

WIDTH, HEIGHT = 1200, 760

GOLD = (224, 183, 91)
GOLD_LIGHT = (255, 225, 150)
GOLD_DARK = (115, 79, 35)
TEAL = (30, 218, 195)
WHITE = (250, 250, 240)
MUTED = (175, 195, 181)
RED = (195, 45, 55)
INK = (25, 29, 29)
FELT = (7, 66, 44)
FELT_LIGHT = (13, 88, 57)
CARD_WHITE = (255, 254, 246)


def load_font(size, bold=False):
    paths = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        ]
        if bold else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]
    )

    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass

    return ImageFont.load_default()


FONT_TINY = load_font(15, True)
FONT_SMALL = load_font(20, True)
FONT_MED = load_font(27, True)
FONT_TITLE = load_font(36, True)
FONT_TOTAL = load_font(34, True)


def measure(draw, text, font):
    box = draw.textbbox((0, 0), str(text), font=font)
    return box[2] - box[0]


def center_text(draw, x, y, text, font, color):
    draw.text(
        (x - measure(draw, text, font) / 2, y),
        str(text),
        font=font,
        fill=color,
    )


def rounded(draw, box, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(
        box,
        radius=radius,
        fill=fill,
        outline=outline,
        width=width,
    )


def make_background():
    image = Image.new("RGB", (WIDTH, HEIGHT))
    pixels = image.load()

    top = (5, 15, 17)
    bottom = (8, 28, 27)

    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        color = tuple(
            int(top[i] * (1 - t) + bottom[i] * t)
            for i in range(3)
        )

        for x in range(WIDTH):
            pixels[x, y] = color

    vignette = Image.new("L", (WIDTH, HEIGHT), 0)
    ImageDraw.Draw(vignette).ellipse(
        (20, 5, WIDTH - 20, HEIGHT - 5),
        fill=180,
    )
    vignette = vignette.filter(
        ImageFilter.GaussianBlur(65)
    )

    image = Image.composite(
        image,
        Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0)),
        Image.eval(vignette, lambda p: 255 - p),
    )

    draw = ImageDraw.Draw(image)

    # Outer table rail.
    rounded(
        draw,
        (18, 15, WIDTH - 18, HEIGHT - 15),
        235,
        (22, 27, 25),
        GOLD_DARK,
        9,
    )

    # Gold rail.
    rounded(
        draw,
        (34, 31, WIDTH - 34, HEIGHT - 31),
        220,
        (12, 45, 34),
        GOLD,
        3,
    )

    # Main felt surface.
    rounded(
        draw,
        (51, 48, WIDTH - 51, HEIGHT - 48),
        205,
        FELT,
        (47, 128, 83),
        5,
    )

    # Subtle felt texture.
    texture = Image.new(
        "RGBA",
        (WIDTH, HEIGHT),
        (0, 0, 0, 0),
    )
    td = ImageDraw.Draw(texture)
    rng = random.Random(2026)

    for _ in range(6000):
        td.point(
            (
                rng.randint(60, WIDTH - 60),
                rng.randint(60, HEIGHT - 60),
            ),
            fill=rng.choice([
                (190, 220, 180, 8),
                (0, 0, 0, 12),
                (80, 160, 105, 9),
            ]),
        )

    image = Image.alpha_composite(
        image.convert("RGBA"),
        texture,
    ).convert("RGB")

    draw = ImageDraw.Draw(image)

    rounded(
        draw,
        (66, 63, WIDTH - 66, HEIGHT - 63),
        190,
        None,
        (42, 112, 76),
        2,
    )

    return image


def draw_header(draw, wager, streak):
    draw.text(
        (100, 67),
        "ONYX",
        font=FONT_TITLE,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (209, 78),
        "CASINO",
        font=FONT_SMALL,
        fill=WHITE,
    )

    draw.line(
        (100, 112, 310, 112),
        fill=GOLD,
        width=2,
    )

    # Wager badge.
    rounded(
        draw,
        (WIDTH - 385, 65, WIDTH - 85, 120),
        23,
        (5, 43, 34),
        GOLD_DARK,
        2,
    )

    draw.text(
        (WIDTH - 360, 83),
        "BET",
        font=FONT_TINY,
        fill=GOLD,
    )

    draw.text(
        (WIDTH - 265, 80),
        f"{int(wager):,} CREDITS",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    # Casino rules banner.
    draw.polygon(
        [
            (0, 137),
            (WIDTH, 137),
            (WIDTH - 28, 180),
            (WIDTH, 223),
            (0, 223),
            (28, 180),
        ],
        fill=(10, 75, 48),
        outline=GOLD,
    )

    center_text(
        draw,
        WIDTH // 2,
        145,
        "BLACKJACK PAYS 3 TO 2",
        FONT_TITLE,
        GOLD_LIGHT,
    )

    center_text(
        draw,
        WIDTH // 2,
        188,
        "DEALER MUST STAND ON 17",
        FONT_SMALL,
        WHITE,
    )

    if streak:
        rounded(
            draw,
            (WIDTH // 2 - 105, 230, WIDTH // 2 + 105, 263),
            15,
            (5, 49, 42),
            TEAL,
            2,
        )

        center_text(
            draw,
            WIDTH // 2,
            237,
            "STREAK ROUND",
            FONT_TINY,
            TEAL,
        )


def draw_card(draw, x, y, card, scale=1.0, hidden=False):
    width = int(116 * scale)
    height = int(158 * scale)
    radius = max(7, int(10 * scale))

    # Card shadow.
    rounded(
        draw,
        (
            x + 5,
            y + 7,
            x + width + 5,
            y + height + 7,
        ),
        radius,
        (0, 0, 0),
    )

    if hidden:
        rounded(
            draw,
            (x, y, x + width, y + height),
            radius,
            (9, 49, 49),
            GOLD,
            3,
        )

        rounded(
            draw,
            (
                x + 8,
                y + 8,
                x + width - 8,
                y + height - 8,
            ),
            max(4, radius - 3),
            (12, 67, 54),
            TEAL,
            1,
        )

        center_text(
            draw,
            x + width // 2,
            y + height // 2 - 17,
            "ONYX",
            FONT_SMALL,
            GOLD_LIGHT,
        )

        center_text(
            draw,
            x + width // 2,
            y + height // 2 + 12,
            "◆",
            FONT_MED,
            TEAL,
        )

        return width, height

    rank, _value, suit = card
    color = RED if suit in ("♥", "♦") else INK

    rounded(
        draw,
        (x, y, x + width, y + height),
        radius,
        CARD_WHITE,
        (220, 216, 196),
        2,
    )

    rank_font = load_font(max(16, int(26 * scale)), True)
    suit_font = load_font(max(18, int(25 * scale)), True)

    draw.text(
        (x + 9 * scale, y + 5 * scale),
        str(rank),
        font=rank_font,
        fill=color,
    )

    draw.text(
        (x + 10 * scale, y + 31 * scale),
        suit,
        font=suit_font,
        fill=color,
    )

    center_suit_font = load_font(
        max(30, int(62 * scale)),
        True,
    )

    box = draw.textbbox(
        (0, 0),
        suit,
        font=center_suit_font,
    )

    suit_width = box[2] - box[0]
    suit_height = box[3] - box[1]

    draw.text(
        (
            x + (width - suit_width) / 2,
            y + (height - suit_height) / 2 - 5,
        ),
        suit,
        font=center_suit_font,
        fill=color,
    )

    draw.text(
        (
            x + width - 30 * scale,
            y + height - 39 * scale,
        ),
        str(rank),
        font=rank_font,
        fill=color,
    )

    draw.text(
        (
            x + width - 27 * scale,
            y + height - 20 * scale,
        ),
        suit,
        font=suit_font,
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
    card_width = int(116 * scale)
    gap = int(13 * scale)
    step = card_width + gap

    max_cards = max(
        1,
        int((max_width + gap) // step),
    )

    for index, card in enumerate(cards[:max_cards]):
        draw_card(
            draw,
            x + index * step,
            y,
            card,
            scale,
            hide_second and index == 1,
        )

    if len(cards) > max_cards:
        draw.text(
            (x + max_width - 40, y + 15),
            f"+{len(cards) - max_cards}",
            font=FONT_SMALL,
            fill=GOLD_LIGHT,
        )


def hand_total(cards):
    total = sum(card[1] for card in cards)
    aces = sum(1 for card in cards if card[0] == "A")

    while total > 21 and aces:
        total -= 10
        aces -= 1

    return total


def draw_dealer(draw, dealer, reveal):
    draw.text(
        (105, 244),
        "DEALER",
        font=FONT_MED,
        fill=WHITE,
    )

    total = str(hand_total(dealer)) if reveal else "?"

    draw.text(
        (
            WIDTH - 150 - measure(draw, total, FONT_TOTAL),
            239,
        ),
        total,
        font=FONT_TOTAL,
        fill=GOLD_LIGHT,
    )

    draw_card_row(
        draw,
        dealer,
        105,
        282,
        WIDTH - 210,
        scale=0.98,
        hide_second=not reveal,
    )


def draw_player_hands(draw, hands, active_hand, result):
    count = max(1, min(len(hands), 4))

    if count == 1:
        panels = [
            (WIDTH // 2, 465, 850, 235)
        ]
        scale = 1.0

    elif count == 2:
        panels = [
            (310, 465, 540, 235),
            (890, 465, 540, 235),
        ]
        scale = 0.68

    else:
        panels = [
            (310, 430, 530, 145),
            (890, 430, 530, 145),
            (310, 585, 530, 145),
            (890, 585, 530, 145),
        ]
        scale = 0.47

    for index, hand in enumerate(hands[:4]):
        center_x, top, panel_width, panel_height = panels[index]

        left = center_x - panel_width // 2
        right = center_x + panel_width // 2

        active = (
            index == active_hand
            and not hand.get("finished", False)
            and not result
        )

        rounded(
            draw,
            (left, top, right, top + panel_height),
            22,
            (8, 57, 40) if active else (6, 45, 34),
            GOLD if active else (54, 117, 78),
            4 if active else 2,
        )

        label = (
            "PLAYER"
            if count == 1
            else f"PLAYER HAND {index + 1}"
        )

        draw.text(
            (left + 20, top + 10),
            label,
            font=FONT_SMALL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        total = str(
            hand.get(
                "total",
                hand_total(hand.get("cards", [])),
            )
        )

        draw.text(
            (
                right - measure(draw, total, FONT_TOTAL) - 20,
                top + 4,
            ),
            total,
            font=FONT_TOTAL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        draw_card_row(
            draw,
            hand.get("cards", []),
            left + 20,
            top + 54,
            panel_width - 40,
            scale=scale,
        )

        status = hand.get("result")

        if status:
            status_text = str(status).upper()

            status_color = (
                GOLD_LIGHT
                if status in (
                    "Win",
                    "Natural Blackjack",
                    "Push",
                )
                else (245, 135, 140)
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
                (left + 20, top + panel_height - 27),
                status_text,
                font=FONT_TINY,
                fill=status_color,
            )


def draw_footer(draw, streak):
    label = (
        "ONYX CASINO  •  STREAK TABLE"
        if streak
        else "ONYX CASINO"
    )

    center_text(
        draw,
        WIDTH // 2,
        HEIGHT - 42,
        label,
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
    """Generate the ONYX Blackjack table image."""

    image = make_background()
    draw = ImageDraw.Draw(image)

    draw_header(draw, wager, streak)
    draw_dealer(draw, dealer, reveal)
    draw_player_hands(draw, hands, active_hand, result)
    draw_footer(draw, streak)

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
