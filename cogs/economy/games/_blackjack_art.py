
"""ONYX Casino Blackjack — enlarged classic casino card layout."""

from io import BytesIO

import discord
from PIL import Image, ImageDraw, ImageFont


WIDTH = 1200
HEIGHT = 760

FELT = (24, 111, 65)
FELT_LIGHT = (39, 130, 78)

GOLD = (222, 177, 65)
GOLD_LIGHT = (255, 220, 125)
TEAL = (30, 218, 195)

WHITE = (255, 255, 245)
RED = (195, 35, 43)
BLACK = (24, 27, 27)
CARD_WHITE = (255, 254, 248)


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


FONT_BRAND = load_font(30, True)
FONT_TITLE = load_font(42, True)
FONT_SUBTITLE = load_font(24, True)
FONT_LABEL = load_font(27, True)
FONT_TOTAL = load_font(38, True)
FONT_SMALL = load_font(19, True)


def text_width(draw, text, font):
    box = draw.textbbox((0, 0), str(text), font=font)
    return box[2] - box[0]


def center_text(draw, x, y, text, font, color):
    draw.text(
        (x - text_width(draw, text, font) / 2, y),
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


def create_background():
    image = Image.new("RGB", (WIDTH, HEIGHT))
    pixels = image.load()

    for y in range(HEIGHT):
        ratio = y / (HEIGHT - 1)

        color = tuple(
            int(
                FELT_LIGHT[i] * (1 - ratio)
                + FELT[i] * ratio
            )
            for i in range(3)
        )

        for x in range(WIDTH):
            pixels[x, y] = color

    draw = ImageDraw.Draw(image)

    draw.rectangle(
        (0, 0, WIDTH, 9),
        fill=(15, 75, 46),
    )

    draw.rectangle(
        (0, HEIGHT - 9, WIDTH, HEIGHT),
        fill=(12, 73, 44),
    )

    draw.line(
        (0, 12, WIDTH, 12),
        fill=(78, 151, 94),
        width=2,
    )

    draw.line(
        (0, HEIGHT - 13, WIDTH, HEIGHT - 13),
        fill=(78, 151, 94),
        width=2,
    )

    return image


def draw_brand(draw, wager, streak):
    draw.text(
        (65, 24),
        "ONYX",
        font=FONT_BRAND,
        fill=WHITE,
    )

    draw.text(
        (151, 31),
        "CASINO",
        font=FONT_SMALL,
        fill=(218, 229, 211),
    )

    rounded(
        draw,
        (WIDTH - 300, 23, WIDTH - 35, 72),
        18,
        (8, 69, 47),
        outline=(40, 153, 113),
        width=2,
    )

    draw.text(
        (WIDTH - 278, 37),
        "BET",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (WIDTH - 210, 35),
        f"{int(wager):,} CREDITS",
        font=FONT_SMALL,
        fill=WHITE,
    )

    if streak:
        center_text(
            draw,
            WIDTH // 2,
            32,
            "STREAK ROUND",
            FONT_SMALL,
            GOLD_LIGHT,
        )


def draw_banner(draw):
    top = 330
    bottom = 442
    middle = (top + bottom) // 2

    draw.polygon(
        [
            (0, top),
            (WIDTH, top),
            (WIDTH - 38, middle),
            (WIDTH, bottom),
            (0, bottom),
            (38, middle),
        ],
        fill=GOLD,
    )

    draw.polygon(
        [
            (0, top + 7),
            (WIDTH, top + 7),
            (WIDTH - 29, middle),
            (WIDTH, bottom - 7),
            (0, bottom - 7),
            (29, middle),
        ],
        fill=(13, 83, 49),
    )

    center_text(
        draw,
        WIDTH // 2,
        top + 17,
        "BLACKJACK PAYS 3 TO 2",
        FONT_TITLE,
        GOLD_LIGHT,
    )

    center_text(
        draw,
        WIDTH // 2,
        top + 69,
        "DEALER MUST STAND ON 17",
        FONT_SUBTITLE,
        WHITE,
    )


def draw_card(draw, x, y, card, scale=1.0, hidden=False):
    width = int(116 * scale)
    height = int(162 * scale)

    rounded(
        draw,
        (
            x + 6,
            y + 7,
            x + width + 6,
            y + height + 7,
        ),
        9,
        (10, 49, 29),
    )

    if hidden:
        rounded(
            draw,
            (x, y, x + width, y + height),
            9,
            (12, 62, 57),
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
            6,
            (17, 79, 61),
            outline=(44, 175, 140),
            width=2,
        )

        center_text(
            draw,
            x + width // 2,
            y + height // 2 - 25,
            "ONYX",
            FONT_LABEL,
            GOLD_LIGHT,
        )

        center_text(
            draw,
            x + width // 2,
            y + height // 2 + 15,
            "◆",
            FONT_TITLE,
            WHITE,
        )

        return width, height

    rank, _value, suit = card
    color = RED if suit in ("♥", "♦") else BLACK

    rounded(
        draw,
        (x, y, x + width, y + height),
        9,
        CARD_WHITE,
        outline=(219, 216, 204),
        width=2,
    )

    rank_font = load_font(
        max(20, int(30 * scale)),
        True,
    )

    suit_font = load_font(
        max(21, int(34 * scale)),
        True,
    )

    center_suit_font = load_font(
        max(42, int(80 * scale)),
        True,
    )

    # Upper-left rank.
    draw.text(
        (x + 10 * scale, y + 7 * scale),
        str(rank),
        font=rank_font,
        fill=color,
    )

    # Upper-left suit.
    draw.text(
        (x + 11 * scale, y + 38 * scale),
        suit,
        font=suit_font,
        fill=color,
    )

    # Large center suit.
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

    # Lower-right rank and suit.
    draw.text(
        (
            x + width - 36 * scale,
            y + height - 45 * scale,
        ),
        str(rank),
        font=rank_font,
        fill=color,
    )

    draw.text(
        (
            x + width - 31 * scale,
            y + height - 25 * scale,
        ),
        suit,
        font=suit_font,
        fill=color,
    )

    return width, height


def draw_cards(draw, cards, y, scale=1.0, hide_second=False):
    if not cards:
        return

    card_width = int(116 * scale)
    gap = int(15 * scale)
    step = card_width + gap

    total_width = (
        len(cards) * card_width
        + max(0, len(cards) - 1) * gap
    )

    start_x = (WIDTH - total_width) // 2

    for index, card in enumerate(cards):
        draw_card(
            draw,
            start_x + index * step,
            y,
            card,
            scale=scale,
            hidden=hide_second and index == 1,
        )


def hand_total(cards):
    total = sum(card[1] for card in cards)

    aces = sum(
        1 for card in cards
        if card[0] == "A"
    )

    while total > 21 and aces:
        total -= 10
        aces -= 1

    return total


def draw_dealer(draw, dealer, reveal):
    draw.text(
        (65, 100),
        "DEALER",
        font=FONT_LABEL,
        fill=WHITE,
    )

    total = (
        str(hand_total(dealer))
        if reveal
        else "?"
    )

    draw.text(
        (
            WIDTH - 100 - text_width(
                draw,
                total,
                FONT_TOTAL,
            ),
            95,
        ),
        total,
        font=FONT_TOTAL,
        fill=GOLD_LIGHT,
    )

    # Larger dealer cards.
    draw_cards(
        draw,
        dealer,
        y=145,
        scale=1.12,
        hide_second=not reveal,
    )


def draw_player(draw, hands, active_hand, result):
    count = max(1, len(hands))

    if count == 1:
        centers = [WIDTH // 2]
        scale = 1.12

    elif count == 2:
        centers = [
            WIDTH // 4,
            WIDTH * 3 // 4,
        ]
        scale = 0.76

    else:
        centers = [
            WIDTH // 4,
            WIDTH * 3 // 4,
            WIDTH // 4,
            WIDTH * 3 // 4,
        ]
        scale = 0.49

    for index, hand in enumerate(hands[:4]):
        center_x = centers[index]
        cards = hand.get("cards", [])

        total = hand.get(
            "total",
            hand_total(cards),
        )

        active = (
            index == active_hand
            and not hand.get("finished", False)
            and not result
        )

        label = (
            "PLAYER"
            if count == 1
            else f"PLAYER HAND {index + 1}"
        )

        label_x = (
            center_x - 230
            if count > 1
            else 65
        )

        label_y = 478 if count <= 2 else 465

        if active:
            rounded(
                draw,
                (
                    label_x - 9,
                    label_y - 5,
                    label_x + 185,
                    label_y + 34,
                ),
                9,
                (8, 77, 48),
                outline=GOLD,
                width=2,
            )

        draw.text(
            (label_x, label_y),
            label,
            font=FONT_LABEL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        total_text = str(total)

        draw.text(
            (
                center_x + 190
                if count == 1
                else center_x + 140,
                label_y - 5,
            ),
            total_text,
            font=FONT_TOTAL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        cards_y = 525 if count <= 2 else 510 + (index // 2) * 112

        card_width = int(116 * scale)
        gap = int(15 * scale)
        step = card_width + gap

        total_width = (
            len(cards) * card_width
            + max(0, len(cards) - 1) * gap
        )

        start_x = center_x - total_width // 2

        for card_index, card in enumerate(cards):
            draw_card(
                draw,
                start_x + card_index * step,
                cards_y,
                card,
                scale=scale,
            )

        status = hand.get("result")

        if status:
            status_color = (
                GOLD_LIGHT
                if status in (
                    "Win",
                    "Natural Blackjack",
                    "Push",
                )
                else (255, 140, 145)
            )

            status_text = str(status).upper()

        elif active:
            status_text = "YOUR TURN"
            status_color = TEAL

        elif hand.get("finished"):
            status_text = "COMPLETE"
            status_color = WHITE

        else:
            status_text = ""
            status_color = WHITE

        if status_text:
            status_y = (
                735
                if count == 1
                else cards_y + int(162 * scale) + 12
            )

            center_text(
                draw,
                center_x,
                status_y,
                status_text,
                FONT_SMALL,
                status_color,
            )


def draw_footer(draw):
    center_text(
        draw,
        WIDTH // 2,
        HEIGHT - 27,
        "ONYX CASINO",
        FONT_SMALL,
        (205, 221, 202),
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
    """Render the enlarged ONYX single-player Blackjack table."""

    image = create_background()
    draw = ImageDraw.Draw(image)

    draw_brand(
        draw,
        wager,
        streak,
    )

    draw_dealer(
        draw,
        dealer,
        reveal,
    )

    draw_banner(draw)

    draw_player(
        draw,
        hands,
        active_hand,
        result,
    )

    draw_footer(draw)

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
