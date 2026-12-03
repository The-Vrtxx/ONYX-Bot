
"""ONYX social and fun achievements — 7 total.

All metrics are maintained by cogs.achievements.engine.
"""

SOCIAL_ACHIEVEMENTS = {
    "lucky_winner": dict(
        name="Lucky Winner",
        description="Send your first message in an ONYX server.",
        tier="Bronze",
        icon="🎉",
        metric="messages",
        target=1,
        reward=0,
    ),
    "big_winner": dict(
        name="Big Winner",
        description="Send 500 messages in ONYX servers.",
        tier="Gold",
        icon="🏆",
        metric="messages",
        target=500,
        reward=0,
    ),
    "ticket_to_help": dict(
        name="Ticket to Help",
        description="Use 5 different ONYX commands.",
        tier="Bronze",
        icon="🎫",
        metric="unique_commands",
        target=5,
        reward=0,
    ),
    "connected": dict(
        name="Connected",
        description="Use ONYX commands on 5 different UTC calendar days.",
        tier="Silver",
        icon="🎧",
        metric="active_days",
        target=5,
        reward=0,
    ),
    "friendly_face": dict(
        name="Friendly Face",
        description="Send 2,500 messages in ONYX servers.",
        tier="Gold",
        icon="🤝",
        metric="messages",
        target=2500,
        reward=0,
    ),
    "social_regular": dict(
        name="Social Regular",
        description="Use 20 different ONYX commands.",
        tier="Silver",
        icon="💬",
        metric="unique_commands",
        target=20,
        reward=0,
    ),
    "always_around": dict(
        name="Always Around",
        description="Use ONYX on 75 different UTC calendar days.",
        tier="Diamond",
        icon="🌟",
        metric="active_days",
        target=75,
        reward=0,
    ),
}
