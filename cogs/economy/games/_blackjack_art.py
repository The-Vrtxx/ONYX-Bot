
"""ONYX Casino — large, clean single-player Blackjack table."""

from io import BytesIO

import discord
from PIL import Image, ImageDraw, ImageFont


WIDTH = 1000
HEIGHT = 760

FELT_TOP = (48, 137, 83)
FELT_BOTTOM = (24, 104, 61)

GOLD = (222, 177, 65)
GOLD_LIGHT = (255, 224, 139)
GOLD_DARK = (126, 91, 39)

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


FONT_BRAND = load_font(27, True)
FONT_SMALL = load_font(17, True)
FONT_LABEL = load_font(25, True)
FONT_TITLE = load_font(39, True)
FONT_SUBTITLE = load_font(22, True)
FONT_TOTAL = load_font(35, True)


def measure(draw, text, font):
    box = draw.textbbox((0, 0), str(text), font=font)
    return box[2] - box[0]


def centered(draw, x, y, text, font, color):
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


def create_background():
    image = Image.new("RGB", (WIDTH, HEIGHT))
    pixels = image.load()

    for y in range(HEIGHT):
        ratio = y / (HEIGHT - 1)

        color = tuple(
            int(
                FELT_TOP[i] * (1 - ratio)
                + FELT_BOTTOM[i] * ratio
            )
            for i in range(3)
        )

        for x in range(WIDTH):
            pixels[x, y] = color

    draw = ImageDraw.Draw(image)

    # Thin casino table borders.
    draw.rectangle(
        (0, 0, WIDTH, 7),
        fill=(15, 75, 46),
    )

    draw.line(
        (0, 10, WIDTH, 10),
        fill=(90, 164, 106),
        width=2,
    )

    draw.rectangle(
        (0, HEIGHT - 7, WIDTH, HEIGHT),
        fill=(12, 73, 44),
    )

    draw.line(
        (0, HEIGHT - 11, WIDTH, HEIGHT - 11),
        fill=(90, 164, 106),
        width=2,
    )

    return image


def draw_brand(draw, wager, streak):
    # Safe left margin.
    draw.text(
        (90, 25),
        "ONYX",
        font=FONT_BRAND,
        fill=WHITE,
    )

    draw.text(
        (177, 33),
        "CASINO",
        font=FONT_SMALL,
        fill=(225, 238, 220),
    )

    # Safe right margin.
    rounded(
        draw,
        (735, 20, 910, 65),
        17,
        (8, 69, 47),
        outline=(40, 153, 113),
        width=2,
    )

    draw.text(
        (752, 34),
        "BET",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    wager_text = f"{int(wager):,}"

    draw.text(
        (800, 33),
        wager_text,
        font=FONT_SMALL,
        fill=WHITE,
    )

    draw.text(
        (855, 34),
        "CR",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    if streak:
        centered(
            draw,
            WIDTH // 2,
            32,
            "STREAK ROUND",
            FONT_SMALL,
            GOLD_LIGHT,
        )


def draw_banner(draw):
    top = 345
    bottom = 445
    middle = (top + bottom) // 2

    # Gold backing.
    draw.polygon(
        [
            (0, top),
            (WIDTH, top),
            (WIDTH - 30, middle),
            (WIDTH, bottom),
            (0, bottom),
            (30, middle),
        ],
        fill=GOLD,
    )

    # Green center.
    draw.polygon(
        [
            (0, top + 7),
            (WIDTH, top + 7),
            (WIDTH - 23, middle),
            (WIDTH, bottom - 7),
            (0, bottom - 7),
            (23, middle),
        ],
        fill=(13, 83, 49),
    )

    centered(
        draw,
        WIDTH // 2,
        top + 12,
        "BLACKJACK PAYS 3 TO 2",
        FONT_TITLE,
        GOLD_LIGHT,
    )

    centered(
        draw,
        WIDTH // 2,
        top + 61,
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
        9,
        (12, 54, 31),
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

        centered(
            draw,
            x + width // 2,
            y + height // 2 - 25,
            "ONYX",
            FONT_LABEL,
            GOLD_LIGHT,
        )

        centered(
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
        max(18, int(27 * scale)),
        True,
    )

    suit_font = load_font(
        max(19, int(30 * scale)),
        True,
    )

    center_suit_font = load_font(
        max(38, int(76 * scale)),
        True,
    )

    # Top-left rank.
    draw.text(
        (x + 9 * scale, y + 5 * scale),
        str(rank),
        font=rank_font,
        fill=color,
    )

    # Top-left suit.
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

    # Bottom-right rank and suit.
    draw.text(
        (
            x + width - 33 * scale,
            y + height - 41 * scale,
        ),
        str(rank),
        font=rank_font,
        fill=color,
    )

    draw.text(
        (
            x + width - 29 * scale,
            y + height - 22 * scale,
        ),
        suit,
        font=suit_font,
        fill=color,
    )

    return width, height


def calculate_card_scale(cards, maximum_width, preferred=1.25):
    if not cards:
        return preferred

    gap_base = 15
    card_base = 116

    available = (
        maximum_width
        - max(0, len(cards) - 1) * gap_base * preferred
    )

    scale_for_width = available / (len(cards) * card_base)

    return max(
        0.48,
        min(preferred, scale_for_width),
    )


def draw_card_row(
    draw,
    cards,
    y,
    preferred_scale=1.25,
    hide_second=False,
    center_x=None,
    maximum_width=820,
):
    if not cards:
        return

    scale = calculate_card_scale(
        cards,
        maximum_width,
        preferred_scale,
    )

    card_width = int(116 * scale)
    gap = int(15 * scale)
    step = card_width + gap

    total_width = (
        len(cards) * card_width
        + max(0, len(cards) - 1) * gap
    )

    if center_x is None:
        center_x = WIDTH // 2

    start_x = int(center_x - total_width / 2)

    for index, card in enumerate(cards):
        draw_card(
            draw,
            start_x + index * step,
            y,
            card,
            scale=scale,
            hidden=hide_second and index == 1,
        )

    return scale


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
        (90, 95),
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
            910 - measure(draw, total, FONT_TOTAL),
            91,
        ),
        total,
        font=FONT_TOTAL,
        fill=GOLD_LIGHT,
    )

    draw_card_row(
        draw,
        dealer,
        y=145,
        preferred_scale=1.25,
        hide_second=not reveal,
        center_x=WIDTH // 2,
        maximum_width=800,
    )


def draw_player(draw, hands, active_hand, result):
    if not hands:
        return

    count = min(len(hands), 4)

    if count == 1:
        centers = [WIDTH // 2]
        label_positions = [90]
        card_scale = 1.25

    elif count == 2:
        centers = [275, 725]
        label_positions = [90, 545]
        card_scale = 0.77

    else:
        centers = [275, 725, 275, 725]
        label_positions = [90, 545, 90, 545]
        card_scale = 0.55

    for index, hand in enumerate(hands[:4]):
        center_x = centers[index]
        label_x = label_positions[index]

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

        # Player heading.
        if active:
            rounded(
                draw,
                (
                    label_x - 8,
                    485,
                    label_x + 175,
                    524,
                ),
                9,
                (8, 77, 48),
                outline=GOLD,
                width=2,
            )

        draw.text(
            (label_x, 490),
            label,
            font=FONT_LABEL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        total_text = str(total)

        draw.text(
            (
                850 - measure(draw, total_text, FONT_TOTAL),
                487,
            ),
            total_text,
            font=FONT_TOTAL,
            fill=GOLD_LIGHT if active else WHITE,
        )

        # Larger player cards.
        scale = draw_card_row(
            draw,
            cards,
            y=535,
            preferred_scale=card_scale,
            center_x=center_x,
            maximum_width=800 if count == 1 else 400,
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
            card_height = int(162 * (scale or card_scale))
            status_y = min(HEIGHT - 36, 535 + card_height + 9)

            centered(
                draw,
                center_x,
                status_y,
                status_text,
                FONT_SMALL,
                status_color,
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
    """Render the ONYX single-player Blackjack table."""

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
