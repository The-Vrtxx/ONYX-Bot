
"""Database catalog seed for ONYX achievement #101 rewards."""

ABSOLUTE_ASSETS = (
    {
        "asset_id": "achievement_absolute_emblem",
        "category": "emblem",
        "item_id": "absolute_emblem",
        "display_name": "The Absolute Emblem",
        "description": "Exclusive emblem for completing all 100 ONYX achievements.",
    },
    {
        "asset_id": "achievement_absolute_aura",
        "category": "effect",
        "item_id": "absolute_aura",
        "display_name": "The Absolute Aura",
        "description": "Exclusive effect for completing all 100 ONYX achievements.",
    },
    {
        "asset_id": "achievement_absolute_badge",
        "category": "badge",
        "item_id": "absolute_badge",
        "display_name": "The Absolute Badge",
        "description": "Exclusive badge for completing all 100 ONYX achievements.",
    },
}


async def ensure_absolute_assets(pool):
    """Register #101 rewards without overwriting existing asset records."""

    for asset in ABSOLUTE_ASSETS:
        await pool.execute(
            """
            INSERT INTO onyx_asset_catalog (
                asset_id,
                category,
                item_id,
                display_name,
                description,
                price_tokens,
                rarity,
                image_url,
                is_active,
                is_shop_item,
                sort_order,
                version,
                metadata_json
            )
            VALUES (
                $1, $2, $3, $4, $5,
                0, 'Mythic', NULL,
                1, 0, 0, 1,
                '{"achievement_id":"absolute_101","purchasable":false}'::jsonb
            )
            ON CONFLICT (category, item_id) DO NOTHING
            """,
            asset["asset_id"],
            asset["category"],
            asset["item_id"],
            asset["display_name"],
            asset["description"],
        )
