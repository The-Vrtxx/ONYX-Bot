
"""ONYX social and fun achievements — 7 total.

Event-specific metrics are recorded by the corresponding feature cogs.
"""

SOCIAL_ACHIEVEMENTS = {
    "lucky_winner": dict(
        name="Lucky Winner",
        description="Win your first ONYX giveaway.",
        tier="Bronze",
        icon="🎉",
        metric="giveaway_wins",
        target=1,
        reward=0,
    ),
    "big_winner": dict(
        name="Big Winner",
        description="Win 5 ONYX giveaways.",
        tier="Gold",
        icon="🏆",
        metric="giveaway_wins",
        target=5,
        reward=0,
    ),
    "ticket_to_help": dict(
        name="Ticket to Help",
        description="Open your first ONYX support ticket.",
        tier="Bronze",
        icon="🎫",
        metric="tickets_opened",
        target=1,
        reward=0,
    ),
    "connected": dict(
        name="Connected",
        description="Connect your Last.fm account to ONYX.",
        tier="Silver",
        icon="🎧",
        metric="lastfm_connected",
        target=1,
        reward=0,
    ),
    "friendly_face": dict(
        name="Friendly Face",
        description="Submit 5 reports through ONYX.",
        tier="Gold",
        icon="🤝",
        metric="reports_submitted",
        target=5,
        reward=0,
    ),
    "social_regular": dict(
        name="Social Regular",
        description="Vote in 10 ONYX polls.",
        tier="Silver",
        icon="💬",
        metric="poll_votes",
        target=10,
        reward=0,
    ),
    "always_around": dict(
        name="Always Around",
        description="Be active with ONYX on 75 different UTC calendar days.",
        tier="Diamond",
        icon="🌟",
        metric="active_days",
        target=75,
        reward=0,
    ),
}
