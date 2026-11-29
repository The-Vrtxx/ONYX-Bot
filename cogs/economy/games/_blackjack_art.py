
"""Generate graphical ONYX Blackjack table artwork."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont


WIDTH = 1100
HEIGHT = 820

BG_TOP = (8, 18, 32)
BG_BOTTOM = (13, 35, 49)
TEAL = (0, 220, 195)
WHITE = (242, 247, 250)
MUTED = (157, 180, 195)
RED = (220, 75, 90)
CARD_BACK = (18, 43, 65)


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
FONT_LARGE = load_font(38, True)
FONT_CARD = load_font(34, True)
FONT_SUIT = load_font(42)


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
    width = int(112 * scale)
    height = int(154 * scale)

    rounded(
        draw,
        (x + 5, y + 7, x + width + 5, y + height + 7),
        int(13 * scale),
        (3, 9, 17),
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
            x + int(10 * scale),
            y + int(10 * scale),
            x + width - int(10 * scale),
            y + height - int(10 * scale),
        )

        rounded(
            draw,
            inner,
            int(8 * scale),
            (13, 34, 54),
            outline=(55, 104, 123),
            width=2,
        )

        label = "ONYX"
        box = draw.textbbox((0, 0), label, font=FONT_MEDIUM)
        text_width = box[2] - box[0]

        draw.text(
            (x + (width - text_width) / 2, y + height / 2 - 15),
            label,
            font=FONT_MEDIUM,
            fill=TEAL,
        )

        return width, height

    rank, _value, suit = card
    color = RED if suit in ("♥", "♦") else (22, 34, 47)

    rounded(
        draw,
        (x, y, x + width, y + height),
        int(13 * scale),
        (247, 249, 250),
        outline=(215, 225, 230),
        width=2,
    )

    draw.text(
        (x + 11 * scale, y + 7 * scale),
        str(rank),
        font=FONT_CARD,
        fill=color,
    )

    draw.text(
        (x + 11 * scale, y + 43 * scale),
        suit,
        font=FONT_SUIT,
        fill=color,
    )

    suit_box = draw.textbbox((0, 0), suit, font=FONT_SUIT)
    suit_width = suit_box[2] - suit_box[0]
    suit_height = suit_box[3] - suit_box[1]

    draw.text(
        (
            x + (width - suit_width) / 2,
            y + (height - suit_height) / 2 - 3,
        ),
        suit,
        font=FONT_SUIT,
        fill=color,
    )

    rank_box = draw.textbbox((0, 0), str(rank), font=FONT_CARD)
    rank_width = rank_box[2] - rank_box[0]

    draw.text(
        (
            x + width - rank_width - 11 * scale,
            y + height - 43 * scale,
        ),
        str(rank),
        font=FONT_CARD,
        fill=color,
    )

    return width, height


def draw_section(draw, x, y, width, height, title, active=False):
    border = TEAL if active else (43, 72, 91)
    fill = (13, 31, 47) if active else (11, 26, 41)

    rounded(
        draw,
        (x, y, x + width, y + height),
        18,
        fill,
        outline=border,
        width=3 if active else 2,
    )

    draw.text(
        (x + 22, y + 15),
        title,
        font=FONT_MEDIUM,
        fill=TEAL if active else WHITE,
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
    """Return a Discord File containing the current blackjack table."""

    image = Image.new("RGB", (WIDTH, HEIGHT))
    draw_gradient(image)

    draw = ImageDraw.Draw(image)

    # Header
    draw.text(
        (48, 28),
        "ONYX",
        font=FONT_LARGE,
        fill=TEAL,
    )

    draw.text(
        (190, 38),
        "CASINO  /  BLACKJACK",
        font=FONT_MEDIUM,
        fill=WHITE,
    )

    draw.text(
        (50, 91),
        "SIX-DECK SHOE",
        font=FONT_SMALL,
        fill=MUTED,
    )

    rounded(
        draw,
        (760, 30, 1050, 92),
        16,
        (16, 42, 59),
        outline=(38, 93, 111),
        width=2,
    )

    draw.text(
        (785, 47),
        f"WAGER  {int(wager):,} CREDITS",
        font=FONT_SMALL,
        fill=TEAL,
    )

    # Dealer panel
    draw_section(
        draw,
        42,
        132,
        1016,
        210,
        "DEALER",
    )

    draw.text(
        (825, 153),
        "REVEALED" if reveal else "HOLE CARD HIDDEN",
        font=FONT_SMALL,
        fill=MUTED,
    )

    card_x = 70
    card_y = 188

    for index, card in enumerate(dealer[:8]):
        hidden = not reveal and index == 1

        card_width, _ = draw_card(
            draw,
            card_x,
            card_y,
            card=card,
            hidden=hidden,
            scale=0.88,
        )

        card_x += card_width + 13

    # Player section
    draw.text(
        (48, 366),
        "PLAYER HANDS",
        font=FONT_MEDIUM,
        fill=WHITE,
    )

    draw.text(
        (820, 371),
        "ACTIVE HAND  •  TEAL",
        font=FONT_SMALL,
        fill=TEAL,
    )

    hand_count = max(1, len(hands))
    columns = 2 if hand_count > 1 else 1
    rows = (hand_count + columns - 1) // columns

    gap_x = 18
    gap_y = 18
    panel_x = 42
    panel_y = 415

    panel_width = (
        1016 - gap_x * (columns - 1)
    ) // columns

    available_height = (
        HEIGHT - panel_y - 62 - gap_y * (rows - 1)
    )

    panel_height = min(
        175,
        available_height // rows,
    )

    for index, hand in enumerate(hands):
        column = index % columns
        row = index // columns

        x = panel_x + column * (panel_width + gap_x)
        y = panel_y + row * (panel_height + gap_y)

        active = (
            index == active_hand
            and not hand.get("finished", False)
            and not result
        )

        title = (
            f"HAND {index + 1}  •  "
            f"{int(hand.get('bet', 0)):,} CREDITS"
        )

        draw_section(
            draw,
            x,
            y,
            panel_width,
            panel_height,
            title,
            active=active,
        )

        # Reserve a dedicated card area beneath the hand title.
        cards = hand.get("cards", [])
        card_x = x + 22
        card_y = y + 57

        scale = 0.53 if columns == 2 else 0.62
        card_gap = 9

        for card in cards[:8]:
            card_width, _ = draw_card(
                draw,
                card_x,
                card_y,
                card=card,
                scale=scale,
            )
            card_x += card_width + card_gap

        # Keep the hand total on the right, clear of the cards.
        hand_total = hand.get("total", 0)

        total_text = f"TOTAL  {hand_total}"
        total_box = draw.textbbox(
            (0, 0),
            total_text,
            font=FONT_SMALL,
        )
        total_width = total_box[2] - total_box[0]

        draw.text(
            (
                x + panel_width - total_width - 22,
                y + 64,
            ),
            total_text,
            font=FONT_SMALL,
            fill=TEAL if active else WHITE,
        )

        # Status is placed below the card area, not over the cards.
        status = hand.get("result")

        if status:
            status_text = str(status).upper()
        elif active:
            status_text = "YOUR MOVE"
        elif hand.get("finished"):
            status_text = "HAND COMPLETE"
        else:
            status_text = "WAITING"

        status_color = (
            TEAL
            if active or status in (
                "Win",
                "Natural Blackjack",
                "Push",
            )
            else MUTED
        )

        draw.text(
            (
                x + 22,
                y + panel_height - 34,
            ),
            status_text,
            font=FONT_SMALL,
            fill=status_color,
        )

    # Footer
    footer_y = HEIGHT - 32

    if streak:
        footer_text = (
            "STREAK ROUND  •  ORIGINAL STREAK POT AT RISK"
        )
        footer_color = TEAL
    else:
        footer_text = "ONYX CASINO  •  PLAY RESPONSIBLY"
        footer_color = MUTED

    draw.text(
        (48, footer_y - 2),
        footer_text,
        font=FONT_SMALL,
        fill=footer_color,
    )

    if result:
        overlay = Image.new(
            "RGBA",
            (WIDTH, HEIGHT),
            (0, 0, 0, 0),
        )
        overlay_draw = ImageDraw.Draw(overlay)

        rounded(
            overlay_draw,
            (170, 285, 930, 475),
            22,
            (5, 18, 30, 238),
            outline=TEAL,
            width=4,
        )

        overlay_draw.text(
            (205, 310),
            "ROUND COMPLETE",
            font=FONT_LARGE,
            fill=TEAL,
        )

        short_result = str(result).replace("\n", "  •  ")

        overlay_draw.text(
            (205, 380),
            short_result[:72],
            font=FONT_SMALL,
            fill=WHITE,
        )

        image = Image.alpha_composite(
            image.convert("RGBA"),
            overlay,
        ).convert("RGB")

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)

    import discord

    return discord.File(
        output,
        filename="onyx_blackjack.png",
    )
