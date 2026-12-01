
"""ONYX Blackjack — premium green-felt casino table renderer."""
from io import BytesIO
import random

import discord
from PIL import Image, ImageDraw, ImageFont, ImageFilter

WIDTH, HEIGHT = 1200, 800

BG_TOP = (5, 13, 19)
BG_BOTTOM = (10, 25, 29)
GOLD = (221, 181, 91)
GOLD_LIGHT = (246, 218, 143)
GOLD_DARK = (119, 83, 35)
FELT_DARK = (7, 61, 42)
TEAL = (30, 218, 195)
WHITE = (247, 247, 239)
MUTED = (180, 194, 181)
RED = (191, 44, 53)
INK = (24, 28, 28)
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


FONT_MICRO = load_font(15, True)
FONT_SMALL = load_font(19, True)
FONT_MED = load_font(25, True)
FONT_TITLE = load_font(34, True)
FONT_TOTAL = load_font(31, True)


def text_width(draw, text, font):
    box = draw.textbbox((0, 0), str(text), font=font)
    return box[2] - box[0]


def centered(draw, x, y, text, font, fill):
    draw.text(
        (x - text_width(draw, text, font) / 2, y),
        str(text),
        font=font,
        fill=fill,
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

    for y in range(HEIGHT):
        t = y / (HEIGHT - 1)
        color = tuple(
            int(BG_TOP[i] * (1 - t) + BG_BOTTOM[i] * t)
            for i in range(3)
        )

        for x in range(WIDTH):
            pixels[x, y] = color

    vignette = Image.new("L", (WIDTH, HEIGHT), 0)

    ImageDraw.Draw(vignette).ellipse(
        (35, 10, WIDTH - 35, HEIGHT - 10),
        fill=180,
    )

    vignette = vignette.filter(
        ImageFilter.GaussianBlur(70)
    )

    image = Image.composite(
        image,
        Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0)),
        Image.eval(vignette, lambda p: 255 - p),
    )

    draw = ImageDraw.Draw(image)

    # Outer casino rail.
    draw.rounded_rectangle(
        (24, 22, WIDTH - 24, HEIGHT - 22),
        radius=250,
        fill=(18, 25, 26),
        outline=GOLD_DARK,
        width=8,
    )

    # Gold trim.
    draw.rounded_rectangle(
        (39, 37, WIDTH - 39, HEIGHT - 37),
        radius=235,
        outline=GOLD,
        width=3,
    )

    # Green felt.
    draw.rounded_rectangle(
        (54, 52, WIDTH - 54, HEIGHT - 52),
        radius=220,
        fill=FELT_DARK,
        outline=(37, 105, 73),
        width=5,
    )

    # Felt texture.
    texture = Image.new(
        "RGBA",
        (WIDTH, HEIGHT),
        (0, 0, 0, 0),
    )

    texture_draw = ImageDraw.Draw(texture)
    rng = random.Random(2026)

    for _ in range(7200):
        texture_draw.point(
            (
                rng.randint(65, WIDTH - 65),
                rng.randint(65, HEIGHT - 65),
            ),
            fill=rng.choice([
                (180, 220, 175, 8),
                (0, 0, 0, 13),
                (70, 150, 105, 9),
            ]),
        )

    image = Image.alpha_composite(
        image.convert("RGBA"),
        texture,
    ).convert("RGB")

    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle(
        (68, 66, WIDTH - 68, HEIGHT - 66),
        radius=205,
        outline=(45, 128, 83),
        width=2,
    )

    return image


def draw_header(draw, wager, streak):
    draw.text(
        (100, 75),
        "ONYX",
        font=FONT_TITLE,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (205, 83),
        "CASINO",
        font=FONT_SMALL,
        fill=WHITE,
    )

    draw.line(
        (100, 122, 300, 122),
        fill=GOLD,
        width=2,
    )

    # Wager display.
    rounded(
        draw,
        (WIDTH - 370, 73, WIDTH - 91, 126),
        23,
        (8, 42, 34),
        outline=GOLD_DARK,
        width=2,
    )

    draw.text(
        (WIDTH - 347, 89),
        "BET",
        font=FONT_MICRO,
        fill=GOLD,
    )

    draw.text(
        (WIDTH - 260, 86),
        f"{int(wager):,} CREDITS",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    # Traditional casino rules banner.
    draw.polygon(
        [
            (0, 151),
            (WIDTH, 151),
            (WIDTH - 31, 201),
            (WIDTH, 251),
            (0, 251),
            (31, 201),
        ],
        fill=(11, 70, 47),
        outline=GOLD,
    )

    draw.line(
        (32, 154, WIDTH - 32, 154),
        fill=GOLD_LIGHT,
        width=2,
    )

    centered(
        draw,
        WIDTH // 2,
        164,
        "BLACKJACK PAYS 3 TO 2",
        FONT_TITLE,
        GOLD_LIGHT,
    )

    centered(
        draw,
        WIDTH // 2,
        207,
        "DEALER MUST STAND ON 17",
        FONT_SMALL,
        WHITE,
    )

    if streak:
        rounded(
            draw,
            (WIDTH // 2 - 100, 270, WIDTH // 2 + 100, 304),
            15,
            (8, 50, 42),
            outline=TEAL,
            width=1,
        )

        centered(
            draw,
            WIDTH // 2,
            277,
            "STREAK ROUND",
            FONT_MICRO,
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
            (10, 48, 53),
            outline=GOLD,
            width=3,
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
            (12, 65, 57),
            outline=TEAL,
            width=1,
        )

        centered(
            draw,
            x + width // 2,
            y + height // 2 - 15,
            "ONYX",
            FONT_SMALL,
            GOLD_LIGHT,
        )

        centered(
            draw,
            x + width // 2,
            y + height // 2 + 10,
            "◆",
            FONT_MED,
            TEAL,
        )

        return width, height

    rank, _value, suit = card

    ink = RED if suit in ("♥", "♦") else INK

    rounded(
        draw,
        (x, y, x + width, y + height),
        radius,
        CARD_WHITE,
        outline=(221, 216, 195),
        width=2,
    )

    corner_rank = load_font(
        max(15, int(25 * scale)),
        True,
    )

    corner_suit = load_font(
        max(16, int(23 * scale)),
        True,
    )

    draw.text(
        (x + 9 * scale, y + 5 * scale),
        str(rank),
        font=corner_rank,
        fill=ink,
    )

    draw.text(
        (x + 10 * scale, y + 30 * scale),
        suit,
        font=corner_suit,
        fill=ink,
    )

    suit_font = load_font(
        max(27, int(57 * scale)),
        True,
    )

    box = draw.textbbox(
        (0, 0),
        suit,
        font=suit_font,
    )

    suit_width = box[2] - box[0]
    suit_height = box[3] - box[1]

    draw.text(
        (
            x + (width - suit_width) / 2,
            y + (height - suit_height) / 2 - 5,
        ),
        suit,
        font=suit_font,
        fill=ink,
    )

    draw.text(
        (
            x + width - 29 * scale,
            y + height - 39 * scale,
        ),
        str(rank),
        font=corner_rank,
        fill=ink,
    )

    draw.text(
        (
            x + width - 26 * scale,
            y + height - 20 * scale,
        ),
        suit,
        font=corner_suit,
        fill=ink,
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
            (x + max_width - 35, y + 12),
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
        (105, 275),
        "DEALER",
        font=FONT_MED,
        fill=WHITE,
    )

    shown = str(hand_total(dealer)) if reveal else "?"

    draw.text(
        (
            WIDTH - 150 - text_width(draw, shown, FONT_TOTAL),
            270,
        ),
        shown,
        font=FONT_TOTAL,
        fill=GOLD_LIGHT,
    )

    draw_card_row(
        draw,
        dealer,
        105,
        316,
        WIDTH - 210,
        0.78,
        not reveal,
    )


def draw_player_hands(draw, hands, active_hand, result):
    count = max(1, min(len(hands), 4))

    if count == 1:
        panels = [
            (WIDTH // 2, 625, 820, 220)
        ]

    elif count == 2:
        panels = [
            (310, 625, 520, 205),
            (890, 625, 520, 205),
        ]

    else:
        panels = [
            (310, 540, 520, 165),
            (890, 540, 520, 165),
            (310, 710, 520, 165),
            (890, 710, 520, 165),
        ]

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
            23,
            (8, 54, 39) if active else (7, 47, 36),
            outline=GOLD if active else (62, 119, 82),
            width=4 if active else 2,
        )

        label = (
            "PLAYER"
            if count == 1
            else f"PLAYER HAND {index + 1}"
        )

        draw.text(
            (left + 20, top + 12),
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
                right - text_width(draw, total, FONT_TOTAL) - 20,
                top + 5,
            ),
            total,
            font=FONT_TOTAL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        scale = (
            0.76 if count == 1
            else 0.57 if count == 2
            else 0.43
        )

        draw_card_row(
            draw,
            hand.get("cards", []),
            left + 20,
            top + 52,
            panel_width - 40,
            scale,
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
                else (239, 130, 135)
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
                font=FONT_MICRO,
                fill=status_color,
            )


def draw_footer(draw, streak):
    label = (
        "ONYX CASINO  •  STREAK TABLE"
        if streak
        else "ONYX CASINO"
    )

    centered(
        draw,
        WIDTH // 2,
        HEIGHT - 55,
        label,
        FONT_MICRO,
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

    image = make_background()
    draw = ImageDraw.Draw(image)

    draw_header(draw, wager, streak)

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
