
from datetime import datetime, timezone

import discord
from discord.ext import commands


COLOR = discord.Color.from_rgb(25, 190, 190)


class ProfileTabSelect(discord.ui.Select):
    def __init__(self, profile_view):
        self.profile_view = profile_view

        options = [
            discord.SelectOption(
                label="Information",
                value="info",
                emoji="👤",
                description="Account and server information",
                default=profile_view.selected_tab == "info",
            ),
            discord.SelectOption(
                label="Level",
                value="level",
                emoji="🏆",
                description="XP, rank, Prestige, and progression",
                default=profile_view.selected_tab == "level",
            ),
            discord.SelectOption(
                label="Names",
                value="names",
                emoji="📝",
                description="Recorded username and nickname changes",
                default=profile_view.selected_tab == "names",
            ),
            discord.SelectOption(
                label="History",
                value="history",
                emoji="📜",
                description="Recorded profile activity",
                default=profile_view.selected_tab == "history",
            ),
        ]

        super().__init__(
            placeholder="Choose a profile section...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction):
        self.profile_view.selected_tab = self.values[0]

        embed = await self.profile_view.render()

        self.profile_view.clear_items()
        self.profile_view.add_item(
            ProfileTabSelect(self.profile_view)
        )

        await interaction.response.edit_message(
            embed=embed,
            view=self.profile_view,
        )


class UserProfileView(discord.ui.View):
    def __init__(self, cog, requester_id, member):
        super().__init__(timeout=180)

        self.cog = cog
        self.requester_id = requester_id
        self.member = member
        self.selected_tab = "info"

        self.add_item(ProfileTabSelect(self))

    async def interaction_check(self, interaction):
        if interaction.user.id != self.requester_id:
            await interaction.response.send_message(
                "This profile menu belongs to the person who opened it.",
                ephemeral=True,
            )
            return False

        return True

    async def render(self):
        if self.selected_tab == "info":
            return await self.cog.build_info_embed(self.member)

        if self.selected_tab == "level":
            return await self.cog.build_level_embed(self.member)

        if self.selected_tab == "names":
            return await self.cog.build_names_embed(self.member)

        return await self.cog.build_history_embed(self.member)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class UserInfo(commands.Cog):
    """Unified ONYX interactive user profile."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        if self.bot.db.backend == "postgres":
            await self.bot.db.execute("""
                CREATE TABLE IF NOT EXISTS onyx_user_name_history (
                    id BIGSERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT,
                    change_type TEXT NOT NULL,
                    old_value TEXT,
                    new_value TEXT,
                    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
        else:
            await self.bot.db.execute("""
                CREATE TABLE IF NOT EXISTS onyx_user_name_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT,
                    change_type TEXT NOT NULL,
                    old_value TEXT,
                    new_value TEXT,
                    changed_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

        await self.bot.db.execute("""
            CREATE INDEX IF NOT EXISTS idx_onyx_user_name_history
            ON onyx_user_name_history(user_id, changed_at)
        """)

    async def record_change(
        self,
        user_id,
        change_type,
        old_value,
        new_value,
        guild_id=None,
    ):
        old_value = old_value or ""
        new_value = new_value or ""

        if old_value == new_value:
            return

        await self.bot.db.execute(
            """
            INSERT INTO onyx_user_name_history (
                user_id,
                guild_id,
                change_type,
                old_value,
                new_value
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                guild_id,
                change_type,
                old_value,
                new_value,
            ),
        )

    @commands.Cog.listener()
    async def on_user_update(self, before, after):
        try:
            if before.name != after.name:
                await self.record_change(
                    after.id,
                    "Username",
                    before.name,
                    after.name,
                )

            if before.global_name != after.global_name:
                await self.record_change(
                    after.id,
                    "Display name",
                    before.global_name,
                    after.global_name,
                )

        except Exception:
            return

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        try:
            if before.nick != after.nick:
                await self.record_change(
                    after.id,
                    "Server nickname",
                    before.nick,
                    after.nick,
                    after.guild.id,
                )

        except Exception:
            return

    @commands.Cog.listener()
    async def on_member_join(self, member):
        try:
            await self.record_change(
                member.id,
                "Server activity",
                "",
                f"Joined {member.guild.name}",
                member.guild.id,
            )
        except Exception:
            return

    @staticmethod
    def format_timestamp(value):
        if not value:
            return "Unknown"

        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(
                    value.replace("Z", "+00:00")
                )
            except ValueError:
                return value

        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)

        return discord.utils.format_dt(value, style="R")

    async def build_info_embed(self, member):
        embed = discord.Embed(
            title="ONYX • User Information",
            color=COLOR,
        )

        embed.set_author(
            name=member.display_name,
            icon_url=member.display_avatar.url,
        )
        embed.set_thumbnail(url=member.display_avatar.url)

        embed.add_field(
            name="Display Name",
            value=discord.utils.escape_markdown(
                member.display_name
            )[:1024],
            inline=True,
        )

        embed.add_field(
            name="Username",
            value=f"`{member.name}`",
            inline=True,
        )

        embed.add_field(
            name="User ID",
            value=f"`{member.id}`",
            inline=False,
        )

        embed.add_field(
            name="Account Created",
            value=(
                f"{discord.utils.format_dt(member.created_at, style='F')}\n"
                f"{discord.utils.format_dt(member.created_at, style='R')}"
            ),
            inline=False,
        )

        if isinstance(member, discord.Member):
            if member.joined_at:
                joined_value = (
                    f"{discord.utils.format_dt(member.joined_at, style='F')}\n"
                    f"{discord.utils.format_dt(member.joined_at, style='R')}"
                )
            else:
                joined_value = "Unavailable"

            embed.add_field(
                name="Joined This Server",
                value=joined_value,
                inline=False,
            )

            embed.add_field(
                name="Server Nickname",
                value=member.nick or "None",
                inline=True,
            )

            embed.add_field(
                name="Top Role",
                value=(
                    member.top_role.mention
                    if member.top_role != member.guild.default_role
                    else "None"
                ),
                inline=True,
            )

            roles = [
                role for role in member.roles
                if role != member.guild.default_role
            ]

            embed.add_field(
                name="Role Count",
                value=str(len(roles)),
                inline=True,
            )

            role_text = (
                ", ".join(
                    role.mention for role in reversed(roles)
                )
                if roles else "No roles"
            )

            embed.add_field(
                name="Roles",
                value=role_text[:1024],
                inline=False,
            )

            embed.add_field(
                name="Server",
                value=member.guild.name,
                inline=True,
            )
        else:
            embed.add_field(
                name="Server Information",
                value="This user is not a member of this server.",
                inline=False,
            )

        flags = getattr(member, "public_flags", None)
        badges = []

        badge_names = {
            "staff": "Discord Staff",
            "partner": "Partner",
            "hypesquad": "HypeSquad Events",
            "bug_hunter": "Bug Hunter",
            "bug_hunter_level_2": "Bug Hunter Level 2",
            "hypesquad_bravery": "HypeSquad Bravery",
            "hypesquad_brilliance": "HypeSquad Brilliance",
            "hypesquad_balance": "HypeSquad Balance",
            "early_supporter": "Early Supporter",
            "verified_bot_developer": "Verified Bot Developer",
            "active_developer": "Active Developer",
            "discord_certified_moderator": "Certified Moderator",
        }

        if flags:
            for flag, label in badge_names.items():
                if getattr(flags, flag, False):
                    badges.append(label)

        embed.add_field(
            name="Public Badges",
            value=", ".join(badges) if badges else "No public badges",
            inline=False,
        )

        embed.set_footer(
            text=f"ONYX User Profile • {member.id}"
        )

        return embed

    async def build_level_embed(self, member):
        embed = discord.Embed(
            title="ONYX • Level Progression",
            color=COLOR,
        )
        embed.set_thumbnail(url=member.display_avatar.url)

        levels = self.bot.get_cog("Levels")

        if not levels:
            embed.description = (
                "The global leveling system is unavailable."
            )
            return embed

        if not await levels.feature_enabled("leveling"):
            embed.description = (
                "Global leveling is currently disabled by ONYX."
            )
            return embed

        from cogs.leveling.levels import stage_label, xp_needed

        row = await levels.profile(member.id)

        if row["master_mode"]:
            current_level = int(row["master_level"])
        else:
            current_level = int(row["level"])

        required = xp_needed(current_level)
        current_xp = int(row["xp"])
        lifetime_xp = int(row["lifetime_xp"])

        progress = (
            min(100, int(current_xp / required * 100))
            if required else 100
        )

        filled = int(progress / 10)
        bar = "▰" * filled + "▱" * (10 - filled)

        embed.add_field(
            name="Current Rank",
            value=stage_label(row),
            inline=False,
        )

        embed.add_field(
            name="Progress",
            value=f"{bar} **{progress}%**",
            inline=False,
        )

        embed.add_field(
            name="Current XP",
            value=f"{current_xp:,} / {required:,}",
            inline=True,
        )

        embed.add_field(
            name="Lifetime XP",
            value=f"{lifetime_xp:,}",
            inline=True,
        )

        embed.add_field(
            name="Prestige",
            value=str(int(row["prestige"])),
            inline=True,
        )

        embed.add_field(
            name="Prestige Master",
            value="Yes" if row["master_mode"] else "No",
            inline=True,
        )

        tokens = await levels.prestige_tokens(member.id)

        embed.add_field(
            name="Prestige Tokens",
            value=f"{tokens:,}",
            inline=True,
        )

        embed.set_footer(
            text="ONYX Global Leveling • Shared across all servers"
        )

        return embed

    async def build_names_embed(self, member):
        rows = await self.bot.db.fetchall(
            """
            SELECT change_type, old_value, new_value, changed_at
            FROM onyx_user_name_history
            WHERE user_id=?
              AND change_type IN (
                  'Username',
                  'Display name',
                  'Server nickname'
              )
              AND (guild_id IS NULL OR guild_id=?)
            ORDER BY changed_at DESC
            LIMIT 12
            """,
            (
                member.id,
                member.guild.id if isinstance(member, discord.Member) else 0,
            ),
        )

        embed = discord.Embed(
            title="ONYX • Name History",
            description="Recorded username, display name, and nickname changes.",
            color=COLOR,
        )

        embed.add_field(
            name="Current Username",
            value=f"`{member.name}`",
            inline=False,
        )

        embed.add_field(
            name="Current Display Name",
            value=member.display_name,
            inline=False,
        )

        if isinstance(member, discord.Member):
            embed.add_field(
                name="Current Server Nickname",
                value=member.nick or "None",
                inline=False,
            )

        if not rows:
            embed.add_field(
                name="Recorded Changes",
                value=(
                    "No name changes have been recorded yet. "
                    "ONYX will track supported changes from now on."
                ),
                inline=False,
            )
            return embed

        lines = []

        for row in rows:
            old = row["old_value"] or "None"
            new = row["new_value"] or "None"

            lines.append(
                f"**{row['change_type']}**\n"
                f"`{old[:70]}` → `{new[:70]}`\n"
                f"{self.format_timestamp(row['changed_at'])}"
            )

        embed.add_field(
            name="Recent Changes",
            value="\n\n".join(lines)[:1024],
            inline=False,
        )

        return embed

    async def build_history_embed(self, member):
        rows = await self.bot.db.fetchall(
            """
            SELECT change_type, old_value, new_value, changed_at
            FROM onyx_user_name_history
            WHERE user_id=?
              AND (guild_id IS NULL OR guild_id=?)
            ORDER BY changed_at DESC
            LIMIT 15
            """,
            (
                member.id,
                member.guild.id if isinstance(member, discord.Member) else 0,
            ),
        )

        embed = discord.Embed(
            title="ONYX • Profile History",
            description="Events recorded by ONYX for this user.",
            color=COLOR,
        )

        if not rows:
            embed.description = (
                "No profile history has been recorded yet. "
                "ONYX will begin tracking supported changes from now on."
            )
            return embed

        lines = []

        for row in rows:
            description = (
                row["new_value"]
                if row["change_type"] == "Server activity"
                else (
                    f"{row['change_type']}: "
                    f"{row['old_value'] or 'None'} → "
                    f"{row['new_value'] or 'None'}"
                )
            )

            lines.append(
                f"• **{self.format_timestamp(row['changed_at'])}**\n"
                f"{description[:180]}"
            )

        embed.description = "\n\n".join(lines)[:4000]
        embed.set_footer(
            text="History tracking begins when this feature is installed."
        )

        return embed

    @commands.command(
        name="ui",
        aliases=["userinfo", "user"],
        help="Open an interactive ONYX user profile.",
    )
    async def user_profile(
        self,
        ctx,
        member: discord.Member = None,
    ):
        member = member or ctx.author

        embed = await self.build_info_embed(member)

        view = UserProfileView(
            self,
            ctx.author.id,
            member,
        )

        await ctx.send(
            embed=embed,
            view=view,
        )


async def setup(bot):
    await bot.add_cog(UserInfo(bot))
