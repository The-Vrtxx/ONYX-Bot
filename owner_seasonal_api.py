
"""
Owner-only API for managing ONYX Seasonal Shop sections.
"""

import json
import re

from aiohttp import web


SECTION_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


async def ensure_seasonal_sections_table(pool):
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS onyx_seasonal_sections (
                section_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                sort_order INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def section_dict(row):
    return {
        "section_id": row["section_id"],
        "name": row["name"],
        "is_active": bool(row["is_active"]),
        "sort_order": int(row["sort_order"] or 0),
        "created_at": (
            row["created_at"].isoformat()
            if row["created_at"] else None
        ),
        "updated_at": (
            row["updated_at"].isoformat()
            if row["updated_at"] else None
        )
    }


def validate_section(data, creating=False):
    values = {}

    if creating or "section_id" in data:
        section_id = str(data.get("section_id", "")).strip().lower()

        if not SECTION_ID_RE.fullmatch(section_id):
            raise ValueError(
                "Section ID must use lowercase letters, numbers, "
                "underscores, or hyphens."
            )

        values["section_id"] = section_id

    if creating or "name" in data:
        name = str(data.get("name", "")).strip()

        if not name or len(name) > 60:
            raise ValueError(
                "Section name must be between 1 and 60 characters."
            )

        values["name"] = name

    if "is_active" in data:
        if not isinstance(data["is_active"], bool):
            raise ValueError("Section visibility must be true or false.")

        values["is_active"] = data["is_active"]

    if "sort_order" in data:
        try:
            sort_order = int(data["sort_order"])
        except (TypeError, ValueError):
            raise ValueError("Sort order must be a whole number.")

        if sort_order < -100000 or sort_order > 100000:
            raise ValueError("Sort order is outside the allowed range.")

        values["sort_order"] = sort_order

    return values


def register_seasonal_routes(app, require_owner):
    """Register owner-only Seasonal Shop section endpoints."""

    async def list_sections(request):
        await require_owner(request)
        await ensure_seasonal_sections_table(request.app["db"])

        async with request.app["db"].acquire() as conn:
            rows = await conn.fetch("""
                SELECT *
                FROM onyx_seasonal_sections
                ORDER BY sort_order, name
            """)

        return web.json_response({
            "sections": [section_dict(row) for row in rows]
        })

    async def create_section(request):
        await require_owner(request)
        await ensure_seasonal_sections_table(request.app["db"])

        try:
            body = await request.json()

            if not isinstance(body, dict):
                raise ValueError("Request body must be an object.")

            values = validate_section(body, creating=True)

        except (ValueError, TypeError) as exc:
            return web.json_response(
                {"error": str(exc)},
                status=400
            )
        except Exception:
            return web.json_response(
                {"error": "Invalid request body."},
                status=400
            )

        async with request.app["db"].acquire() as conn:
            try:
                row = await conn.fetchrow("""
                    INSERT INTO onyx_seasonal_sections (
                        section_id, name, is_active, sort_order
                    )
                    VALUES ($1, $2, TRUE, 0)
                    RETURNING *
                """,
                    values["section_id"],
                    values["name"]
                )
            except Exception as exc:
                if "unique" in str(exc).lower():
                    return web.json_response(
                        {"error": "That section ID already exists."},
                        status=409
                    )
                raise

        return web.json_response({
            "ok": True,
            "section": section_dict(row)
        }, status=201)

    async def update_section(request):
        await require_owner(request)
        await ensure_seasonal_sections_table(request.app["db"])

        section_id = request.match_info["section_id"]

        try:
            body = await request.json()

            if not isinstance(body, dict):
                raise ValueError("Request body must be an object.")

            allowed = {"name", "is_active", "sort_order"}
            unknown = set(body) - allowed

            if unknown:
                raise ValueError(
                    "Unsupported fields: " + ", ".join(sorted(unknown))
                )

            values = validate_section(body)

            if not values:
                raise ValueError("No section changes were supplied.")

        except (ValueError, TypeError) as exc:
            return web.json_response(
                {"error": str(exc)},
                status=400
            )
        except Exception:
            return web.json_response(
                {"error": "Invalid request body."},
                status=400
            )

        assignments = []
        params = []

        for field, value in values.items():
            params.append(value)
            assignments.append(f"{field}=${len(params)}")

        params.append(section_id)

        async with request.app["db"].acquire() as conn:
            row = await conn.fetchrow(
                "UPDATE onyx_seasonal_sections SET " +
                ", ".join(assignments) +
                f", updated_at=CURRENT_TIMESTAMP " +
                f"WHERE section_id=${len(params)} RETURNING *",
                *params
            )

        if row is None:
            return web.json_response(
                {"error": "Seasonal section not found."},
                status=404
            )

        return web.json_response({
            "ok": True,
            "section": section_dict(row)
        })

    async def delete_section(request):
        await require_owner(request)
        await ensure_seasonal_sections_table(request.app["db"])

        section_id = request.match_info["section_id"]

        async with request.app["db"].acquire() as conn:
            async with conn.transaction():

                section = await conn.fetchrow(
                    """
                    SELECT section_id
                    FROM onyx_seasonal_sections
                    WHERE section_id=$1
                    FOR UPDATE
                    """,
                    section_id
                )

                if section is None:
                    return web.json_response(
                        {"error": "Seasonal section not found."},
                        status=404
                    )

                assets = await conn.fetch("""
                    SELECT asset_id, metadata_json
                    FROM onyx_asset_catalog
                    WHERE metadata_json::jsonb ->> 'seasonal_section'=$1
                    FOR UPDATE
                """, section_id)

                for asset in assets:
                    raw_metadata = asset["metadata_json"]

                    try:
                        metadata = json.loads(raw_metadata or "{}")
                    except (TypeError, ValueError):
                        metadata = {}

                    if not isinstance(metadata, dict):
                        metadata = {}

                    metadata.pop("seasonal_section", None)

                    await conn.execute("""
                        UPDATE onyx_asset_catalog
                        SET metadata_json=$1,
                            version=version+1,
                            updated_at=CURRENT_TIMESTAMP
                        WHERE asset_id=$2
                    """,
                        json.dumps(metadata, separators=(",", ":")),
                        asset["asset_id"]
                    )

                await conn.execute(
                    """
                    DELETE FROM onyx_seasonal_sections
                    WHERE section_id=$1
                    """,
                    section_id
                )

        return web.json_response({
            "ok": True,
            "deleted_section": section_id,
            "assets_returned_to_general": len(assets)
        })

    app.router.add_get(
        "/api/owner/seasonal-sections",
        list_sections
    )

    app.router.add_post(
        "/api/owner/seasonal-sections",
        create_section
    )

    app.router.add_patch(
        "/api/owner/seasonal-sections/{section_id}",
        update_section
    )

    app.router.add_delete(
        "/api/owner/seasonal-sections/{section_id}",
        delete_section
    )
