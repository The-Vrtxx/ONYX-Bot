
"""ONYX exploration achievements — 9 total.

Metrics are maintained by cogs.achievements.engine.
"""

EXPLORATION_ACHIEVEMENTS = {
    "curious_mind": dict(
        name="Curious Mind",
        description="Use your first ONYX command.",
        tier="Bronze",
        icon="🔎",
        metric="commands",
        target=1,
        reward=0,
    ),
    "explorer": dict(
        name="Explorer",
        description="Use 25 different ONYX commands.",
        tier="Silver",
        icon="🧭",
        metric="unique_commands",
        target=25,
        reward=0,
    ),
    "power_user": dict(
        name="Power User",
        description="Use 100 different ONYX commands.",
        tier="Diamond",
        icon="⚡",
        metric="unique_commands",
        target=100,
        reward=0,
    ),
    "utility_belt": dict(
        name="Utility Belt",
        description="Use 10 different utility or fun commands.",
        tier="Silver",
        icon="🧰",
        metric="unique_utility_commands",
        target=10,
        reward=0,
    ),
    "onyx_insider": dict(
        name="ONYX Insider",
        description="Use ONYX on 30 different UTC calendar days.",
        tier="Gold",
        icon="🖤",
        metric="active_days",
        target=30,
        reward=0,
    ),
    "command_master": dict(
        name="Command Master",
        description="Use 50 different ONYX commands.",
        tier="Gold",
        icon="📚",
        metric="unique_commands",
        target=50,
        reward=0,
    ),
    "toolbox_expert": dict(
        name="Toolbox Expert",
        description="Use 25 different utility or fun commands.",
        tier="Gold",
        icon="🛠️",
        metric="unique_utility_commands",
        target=25,
        reward=0,
    ),
    "seasoned_explorer": dict(
        name="Seasoned Explorer",
        description="Use ONYX on 60 different UTC calendar days.",
        tier="Diamond",
        icon="🗺️",
        metric="active_days",
        target=60,
        reward=0,
    ),
    "command_legend": dict(
        name="Command Legend",
        description="Use 150 different ONYX commands.",
        tier="Diamond",
        icon="🌌",
        metric="unique_commands",
        target=150,
        reward=0,
    ),
}
