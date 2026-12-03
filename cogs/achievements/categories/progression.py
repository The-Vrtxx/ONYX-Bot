
"""ONYX progression achievements — 8 total.

Normal levels cap at 60. Prestige milestones provide the remaining
long-term progression achievements through Prestige 10.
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
    "prestige_vanguard": dict(
        name="Prestige Vanguard",
        description="Reach Prestige 3.",
        tier="Diamond",
        icon="⚔️",
        metric="prestige",
        target=3,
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
    "prestige_ten": dict(
        name="Prestige Ascendant",
        description="Reach Prestige 10 and unlock Prestige Master.",
        tier="Diamond",
        icon="💎",
        metric="prestige",
        target=10,
        reward=0,
    ),
}
