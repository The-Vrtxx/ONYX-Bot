
"""ONYX community achievements — 11 total.

All metrics are maintained by cogs.achievements.engine.
"""

COMMUNITY_ACHIEVEMENTS = {
    # Message milestones
    "hello_there": dict(
        name="Hello There",
        description="Send your first message in an ONYX server.",
        tier="Bronze",
        icon="👋",
        metric="messages",
        target=1,
        reward=0,
    ),
    "familiar_face": dict(
        name="Familiar Face",
        description="Send 100 messages in ONYX servers.",
        tier="Bronze",
        icon="💬",
        metric="messages",
        target=100,
        reward=0,
    ),
    "conversation_starter": dict(
        name="Conversation Starter",
        description="Use 10 different ONYX commands.",
        tier="Silver",
        icon="🗣️",
        metric="unique_commands",
        target=10,
        reward=0,
    ),
    "regular_around_here": dict(
        name="Regular Around Here",
        description="Send 1,000 messages in ONYX servers.",
        tier="Gold",
        icon="🏡",
        metric="messages",
        target=1000,
        reward=0,
    ),
    "community_voice": dict(
        name="Community Voice",
        description="Send 5,000 messages in ONYX servers.",
        tier="Diamond",
        icon="📢",
        metric="messages",
        target=5000,
        reward=0,
    ),

    # Community participation
    "social_butterfly": dict(
        name="Social Butterfly",
        description="Participate in 5 different ONYX servers.",
        tier="Gold",
        icon="🦋",
        metric="active_guilds",
        target=5,
        reward=0,
    ),
    "well_connected": dict(
        name="Well Connected",
        description="Participate in 3 different ONYX servers.",
        tier="Silver",
        icon="🌐",
        metric="active_guilds",
        target=3,
        reward=0,
    ),
    "community_explorer": dict(
        name="Community Explorer",
        description="Participate in 10 different ONYX servers.",
        tier="Diamond",
        icon="🧭",
        metric="active_guilds",
        target=10,
        reward=0,
    ),

    # Consistent activity
    "night_owl": dict(
        name="Night Owl",
        description="Be active on 10 different UTC calendar days.",
        tier="Silver",
        icon="🦉",
        metric="active_days",
        target=10,
        reward=0,
    ),
    "familiar_presence": dict(
        name="Familiar Presence",
        description="Be active on 30 different UTC calendar days.",
        tier="Gold",
        icon="📅",
        metric="active_days",
        target=30,
        reward=0,
    ),
    "community_pillar": dict(
        name="Community Pillar",
        description="Be active on 100 different UTC calendar days.",
        tier="Diamond",
        icon="🏛️",
        metric="active_days",
        target=100,
        reward=0,
    ),
}
