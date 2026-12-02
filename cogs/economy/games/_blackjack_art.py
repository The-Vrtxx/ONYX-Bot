
"""ONYX Casino Blackjack — responsive split-hand table renderer."""

from io import BytesIO

import discord
from PIL import Image, ImageDraw, ImageFont


WIDTH = 1000
HEIGHT = 860

FELT_TOP = (48, 137, 83)
FELT_BOTTOM = (24, 104, 61)

GOLD = (222, 177, 65)
GOLD_LIGHT = (255, 224, 139)
TEAL = (30, 218, 195)

WHITE = (255, 255, 245)
RED = (195, 35, 43)
BLACK = (24, 27, 27)
CARD_WHITE = (255, 254, 248)

SAFE_LEFT = 135
SAFE_RIGHT = 865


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


def right_aligned(draw, right, top, text, font, color):
    draw.text(
        (right - measure(draw, text, font), top),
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
    draw.text(
        (SAFE_LEFT, 25),
        "ONYX",
        font=FONT_BRAND,
        fill=WHITE,
    )

    draw.text(
        (SAFE_LEFT + 87, 33),
        "CASINO",
        font=FONT_SMALL,
        fill=(225, 238, 220),
    )

    rounded(
        draw,
        (690, 20, SAFE_RIGHT, 65),
        17,
        (8, 69, 47),
        outline=(40, 153, 113),
        width=2,
    )

    draw.text(
        (708, 34),
        "BET",
        font=FONT_SMALL,
        fill=GOLD_LIGHT,
    )

    draw.text(
        (755, 33),
        f"{int(wager):,}",
        font=FONT_SMALL,
        fill=WHITE,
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


def draw_card_corners(draw, x, y, width, height, rank, suit, scale, color):
    inset = max(3, int(10 * scale))

    rank_font = load_font(
        max(9, int(27 * scale)),
        True,
    )

    suit_font = load_font(
        max(9, int(29 * scale)),
        True,
    )

    corner_width = min(
        width - 4,
        max(14, int(48 * scale)),
    )

    corner_height = min(
        height - 4,
        max(22, int(75 * scale)),
    )

    corner = Image.new(
        "RGBA",
        (corner_width, corner_height),
        (0, 0, 0, 0),
    )

    corner_draw = ImageDraw.Draw(corner)

    corner_draw.text(
        (0, 0),
        str(rank),
        font=rank_font,
        fill=color,
    )

    rank_box = corner_draw.textbbox(
        (0, 0),
        str(rank),
        font=rank_font,
    )

    rank_height = rank_box[3] - rank_box[1]

    corner_draw.text(
        (
            1,
            rank_height + max(1, int(2 * scale)),
        ),
        suit,
        font=suit_font,
        fill=color,
    )

    draw._image.paste(
        corner,
        (x + inset, y + inset),
        corner,
    )

    bottom_corner = corner.rotate(
        180,
        expand=False,
    )

    draw._image.paste(
        bottom_corner,
        (
            x + width - inset - corner_width,
            y + height - inset - corner_height,
        ),
        bottom_corner,
    )


def draw_card(draw, x, y, card, scale=1.0, hidden=False):
    width = max(1, int(116 * scale))
    height = max(1, int(162 * scale))
    radius = max(3, int(9 * scale))

    rounded(
        draw,
        (
            x + max(1, int(5 * scale)),
            y + max(1, int(6 * scale)),
            x + width + max(1, int(5 * scale)),
            y + height + max(1, int(6 * scale)),
        ),
        radius,
        (12, 54, 31),
    )

    if hidden:
        rounded(
            draw,
            (x, y, x + width, y + height),
            radius,
            (12, 62, 57),
            outline=GOLD,
            width=max(1, int(3 * scale)),
        )

        inset = max(3, int(9 * scale))

        rounded(
            draw,
            (
                x + inset,
                y + inset,
                x + width - inset,
                y + height - inset,
            ),
            max(2, int(6 * scale)),
            (17, 79, 61),
            outline=(44, 175, 140),
            width=max(1, int(2 * scale)),
        )

        centered(
            draw,
            x + width // 2,
            y + height // 2 - int(25 * scale),
            "ONYX",
            load_font(max(10, int(25 * scale)), True),
            GOLD_LIGHT,
        )

        centered(
            draw,
            x + width // 2,
            y + height // 2 + int(15 * scale),
            "◆",
            load_font(max(12, int(39 * scale)), True),
            WHITE,
        )

        return width, height

    rank, _value, suit = card
    color = RED if suit in ("♥", "♦") else BLACK

    rounded(
        draw,
        (x, y, x + width, y + height),
        radius,
        CARD_WHITE,
        outline=(219, 216, 204),
        width=max(1, int(2 * scale)),
    )

    draw_card_corners(
        draw,
        x,
        y,
        width,
        height,
        rank,
        suit,
        scale,
        color,
    )

    center_font = load_font(
        max(18, int(76 * scale)),
        True,
    )

    box = draw.textbbox(
        (0, 0),
        suit,
        font=center_font,
    )

    suit_width = box[2] - box[0]
    suit_height = box[3] - box[1]

    center_x = x + (width - suit_width) / 2
    center_y = y + (height - suit_height) / 2

    draw.text(
        (
            center_x,
            center_y - int(3 * scale),
        ),
        suit,
        font=center_font,
        fill=color,
    )

    return width, height


def calculate_card_scale(cards, maximum_width, preferred=1.25):
    if not cards:
        return preferred

    gap_base = 15

    available = (
        maximum_width
        - max(0, len(cards) - 1) * gap_base * preferred
    )

    scale_for_width = available / (
        len(cards) * 116
    )

    return max(
        0.32,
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
        return preferred_scale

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
        (SAFE_LEFT, 95),
        "DEALER",
        font=FONT_LABEL,
        fill=WHITE,
    )

    total = (
        str(hand_total(dealer))
        if reveal
        else "?"
    )

    right_aligned(
        draw,
        SAFE_RIGHT,
        91,
        total,
        FONT_TOTAL,
        GOLD_LIGHT,
    )

    draw_card_row(
        draw,
        dealer,
        y=145,
        preferred_scale=1.25,
        hide_second=not reveal,
        center_x=WIDTH // 2,
        maximum_width=730,
    )


def draw_player_hand(
    draw,
    hand,
    index,
    active_hand,
    result,
    center_x,
    label_x,
    total_right,
    label_y,
    card_y,
    card_scale,
    maximum_width,
):
    """Draw one independent player hand inside its own panel."""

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

    count_label = f"PLAYER HAND {index + 1}"

    if len(hand.get("cards", [])) >= 0:
        label = "PLAYER" if index == -1 else count_label
    else:
        label = count_label

    if active:
        rounded(
            draw,
            (
                label_x - 8,
                label_y - 5,
                label_x + 230,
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

    right_aligned(
        draw,
        total_right,
        label_y - 3,
        str(total),
        FONT_TOTAL,
        GOLD_LIGHT if active else WHITE,
    )

    scale = draw_card_row(
        draw,
        cards,
        y=card_y,
        preferred_scale=card_scale,
        center_x=center_x,
        maximum_width=maximum_width,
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
        card_height = int(162 * scale)

        status_y = min(
            HEIGHT - 30,
            card_y + card_height + 9,
        )

        centered(
            draw,
            center_x,
            status_y,
            status_text,
            FONT_SMALL,
            status_color,
        )


def draw_player(draw, hands, active_hand, result):
    """Render every player hand without overlapping other hands."""

    if not hands:
        return

    count = len(hands)

    # ONE HAND: Full-width layout.
    if count == 1:
        hand = hands[0]

        draw_player_hand(
            draw=draw,
            hand=hand,
            index=-1,
            active_hand=active_hand,
            result=result,
            center_x=WIDTH // 2,
            label_x=SAFE_LEFT,
            total_right=SAFE_RIGHT,
            label_y=490,
            card_y=535,
            card_scale=1.25,
            maximum_width=730,
        )

        return

    # TWO HANDS: Side-by-side layout.
    if count == 2:
        positions = [
            {
                "center": 275,
                "label": 65,
                "right": 475,
            },
            {
                "center": 725,
                "label": 515,
                "right": 925,
            },
        ]

        for index, hand in enumerate(hands):
            pos = positions[index]

            draw_player_hand(
                draw=draw,
                hand=hand,
                index=index,
                active_hand=active_hand,
                result=result,
                center_x=pos["center"],
                label_x=pos["label"],
                total_right=pos["right"],
                label_y=490,
                card_y=535,
                card_scale=0.77,
                maximum_width=350,
            )

        return

    # THREE OR FOUR HANDS:
    # A dedicated 2x2 grid prevents split hands from covering each other.
    #
    # HAND 1        HAND 2
    #
    # HAND 3        HAND 4

    positions = [
        {
            "center": 275,
            "label": 65,
            "right": 475,
            "label_y": 465,
            "card_y": 505,
        },
        {
            "center": 725,
            "label": 515,
            "right": 925,
            "label_y": 465,
            "card_y": 505,
        },
        {
            "center": 275,
            "label": 65,
            "right": 475,
            "label_y": 665,
            "card_y": 705,
        },
        {
            "center": 725,
            "label": 515,
            "right": 925,
            "label_y": 665,
            "card_y": 705,
        },
    ]

    for index, hand in enumerate(hands):
        if index >= len(positions):
            break

        pos = positions[index]

        draw_player_hand(
            draw=draw,
            hand=hand,
            index=index,
            active_hand=active_hand,
            result=result,
            center_x=pos["center"],
            label_x=pos["label"],
            total_right=pos["right"],
            label_y=pos["label_y"],
            card_y=pos["card_y"],
            card_scale=0.55,
            maximum_width=350,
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

    draw_brand(draw, wager, streak)
    draw_dealer(draw, dealer, reveal)
    draw_banner(draw)
    draw_player(draw, hands, active_hand, result)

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
