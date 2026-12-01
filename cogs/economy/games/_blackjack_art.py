
"""ONYX Casino Blackjack — classic single-player casino layout."""

from io import BytesIO

import discord
from PIL import Image, ImageDraw, ImageFont


WIDTH = 1200
HEIGHT = 650

FELT = (24, 111, 65)
FELT_DARK = (14, 82, 49)
FELT_LIGHT = (39, 130, 78)

GOLD = (222, 177, 65)
GOLD_LIGHT = (255, 220, 125)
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


FONT_BRAND = load_font(29, True)
FONT_TITLE = load_font(39, True)
FONT_SUBTITLE = load_font(23, True)
FONT_LABEL = load_font(24, True)
FONT_TOTAL = load_font(34, True)
FONT_RANK = load_font(29, True)
FONT_SUIT = load_font(32, True)
FONT_CENTER_SUIT = load_font(76, True)
FONT_SMALL = load_font(17, True)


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

    # Subtle felt shading along the edges.
    draw.rectangle(
        (0, 0, WIDTH, 9),
        fill=(15, 75, 46),
    )

    draw.rectangle(
        (0, HEIGHT - 9, WIDTH, HEIGHT),
        fill=(12, 73, 44),
    )

    # Fine decorative edge lines.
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

    # Wager badge.
    rounded(
        draw,
        (WIDTH - 270, 23, WIDTH - 35, 68),
        17,
        (8, 69, 47),
        outline=(40, 153, 113),
        width=2,
    )

    draw.text(
        (WIDTH - 248, 36),
        "BET",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    wager_text = f"{int(wager):,} CREDITS"

    draw.text(
        (WIDTH - 190, 34),
        wager_text,
        font=FONT_SMALL,
        fill=WHITE,
    )

    if streak:
        draw.text(
            (WIDTH // 2 - 65, 28),
            "🔥 STREAK ROUND",
            font=FONT_SMALL,
            fill=GOLD_LIGHT,
        )


def draw_banner(draw):
    top = 285
    bottom = 392

    # Gold backing.
    draw.polygon(
        [
            (0, top),
            (WIDTH, top),
            (WIDTH - 37, (top + bottom) // 2),
            (WIDTH, bottom),
            (0, bottom),
            (37, (top + bottom) // 2),
        ],
        fill=GOLD,
    )

    # Green banner.
    draw.polygon(
        [
            (0, top + 7),
            (WIDTH, top + 7),
            (WIDTH - 29, (top + bottom) // 2),
            (WIDTH, bottom - 7),
            (0, bottom - 7),
            (29, (top + bottom) // 2),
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
        top + 65,
        "DEALER MUST STAND ON 17",
        FONT_SUBTITLE,
        WHITE,
    )


def draw_card(draw, x, y, card, scale=1.0, hidden=False):
    width = int(116 * scale)
    height = int(162 * scale)

    # Shadow.
    rounded(
        draw,
        (
            x + 5,
            y + 6,
            x + width + 5,
            y + height + 6,
        ),
        8,
        (10, 49, 29),
    )

    if hidden:
        rounded(
            draw,
            (x, y, x + width, y + height),
            8,
            (12, 62, 57),
            outline=GOLD,
            width=3,
        )

        rounded(
            draw,
            (
                x + 7,
                y + 7,
                x + width - 7,
                y + height - 7,
            ),
            5,
            (17, 79, 61),
            outline=(44, 175, 140),
            width=2,
        )

        center_text(
            draw,
            x + width // 2,
            y + height // 2 - 23,
            "ONYX",
            FONT_LABEL,
            GOLD_LIGHT,
        )

        center_text(
            draw,
            x + width // 2,
            y + height // 2 + 14,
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
        8,
        CARD_WHITE,
        outline=(219, 216, 204),
        width=2,
    )

    rank_font = load_font(
        max(17, int(29 * scale)),
        True,
    )

    suit_font = load_font(
        max(18, int(32 * scale)),
        True,
    )

    center_suit_font = load_font(
        max(35, int(76 * scale)),
        True,
    )

    # Upper-left rank and suit.
    draw.text(
        (x + 9 * scale, y + 5 * scale),
        str(rank),
        font=rank_font,
        fill=color,
    )

    draw.text(
        (x + 10 * scale, y + 34 * scale),
        suit,
        font=suit_font,
        fill=color,
    )

    # Center suit.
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

    # Lower-right rank.
    draw.text(
        (
            x + width - 34 * scale,
            y + height - 43 * scale,
        ),
        str(rank),
        font=rank_font,
        fill=color,
    )

    draw.text(
        (
            x + width - 29 * scale,
            y + height - 23 * scale,
        ),
        suit,
        font=suit_font,
        fill=color,
    )

    return width, height


def draw_cards(draw, cards, y, scale=1.0, hide_second=False):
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
        (65, 91),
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
            87,
        ),
        total,
        font=FONT_TOTAL,
        fill=GOLD_LIGHT,
    )

    draw_cards(
        draw,
        dealer,
        y=119,
        scale=0.90,
        hide_second=not reveal,
    )


def draw_player(draw, hands, active_hand, result):
    count = max(1, len(hands))

    if count == 1:
        centers = [WIDTH // 2]
        scale = 0.90
    elif count == 2:
        centers = [WIDTH // 4, WIDTH * 3 // 4]
        scale = 0.68
    else:
        centers = [
            WIDTH // 4,
            WIDTH * 3 // 4,
            WIDTH // 4,
            WIDTH * 3 // 4,
        ]
        scale = 0.46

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

        # Player label.
        label = (
            "PLAYER"
            if count == 1
            else f"PLAYER HAND {index + 1}"
        )

        label_x = center_x - 230 if count > 1 else 65

        draw.text(
            (label_x, 405),
            label,
            font=FONT_LABEL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        total_text = str(total)

        draw.text(
            (
                center_x + 180
                if count == 1
                else center_x + 140,
                403,
            ),
            total_text,
            font=FONT_TOTAL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        # Active-hand indicator.
        if active:
            rounded(
                draw,
                (
                    label_x - 9,
                    400,
                    label_x + 160,
                    432,
                ),
                9,
                (8, 77, 48),
                outline=GOLD,
                width=1,
            )

            draw.text(
                (label_x, 405),
                label,
                font=FONT_LABEL,
                fill=GOLD_LIGHT,
            )

        if count <= 2:
            cards_y = 445
        else:
            cards_y = 455 + (index // 2) * 5

        # Center each hand's cards.
        original_width = (
            len(cards) * int(116 * scale)
            + max(0, len(cards) - 1) * int(15 * scale)
        )

        start_x = center_x - original_width // 2

        for card_index, card in enumerate(cards):
            draw_card(
                draw,
                start_x + card_index * (
                    int(116 * scale)
                    + int(15 * scale)
                ),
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

            center_text(
                draw,
                center_x,
                600,
                status_text,
                FONT_SMALL,
                status_color,
            )

        elif active:
            center_text(
                draw,
                center_x,
                600,
                "YOUR TURN",
                FONT_SMALL,
                TEAL,
            )


def draw_footer(draw):
    center_text(
        draw,
        WIDTH // 2,
        HEIGHT - 31,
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
    """Render the classic ONYX single-player Blackjack table."""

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
