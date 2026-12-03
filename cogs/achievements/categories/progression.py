
"""ONYX progression achievements — 8 total.

Level and prestige metrics are updated through record_level()
in cogs.achievements.engine.
"""

PROGRESSION_ACHIEVEMENTS = {
    "level_five": dict(
        name="Level Five",
        description="Reach Level 5.",
        tier="Bronze",
        icon="📈",
        metric="level",
        target=5,
        reward=0,
    ),
    "rising_star": dict(
        name="Rising Star",
        description="Reach Level 10.",
        tier="Silver",
        icon="🌟",
        metric="level",
        target=10,
        reward=0,
    ),
    "dedicated_member": dict(
        name="Dedicated Member",
        description="Reach Level 25.",
        tier="Gold",
        icon="🏅",
        metric="level",
        target=25,
        reward=0,
    ),
    "community_veteran": dict(
        name="Community Veteran",
        description="Reach Level 50.",
        tier="Diamond",
        icon="🏆",
        metric="level",
        target=50,
        reward=0,
    ),
    "prestige_bound": dict(
        name="Prestige Bound",
        description="Reach your first Prestige.",
        tier="Diamond",
        icon="💠",
        metric="prestige",
        target=1,
        reward=0,
    ),
    "level_seventy_five": dict(
        name="Veteran Climber",
        description="Reach Level 75.",
        tier="Diamond",
        icon="🧗",
        metric="level",
        target=75,
        reward=0,
    ),
    "level_one_hundred": dict(
        name="Century Club",
        description="Reach Level 100.",
        tier="Diamond",
        icon="💯",
        metric="level",
        target=100,
        reward=0,
    ),
    "prestige_five": dict(
        name="Prestige Elite",
        description="Reach Prestige 5.",
        tier="Diamond",
        icon="👑",
        metric="prestige",
        target=5,
        reward=0,
    ),
}
