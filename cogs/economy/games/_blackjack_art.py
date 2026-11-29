
"""Generate clean, enlarged ONYX Blackjack table artwork."""

from io import BytesIO

import discord
from PIL import Image, ImageDraw, ImageFont


WIDTH = 1200
HEIGHT = 800

BG_TOP = (7, 16, 29)
BG_BOTTOM = (12, 32, 46)

TEAL = (0, 220, 195)
WHITE = (242, 247, 250)
MUTED = (145, 169, 185)
RED = (218, 65, 82)

CARD_BACK = (14, 39, 59)
CARD_WHITE = (250, 251, 252)
CARD_BORDER = (211, 224, 231)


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


FONT_SMALL = load_font(21)
FONT_MEDIUM = load_font(27, True)
FONT_HEADER = load_font(38, True)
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


def draw_gradient(image):
    pixels = image.load()

    for y in range(HEIGHT):
        ratio = y / max(HEIGHT - 1, 1)

        color = tuple(
            int(
                BG_TOP[channel] * (1 - ratio)
                + BG_BOTTOM[channel] * ratio
            )
            for channel in range(3)
        )

        for x in range(WIDTH):
            pixels[x, y] = color


def draw_card(draw, x, y, card=None, hidden=False, scale=1.0):
    width = int(140 * scale)
    height = int(190 * scale)

    rounded(
        draw,
        (
            x + 5,
            y + 7,
            x + width + 5,
            y + height + 7,
        ),
        int(13 * scale),
        (2, 7, 14),
    )

    if hidden:
        rounded(
            draw,
            (x, y, x + width, y + height),
            int(13 * scale),
            CARD_BACK,
            outline=TEAL,
            width=max(2, int(3 * scale)),
        )

        inner = (
            x + int(11 * scale),
            y + int(11 * scale),
            x + width - int(11 * scale),
            y + height - int(11 * scale),
        )

        rounded(
            draw,
            inner,
            int(8 * scale),
            (11, 31, 49),
            outline=(48, 102, 122),
            width=2,
        )

        label = "ONYX"
        box = draw.textbbox((0, 0), label, font=FONT_MEDIUM)
        text_width = box[2] - box[0]

        draw.text(
            (
                x + (width - text_width) / 2,
                y + height / 2 - 15,
            ),
            label,
            font=FONT_MEDIUM,
            fill=TEAL,
        )

        return width, height

    rank, _value, suit = card
    color = RED if suit in ("♥", "♦") else (20, 34, 48)

    rounded(
        draw,
        (x, y, x + width, y + height),
        int(13 * scale),
        CARD_WHITE,
        outline=CARD_BORDER,
        width=2,
    )

    # Top-left rank and suit
    draw.text(
        (x + 12 * scale, y + 5 * scale),
        str(rank),
        font=FONT_CARD,
        fill=color,
    )

    draw.text(
        (x + 13 * scale, y + 53 * scale),
        suit,
        font=FONT_SUIT,
        fill=color,
    )

    # Large centered suit
    suit_box = draw.textbbox((0, 0), suit, font=FONT_SUIT)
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

    # Bottom-right rank
    rank_box = draw.textbbox((0, 0), str(rank), font=FONT_CARD)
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


def draw_panel(draw, x, y, width, height, active=False):
    rounded(
        draw,
        (x, y, x + width, y + height),
        20,
        (10, 25, 40),
        outline=TEAL if active else (39, 68, 87),
        width=3 if active else 2,
    )


def draw_cards_row(
    draw,
    cards,
    x,
    y,
    max_width,
    scale,
    hide_second=False,
):
    card_width = int(140 * scale)
    gap = int(13 * scale)

    max_cards = max(
        1,
        int((max_width + gap) // (card_width + gap)),
    )

    for index, card in enumerate(cards[:max_cards]):
        hidden = hide_second and index == 1

        draw_card(
            draw,
            x + index * (card_width + gap),
            y,
            card=card,
            hidden=hidden,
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


def render_blackjack_table(
    dealer,
    hands,
    active_hand=0,
    reveal=False,
    wager=0,
    result="",
    streak=False,
):
    """Return a Discord File containing the ONYX Blackjack table."""

    image = Image.new("RGB", (WIDTH, HEIGHT))
    draw_gradient(image)

    draw = ImageDraw.Draw(image)

    # -----------------------------------------------------
    # HEADER
    # -----------------------------------------------------

    draw.text(
        (42, 24),
        "ONYX",
        font=FONT_HEADER,
        fill=TEAL,
    )

    draw.text(
        (185, 32),
        "BLACKJACK",
        font=FONT_MEDIUM,
        fill=WHITE,
    )

    wager_text = f"{int(wager):,} CREDITS"
    wager_box = draw.textbbox(
        (0, 0),
        wager_text,
        font=FONT_SMALL,
    )
    wager_width = wager_box[2] - wager_box[0]

    rounded(
        draw,
        (WIDTH - 340, 23, WIDTH - 38, 82),
        16,
        (15, 39, 55),
        outline=(38, 94, 113),
        width=2,
    )

    draw.text(
        (
            WIDTH - 320,
            42,
        ),
        "BET",
        font=FONT_SMALL,
        fill=MUTED,
    )

    draw.text(
        (
            WIDTH - 70 - wager_width,
            42,
        ),
        wager_text,
        font=FONT_SMALL,
        fill=TEAL,
    )

    # -----------------------------------------------------
    # DEALER
    # -----------------------------------------------------

    dealer_y = 105
    dealer_height = 260

    draw_panel(
        draw,
        35,
        dealer_y,
        WIDTH - 70,
        dealer_height,
    )

    draw.text(
        (62, dealer_y + 18),
        "DEALER",
        font=FONT_MEDIUM,
        fill=WHITE,
    )

    dealer_status = (
        "REVEALED"
        if reveal
        else "HIDDEN"
    )

    status_box = draw.textbbox(
        (0, 0),
        dealer_status,
        font=FONT_SMALL,
    )
    status_width = status_box[2] - status_box[0]

    draw.text(
        (
            WIDTH - 65 - status_width,
            dealer_y + 23,
        ),
        dealer_status,
        font=FONT_SMALL,
        fill=MUTED,
    )

    draw_cards_row(
        draw,
        dealer[:8],
        x=65,
        y=dealer_y + 62,
        max_width=WIDTH - 135,
        scale=0.91,
        hide_second=not reveal,
    )

    # -----------------------------------------------------
    # PLAYER HANDS
    # -----------------------------------------------------

    player_top = 390
    bottom_margin = 55
    available_height = HEIGHT - player_top - bottom_margin

    hand_count = max(1, len(hands))
    columns = 2 if hand_count > 1 else 1
    rows = (hand_count + columns - 1) // columns

    gap_x = 18
    gap_y = 15

    panel_x = 35
    panel_width = (
        WIDTH - 70 - gap_x * (columns - 1)
    ) // columns

    panel_height = (
        available_height - gap_y * (rows - 1)
    ) // rows

    for index, hand in enumerate(hands):
        column = index % columns
        row = index // columns

        x = panel_x + column * (panel_width + gap_x)
        y = player_top + row * (panel_height + gap_y)

        active = (
            index == active_hand
            and not hand.get("finished", False)
            and not result
        )

        draw_panel(
            draw,
            x,
            y,
            panel_width,
            panel_height,
            active=active,
        )

        # Minimal hand label
        label = (
            "PLAYER"
            if hand_count == 1
            else f"HAND {index + 1}"
        )

        draw.text(
            (x + 20, y + 13),
            label,
            font=FONT_MEDIUM,
            fill=TEAL if active else WHITE,
        )

        # Total, aligned to the upper-right
        total_text = str(hand.get("total", 0))

        total_box = draw.textbbox(
            (0, 0),
            total_text,
            font=FONT_HEADER,
        )
        total_width = total_box[2] - total_box[0]

        draw.text(
            (
                x + panel_width - total_width - 22,
                y + 8,
            ),
            total_text,
            font=FONT_HEADER,
            fill=TEAL if active else WHITE,
        )

        # Larger cards, with space reserved for the total
        cards = hand.get("cards", [])

        card_area_width = panel_width - 45

        scale = (
            0.82
            if columns == 2
            else 0.94
        )

        if len(cards) >= 5:
            scale *= 0.88

        draw_cards_row(
            draw,
            cards,
            x + 20,
            y + 60,
            max_width=card_area_width,
            scale=scale,
        )

        # Small result indicator only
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
                else MUTED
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
                    x + 22,
                    y + panel_height - 32,
                ),
                status_text,
                font=FONT_SMALL,
                fill=status_color,
            )

    # -----------------------------------------------------
    # SMALL FOOTER
    # -----------------------------------------------------

    if streak:
        footer = "STREAK ROUND"
        footer_color = TEAL
    else:
        footer = "ONYX CASINO"
        footer_color = MUTED

    footer_box = draw.textbbox(
        (0, 0),
        footer,
        font=FONT_SMALL,
    )
    footer_width = footer_box[2] - footer_box[0]

    draw.text(
        (
            (WIDTH - footer_width) / 2,
            HEIGHT - 30,
        ),
        footer,
        font=FONT_SMALL,
        fill=footer_color,
    )

    # -----------------------------------------------------
    # RESULT: NO LARGE OVERLAY
    # -----------------------------------------------------

    # Results stay in the hand panel rather than covering
    # the cards with a large text box.

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)

    return discord.File(
        output,
        filename="onyx_blackjack.png",
    )
