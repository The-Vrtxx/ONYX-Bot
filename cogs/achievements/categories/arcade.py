
"""ONYX arcade achievements — 40 total.

All metrics used here are recorded by arcade_bridge.py.
Win-streak achievements rely on the bridge excluding Crash from streaks.
"""

def A(name, description, tier, icon, metric, target, reward=0, **extra):
    return {
        "name": name,
        "description": description,
        "tier": tier,
        "icon": icon,
        "metric": metric,
        "target": target,
        "reward": reward,
        **extra,
    }


ARCADE_ACHIEVEMENTS = {
    # BRONZE — Getting started
    "first_steps": A("First Steps", "Complete your first arcade game.", "Bronze", "🎮", "arcade_games", 1, 250),
    "taste_of_victory": A("Taste of Victory", "Win your first arcade game.", "Bronze", "🥇", "arcade_wins", 1, 500),
    "regular_player": A("Regular Player", "Complete 10 arcade games.", "Bronze", "🕹️", "arcade_games", 10, 1000),
    "variety_player": A("Variety Player", "Play 3 different arcade games.", "Bronze", "🎲", "arcade_unique_games", 3, 1000),
    "first_fortune": A("First Fortune", "Receive a return of 5,000 Credits or more.", "Bronze", "💰", "arcade_biggest_return", 5000, 1000),
    "lucky_seven": A("Lucky Seven", "Win 7 arcade games.", "Bronze", "🍀", "arcade_wins", 7, 1500),
    "getting_warmed_up": A("Getting Warmed Up", "Complete 25 arcade games.", "Bronze", "🔥", "arcade_games", 25, 1500),
    "small_fortune": A("Small Fortune", "Receive 25,000 Credits in total arcade payouts.", "Bronze", "💵", "arcade_total_payout", 25000, 1500),

    # SILVER — Regular play
    "arcade_veteran": A("Arcade Veteran", "Complete 100 arcade games.", "Silver", "🏆", "arcade_games", 100, 5000),
    "winning_habit": A("Winning Habit", "Win 25 arcade games.", "Silver", "🌟", "arcade_wins", 25, 2500),
    "high_roller": A("High Roller", "Wager 100,000 Credits cumulatively.", "Silver", "💎", "arcade_wagered", 100000, 2500),
    "game_collector": A("Game Collector", "Play all 8 casino games.", "Silver", "🎯", "arcade_unique_games", 8, 5000),
    "big_payday": A("Big Payday", "Receive a return of 50,000 Credits or more.", "Silver", "💵", "arcade_biggest_return", 50000, 5000),
    "hot_streak": A("Hot Streak", "Win 5 eligible arcade games in a row.", "Silver", "🔥", "arcade_best_win_streak", 5, 3000, title="On Fire"),
    "versatile_victor": A("Versatile Victor", "Win at least once in 4 different arcade games.", "Silver", "🧭", "arcade_unique_won_games", 4, 4000, title="Versatile"),
    "double_or_nothing": A("Double or Nothing", "Receive a payout at least twice your wager in one round.", "Silver", "✌️", "arcade_best_payout_multiplier_x100", 200, 3000, title="Double Down"),
    "payout_pro": A("Payout Pro", "Receive 100,000 Credits in total arcade payouts.", "Silver", "💸", "arcade_total_payout", 100000, 4000),
    "dedicated_player": A("Dedicated Player", "Complete 250 arcade games.", "Silver", "🎮", "arcade_games", 250, 6000),
    "serious_stakes": A("Serious Stakes", "Wager 250,000 Credits cumulatively.", "Silver", "💳", "arcade_wagered", 250000, 5000),

    # GOLD — Experienced players
    "arcade_legend": A("Arcade Legend", "Complete 500 arcade games.", "Gold", "👑", "arcade_games", 500, 15000),
    "unstoppable": A("Unstoppable", "Win 100 arcade games.", "Gold", "🔥", "arcade_wins", 100, 15000),
    "millionaire_gambler": A("Millionaire Gambler", "Wager 1,000,000 Credits cumulatively.", "Gold", "💠", "arcade_wagered", 1000000, 10000),
    "master_collector": A("Master Collector", "Win at least once in all 8 casino games.", "Gold", "🏅", "arcade_unique_won_games", 8, 20000),
    "massive_payday": A("Massive Payday", "Receive a return of 250,000 Credits or more.", "Gold", "💸", "arcade_biggest_return", 250000, 25000),
    "on_a_roll": A("On a Roll", "Win 10 eligible arcade games in a row.", "Gold", "🎳", "arcade_best_win_streak", 10, 10000, title="Unstoppable"),
    "comeback_kid": A("Comeback Kid", "Win after 5 consecutive arcade losses.", "Gold", "🦾", "arcade_comeback_wins", 1, 7500, title="Comeback Kid"),
    "big_spender": A("Big Spender", "Wager 500,000 Credits cumulatively.", "Gold", "💳", "arcade_wagered", 500000, 7500, title="Big Spender"),
    "fortune_hunter": A("Fortune Hunter", "Receive 1,000,000 Credits in total arcade payouts.", "Gold", "🗺️", "arcade_total_payout", 1000000, 25000, title="Fortune Hunter"),
    "payout_machine": A("Payout Machine", "Receive a single return of 500,000 Credits or more.", "Gold", "🏦", "arcade_biggest_return", 500000, 30000),
    "winning_machine": A("Winning Machine", "Win 250 arcade games.", "Gold", "⚔️", "arcade_wins", 250, 20000),

    # DIAMOND — Long-term milestones
    "onyx_immortal": A("ONYX Immortal", "Complete 2,500 arcade games.", "Diamond", "⚜️", "arcade_games", 2500, 50000),
    "perfect_dedication": A("Perfect Dedication", "Win 500 arcade games.", "Diamond", "💫", "arcade_wins", 500, 50000),
    "billionaires_path": A("Billionaire's Path", "Wager 10,000,000 Credits cumulatively.", "Diamond", "💎", "arcade_wagered", 10000000, 75000),
    "ultimate_collector": A("The Ultimate Collector", "Win 100 times and win in all 8 casino games.", "Diamond", "🏆", "arcade_wins", 100, 100000, extra_metric="arcade_unique_won_games", extra_target=8),
    "legendary_fortune": A("Legendary Fortune", "Receive a return of 1,000,000 Credits or more.", "Diamond", "🌌", "arcade_biggest_return", 1000000, 150000),
    "streak_master": A("Streak Master", "Reach a 10-win streak in eligible arcade games.", "Diamond", "👑", "arcade_best_win_streak", 10, 20000, title="Streak Master"),
    "arcade_champion": A("Arcade Champion", "Complete 5,000 arcade games.", "Diamond", "🏅", "arcade_games", 5000, 100000),
    "fortune_legend": A("Fortune Legend", "Receive 5,000,000 Credits in total arcade payouts.", "Diamond", "🌠", "arcade_total_payout", 5000000, 100000),
    "unstoppable_force": A("Unstoppable Force", "Win 1,000 arcade games.", "Diamond", "🛡️", "arcade_wins", 1000, 125000),
    "the_highest_stakes": A("The Highest Stakes", "Wager 50,000,000 Credits cumulatively.", "Diamond", "💎", "arcade_wagered", 50000000, 200000),
}
