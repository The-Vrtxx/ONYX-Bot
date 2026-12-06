
import os
import io
import json
import logging
from pathlib import Path

import discord
from discord.ext import commands
from dotenv import load_dotenv

from database import Database
from cogs.aliases import COMMAND_ALIASES

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("bot")

TOKEN = os.getenv("DISCORD_TOKEN")
OWNER_ID = int(os.getenv("BOT_OWNER_ID", "0") or 0)
DB_PATH = os.getenv("DATABASE_PATH", "data/bot.sqlite3")
DATABASE_URL = os.getenv("DATABASE_URL")

BOT_ROOT = Path(__file__).resolve().parent
COG_ROOT = BOT_ROOT / "cogs"


def discover_cog_extensions():
    """Discover only Python files that define Discord cog setup functions."""
    extensions = []

    if not COG_ROOT.is_dir():
        log.warning("Cog directory does not exist: %s", COG_ROOT)
        return extensions

    for path in COG_ROOT.rglob("*.py"):
        if path.name.startswith("_") or path.name == "aliases.py":
            continue

        try:
            source = path.read_text(encoding="utf-8")
        except OSError:
            log.exception("Could not read cog file: %s", path)
            continue

        # Helper modules, definitions, and category data are not extensions.
        # Only load files that expose a Discord extension setup function.
        if (
            "async def setup(" not in source
            and "def setup(" not in source
        ):
            continue

        relative_path = path.relative_to(BOT_ROOT).with_suffix("")
        extensions.append(".".join(relative_path.parts))

    return sorted(set(extensions))


intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True
intents.moderation = True
intents.voice_states = True
intents.invites = True
intents.emojis_and_stickers = True


async def get_prefix(bot, message):
    prefix = ","

    if message.guild and getattr(bot, "db", None):
        try:
            row = await bot.db.fetchone(
                "SELECT prefix FROM guild_settings WHERE guild_id=?",
                (message.guild.id,)
            )

            if row and row["prefix"]:
                prefix = row["prefix"]

        except Exception:
            log.exception(
                "Could not load prefix for guild %s; using default",
                message.guild.id
            )

    return commands.when_mentioned_or(prefix)(bot, message)


class CommunityBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix=get_prefix,
            intents=intents,
            help_command=None
        )

        self.db = Database(DB_PATH, DATABASE_URL)
        self.owner_id = OWNER_ID
        self.started_at = discord.utils.utcnow()

        # Cog Monitor inventory and startup errors.
        self.discovered_cogs = []
        self.failed_cogs = []

    async def setup_hook(self):
        try:
            await self.db.connect()
            await self.db.initialize()

        except Exception as exc:
            log.critical(
                "Database startup failed (%s). Check DATABASE_URL, database availability, and permissions.",
                type(exc).__name__,
                exc_info=True
            )

            raise RuntimeError(
                "ONYX could not connect to or initialize its database. "
                "Check Render logs and DATABASE_URL."
            ) from exc

        # Discover every valid cog before attempting to load extensions.
        extensions = discover_cog_extensions()

        self.discovered_cogs = sorted(
            extension.removeprefix("cogs.")
            for extension in extensions
        )

        loaded, failed = [], []

        for extension in extensions:
            cog_name = extension.removeprefix("cogs.")

            try:
                await self.load_extension(extension)
                loaded.append(cog_name)
                log.info("Loaded cog: %s", extension)

            except Exception as exc:
                failed.append({
                    "name": cog_name,
                    "error": f"{type(exc).__name__}: {exc}"
                })

                log.exception(
                    "Could not load cog %s (%s).",
                    extension,
                    type(exc).__name__
                )

        # Save startup failures for the Cog Monitor.
        self.failed_cogs = failed

        self.tree.clear_commands(guild=None)
        await self.tree.sync()

        log.info(
            "Startup complete. Database backend: %s | "
            "Cogs discovered: %s | Cogs loaded: %s | Cogs failed: %s",
            self.db.backend,
            len(self.discovered_cogs),
            len(loaded),
            len(failed)
        )

        if failed:
            log.error(
                "Cogs that failed to load: %s",
                ", ".join(item["name"] for item in failed)
            )

    async def close(self):
        await self.db.close()
        await super().close()


bot = CommunityBot()


@bot.event
async def on_ready():
    log.info("Logged in as %s (%s)", bot.user, bot.user.id)


def build_alias_lookup(bot):
    """
    Build a safe shortcut lookup.

    - Ignore shortcuts pointing to commands that do not exist.
    - Never override registered command names or built-in aliases.
    - Ignore duplicate shortcut names.
    - Only allow single-token shortcuts.
    """
    lookup = {}
    skipped = []

    registered_names = {
        name.casefold()
        for name in bot.all_commands
    }

    for command_path, aliases in COMMAND_ALIASES.items():
        command = bot.get_command(command_path)

        if command is None:
            skipped.append(
                f"{command_path} (command not registered)"
            )
            continue

        for alias in aliases:
            key = str(alias).strip().casefold()

            if not key or " " in key:
                skipped.append(f"{alias} (invalid shortcut)")
                continue

            if key in registered_names:
                skipped.append(
                    f"{key} (conflicts with registered command)"
                )
                continue

            if key in lookup:
                skipped.append(
                    f"{key} (duplicate shortcut)"
                )
                continue

            lookup[key] = command_path

    if skipped:
        log.warning(
            "Skipped %s invalid or conflicting command shortcuts: %s",
            len(skipped),
            ", ".join(skipped)
        )

    return lookup, skipped


async def _prefixes(bot, message):
    prefixes = await get_prefix(bot, message)
    return [prefixes] if isinstance(prefixes, str) else prefixes


async def normalize_command_alias(bot, message):
    if message.author.bot:
        return

    prefixes = await _prefixes(bot, message)
    content = message.content

    prefix = next(
        (p for p in sorted(prefixes, key=len, reverse=True)
         if content.startswith(p)),
        None
    )

    if not prefix:
        return

    command_text = content[len(prefix):]

    if not command_text:
        return

    token, separator, remainder = command_text.partition(" ")

    command_path = build_alias_lookup(bot)[0].get(token.casefold())

    if command_path is None or bot.get_command(command_path) is None:
        return

    message.content = (
        prefix
        + command_path.replace("_", " ")
        + (separator + remainder if separator else "")
    )

    log.info(
        "Translated command alias: %r -> %r",
        content,
        message.content
    )


async def normalize_spaced_command(bot, message):
    if message.author.bot:
        return

    prefixes = await _prefixes(bot, message)
    content = message.content

    prefix = next(
        (p for p in sorted(prefixes, key=len, reverse=True)
         if content.startswith(p)),
        None
    )

    if not prefix:
        return

    command_text = content[len(prefix):]

    if not command_text:
        return

    candidates = []

    for command in bot.walk_commands():
        name = command.qualified_name
        spaced = name.replace("_", " ")

        if spaced != name:
            candidates.append((spaced, name))

    for phrase, registered in sorted(
        candidates,
        key=lambda item: len(item[0]),
        reverse=True
    ):
        if (
            command_text.lower() == phrase
            or command_text.lower().startswith(phrase + " ")
        ):
            message.content = (
                prefix
                + registered
                + command_text[len(phrase):]
            )

            log.info(
                "Normalized command: %r -> %r",
                content,
                message.content
            )
            return


async def get_global_maintenance_settings():
    """Read the global maintenance settings from PostgreSQL."""
    try:
        row = await bot.db.fetchone("""
            SELECT maintenance_enabled, maintenance_message
            FROM onyx_global_system_settings
            WHERE id=1
        """)

        if not row:
            return False, None

        return (
            bool(row["maintenance_enabled"]),
            str(
                row["maintenance_message"]
                or "ONYX is temporarily undergoing maintenance."
            )
        )

    except Exception:
        log.exception("Could not load global maintenance settings.")
        return False, None



@bot.event
async def on_message(message):
    if message.author.bot:
        return

    try:
        is_owner = await bot.is_owner(message.author)

    except Exception:
        log.exception("Could not verify bot owner.")
        is_owner = message.author.id == bot.owner_id

    prefixes = await _prefixes(bot, message)

    is_command = any(
        message.content.startswith(prefix)
        for prefix in prefixes
        if prefix
    )

    if is_command and not is_owner:
        maintenance_enabled, maintenance_message = (
            await get_global_maintenance_settings()
        )

        if maintenance_enabled:
            try:
                await message.reply(
                    maintenance_message,
                    mention_author=False
                )

            except discord.HTTPException:
                log.warning(
                    "Could not send maintenance response in channel %s.",
                    message.channel.id
                )

            return

    await normalize_command_alias(bot, message)
    await normalize_spaced_command(bot, message)

    if is_command:
        try:
            ctx = await bot.get_context(message)

            if ctx.command is not None:
                log.info(
                    "COMMAND ATTEMPT | command=%s | author=%s | "
                    "guild=%s | channel=%s",
                    ctx.command.qualified_name,
                    message.author.id,
                    message.guild.id if message.guild else "DM",
                    message.channel.id
                )
            else:
                log.warning(
                    "COMMAND NOT RESOLVED | content=%r | author=%s | "
                    "guild=%s | channel=%s",
                    message.content,
                    message.author.id,
                    message.guild.id if message.guild else "DM",
                    message.channel.id
                )

        except Exception:
            log.exception(
                "Could not inspect command attempt from user %s.",
                message.author.id
            )

    await bot.process_commands(message)


@bot.listen("on_message")
async def track_daily_challenge_message(message):
    """Count human guild messages toward daily challenges."""
    if message.author.bot or message.guild is None:
        return

    try:
        from daily_challenge_tracking import record_daily_message

        await record_daily_message(
            bot,
            message.author.id,
        )

    except Exception:
        log.exception(
            "Could not record Daily Challenge message progress "
            "for user %s.",
            message.author.id,
        )


@bot.listen("on_command_completion")
async def track_daily_challenge_command(ctx):
    """Count successfully completed commands toward daily challenges."""
    if ctx.author.bot or ctx.command is None:
        return

    try:
        from daily_challenge_tracking import record_daily_command_usage

        recorded = await record_daily_command_usage(
            bot,
            ctx.author.id,
            ctx.command.qualified_name,
        )

        if recorded:
            log.info(
                "DAILY CHALLENGE COMMAND | user=%s | command=%s",
                ctx.author.id,
                ctx.command.qualified_name,
            )

    except Exception:
        log.exception(
            "Could not record daily command challenge progress "
            "for user %s.",
            ctx.author.id,
        )


@bot.event
async def on_command_error(ctx, error):
    original = getattr(error, "original", error)

    if isinstance(error, commands.CommandNotFound):
        return

    if isinstance(error, commands.CheckFailure):
        return await ctx.send(
            "You don't have the permissions required for that command."
        )

    if isinstance(error, commands.MissingRequiredArgument):
        return await ctx.send(
            f"Missing information: `{error.param.name}`. "
            f"Check `,help` for the command format."
        )

    if isinstance(error, commands.BadArgument):
        return await ctx.send(
            "I couldn't understand one of the arguments. "
            "Check `,help` for the command format."
        )

    log.error(
        "Command error in %s from %s (guild=%s): %s",
        ctx.command.qualified_name if ctx.command else "unknown",
        ctx.author.id,
        ctx.guild.id if ctx.guild else "DM",
        repr(original),
        exc_info=(type(original), original, original.__traceback__)
    )

    try:
        await ctx.send(
            "That command ran into an error. "
            "The details have been recorded in the Render logs."
        )

    except discord.HTTPException:
        pass


@bot.group(name="reload", invoke_without_command=True)
@commands.is_owner()
async def reload_cogs(ctx, *, cog: str = None):
    """Reload one cog by name/path, or all cogs. Owner only."""
    extensions = discover_cog_extensions()

    if cog:
        requested = cog.strip().removesuffix(".py")

        if requested.startswith("cogs."):
            requested = requested[len("cogs."):]

        matches = []

        for extension in extensions:
            short_name = extension.removeprefix("cogs.")

            if (
                requested == short_name
                or requested == short_name.split(".")[-1]
            ):
                matches.append(extension)

        if not matches:
            available = ", ".join(
                f"`{name.removeprefix('cogs.')}`"
                for name in extensions
            )

            return await ctx.send(
                f"Couldn't find cog `{requested}`. "
                f"Available cogs: {available}"
            )

        if len(matches) > 1:
            choices = ", ".join(
                f"`{name.removeprefix('cogs.')}`"
                for name in matches
            )

            return await ctx.send(
                f"`{requested}` matches more than one cog. "
                f"Use its full folder path: {choices}"
            )

        extension = matches[0]
        cog_name = extension.removeprefix("cogs.")

        try:
            if extension in bot.extensions:
                await bot.reload_extension(extension)
            else:
                await bot.load_extension(extension)

            return await ctx.send(
                f"Reloaded `{cog_name}` successfully."
            )

        except Exception as exc:
            log.exception(
                "Failed to reload extension %s",
                extension
            )

            return await ctx.send(
                f"Couldn't reload `{cog_name}`: "
                f"`{type(exc).__name__}: {exc}`"
            )

    good, bad = [], []

    for extension in extensions:
        cog_name = extension.removeprefix("cogs.")

        try:
            if extension in bot.extensions:
                await bot.reload_extension(extension)
            else:
                await bot.load_extension(extension)

            good.append(cog_name)

        except Exception as exc:
            log.exception(
                "Failed to reload extension %s",
                extension
            )

            bad.append(
                f"{cog_name}: {type(exc).__name__}: {exc}"
            )

    message = (
        f"Reload complete. **{len(good)}** loaded/reloaded."
    )

    if good:
        message += (
            "\n**Successful:** "
            + ", ".join(f"`{name}`" for name in good)
        )

    if bad:
        message += (
            "\n**Failed:** "
            + "; ".join(bad)
        )

    await ctx.send(message)


COG_LABELS = {
    "automod": "AutoMod",
    "channel_manager": "Channel Management",
    "custom": "Custom Commands & Embeds",
    "economy": "Economy",
    "engagement": "Engagement",
    "lastfm": "Last.fm",
    "levels": "Levels",
    "logging": "Logging",
    "member_tools": "Member Tools",
    "moderation": "Moderation",
    "moderation_plus": "Moderation Extras",
    "prefix": "Prefix",
    "protection": "Anti-Raid Protection",
    "roles": "Roles",
    "security": "Security",
    "server_setup": "Server Setup",
    "server_tools": "Server Tools",
    "shh": "Special Role",
    "tickets": "Tickets",
    "utility": "Utility",
    "voicemaster": "Voice Master",
    "welcome": "Welcome & Goodbye",
    "reports": "Reports",
}


@bot.command(name="exportcommands", hidden=True)
@commands.is_owner()
async def export_commands(ctx):
    """Export all publicly visible commands as a JSON file. Owner only."""
    commands_list = []

    for command in bot.walk_commands():
        if command.hidden or _is_owner_restricted(command):
            continue

        module = (
            command.cog.__class__.__module__.split(".")[-1]
            if command.cog
            else "core"
        )

        category = COG_LABELS.get(
            module,
            module.replace("_", " ").title()
        )

        usage = f"{ctx.prefix}{command.qualified_name}"

        if command.signature:
            usage += f" {command.signature}"

        commands_list.append({
            "name": command.qualified_name,
            "usage": usage,
            "category": category,
            "description": (
                command.help
                or command.brief
                or "No description available."
            )
        })

    commands_list.sort(
        key=lambda item: (
            item["category"].casefold(),
            item["name"].casefold()
        )
    )

    data = json.dumps(
        commands_list,
        indent=2,
        ensure_ascii=False
    ).encode("utf-8")

    export_file = discord.File(
        io.BytesIO(data),
        filename="onyx-commands.json"
    )

    try:
        await ctx.author.send(
            f"Exported **{len(commands_list)} public commands**.",
            file=export_file
        )

    except discord.Forbidden:
        return await ctx.send(
            "I couldn't DM you the export. Enable direct messages from "
            "server members, then run `,exportcommands` again."
        )

    await ctx.send(
        f"Your command export was sent to your DMs "
        f"(**{len(commands_list)} public commands**)."
    )


COMMANDS_PER_PAGE = 4
GROUP_OPTIONS_PER_PAGE = 25


HELP_FOLDER_LABELS = {
    "administration": "Administration",
    "community": "Community",
    "core": "Utilities & Integrations",
    "economy": "Economy",
    "integrations": "Utilities & Integrations",
    "leveling": "Leveling & Progression",
    "logging": "Logging & Audit",
    "moderation": "Moderation",
    "security": "Security",
    "server": "Server Management",
    "support": "Support",
    "voice": "Utilities & Integrations",
}


HELP_MODULE_OVERRIDES = {
    "automod": "Moderation",
}


def _folder_category_label(folder):
    """Use a friendly label or automatically format a new cog folder name."""
    return HELP_FOLDER_LABELS.get(
        folder,
        folder.replace("_", " ").replace("-", " ").title()
    )


def _is_owner_restricted(command):
    """Identify owner-only commands, including commands inside owner-only groups."""
    current = command

    while current is not None:
        for check in getattr(current, "checks", []):
            check_name = getattr(
                check,
                "__qualname__",
                ""
            ).casefold()

            if "is_owner" in check_name:
                return True

        current = getattr(current, "parent", None)

    description = " ".join(
        str(value or "")
        for value in (
            getattr(command, "help", None),
            getattr(command, "brief", None),
        )
    ).casefold()

    if (
        "owner only" in description
        or "owner-only" in description
        or "(owner)" in description
    ):
        return True

    return command.qualified_name in {
        "setupreport",
        "setupcentralreports",
        "reload"
    }


def _owner_category(command):
    module = (
        command.cog.__class__.__module__.split(".")[-1]
        if command.cog
        else "core"
    )

    labels = {
        "reports": "Reports",
        "moderation": "Moderation",
        "moderation_plus": "Moderation Extras",
        "automod": "AutoMod & Filters",
        "security": "Security & Protection",
        "protection": "Anti-Raid Protection",
        "backup": "Backups",
        "logging": "Logging",
        "levels": "Levels & Engagement",
        "roles": "Roles",
        "member_tools": "Member Tools",
        "server_setup": "Server Setup",
        "server_tools": "Server Tools",
        "tickets": "Tickets",
        "channel_manager": "Channel Management",
        "utility": "Utilities",
        "developers": "Administration",
        "presence": "Administration",
        "shh": "Administration",
        "stress_test": "Administration",
        "core": "Core / Owner Tools",
    }

    return labels.get(
        module,
        module.replace("_", " ").title()
    )


def get_help_categories(owner_mode=False):
    """Group either public commands or hidden/owner-restricted commands."""
    categories = {}

    for command in bot.walk_commands():
        restricted = (
            command.hidden
            or _is_owner_restricted(command)
        )

        if owner_mode != restricted:
            continue

        if owner_mode:
            label = _owner_category(command)

        elif command.cog:
            module_parts = command.cog.__class__.__module__.split(".")
            module = module_parts[-1]
            folder = (
                module_parts[-2]
                if len(module_parts) >= 2
                else "core"
            )

            label = HELP_MODULE_OVERRIDES.get(
                module,
                _folder_category_label(folder)
            )

        else:
            label = "Utilities & Integrations"

        categories.setdefault(label, []).append(command)

    for command_list in categories.values():
        command_list.sort(
            key=lambda item: item.qualified_name.casefold()
        )

    return dict(
        sorted(
            categories.items(),
            key=lambda item: item[0].casefold()
        )
    )


def _command_usage(prefix, command):
    usage = f"{prefix}{command.qualified_name}"

    if command.signature:
        usage += f" {command.signature}"

    return usage


def _command_detail_embed(prefix, command):
    embed = discord.Embed(
        title=f"ONYX • {command.qualified_name}",
        description=(
            f"**Usage:** `{_command_usage(prefix, command)}`\n"
            f"**Description:** "
            f"{command.help or command.brief or 'No description available.'}"
        ),
        color=discord.Color.from_rgb(44, 38, 67)
    )

    embed.set_footer(
        text="ONYX • Prefix Commands Only"
    )

    return embed


def _help_embed(
    prefix,
    category=None,
    page=0,
    owner_mode=False,
    categories=None
):
    categories = (
        categories
        if categories is not None
        else get_help_categories(owner_mode)
    )

    directory_name = (
        "Owner Command Directory"
        if owner_mode
        else "Help Menu"
    )

    if category is None:
        embed = discord.Embed(
            title=f"ONYX • {directory_name}",
            url="https://onyxdiscord.com",
            color=discord.Color.from_rgb(44, 38, 67)
        )

        total = sum(
            len(items)
            for items in categories.values()
        )

        if owner_mode:
            intro = (
                "Owner-only and hidden commands are organized below."
            )

            usage = (
                f"Use `{prefix}owner commands` "
                "to reopen this directory."
            )

        else:
            intro = (
                "Welcome to the ONYX help menu.\n\n"
                "Choose a category below to browse its commands."
            )

            usage = (
                f"Use `{prefix}help <command>` "
                "for details about a command."
            )

        embed.description = (
            f"{intro}\n"
            f"**{len(categories)} categories • {total} commands**\n\n"
            f"{usage}"
        )

    else:
        embed = discord.Embed(
            title=f"ONYX • {category}",
            url="https://onyxdiscord.com",
            color=discord.Color.from_rgb(44, 38, 67)
        )

        items = categories.get(category, [])

        pages = max(
            1,
            (len(items) + COMMANDS_PER_PAGE - 1)
            // COMMANDS_PER_PAGE
        )

        page = max(
            0,
            min(page, pages - 1)
        )

        subset = items[
            page * COMMANDS_PER_PAGE:
            (page + 1) * COMMANDS_PER_PAGE
        ]

        lines = [
            (
                f"`{_command_usage(prefix, cmd)}`\n"
                f"{(cmd.help or cmd.brief or 'No description available.')[:180]}"
            )
            for cmd in subset
        ]

        embed.description = (
            "\n\n".join(lines)
            or "No commands in this category."
        )

        command_hint = (
            f"`{prefix}owner commands`"
            if owner_mode
            else f"`{prefix}help <command>`"
        )

        embed.description += (
            f"\n\nUse {command_hint} for the directory."
        )

        if pages > 1:
            embed.description += (
                f" • Page {page + 1}/{pages}"
            )

    embed.set_footer(
        text=(
            "ONYX • Owner Tools"
            if owner_mode
            else "ONYX • Prefix Commands Only"
        )
    )

    return embed


def _visible_group_commands(group):
    return sorted(
        (
            child
            for child in group.walk_commands()
            if not child.hidden
            and not _is_owner_restricted(child)
        ),
        key=lambda child: child.qualified_name.casefold()
    )


def _group_help_embed(
    prefix,
    group,
    page=0,
    selected=None
):
    if selected is not None:
        embed = _command_detail_embed(
            prefix,
            selected
        )

        embed.description += (
            f"\n\nSelect another **{group.qualified_name}** "
            "command below to view its details."
        )

        return embed

    children = _visible_group_commands(group)

    pages = max(
        1,
        (len(children) + GROUP_OPTIONS_PER_PAGE - 1)
        // GROUP_OPTIONS_PER_PAGE
    )

    page = max(
        0,
        min(page, pages - 1)
    )

    subset = children[
        page * GROUP_OPTIONS_PER_PAGE:
        (page + 1) * GROUP_OPTIONS_PER_PAGE
    ]

    lines = [
        (
            f"`{_command_usage(prefix, child)}` — "
            f"{(child.short_doc or child.brief or 'No description available.')[:120]}"
        )
        for child in subset
    ]

    embed = discord.Embed(
        title=f"ONYX • {group.qualified_name.title()} Commands",
        description=(
            "Choose any command from the dropdown to see its full "
            "usage and description.\n\n"
            + (
                "\n".join(lines)
                if lines
                else "This group has no visible subcommands."
            )
        ),
        color=discord.Color.from_rgb(44, 38, 67)
    )

    embed.set_footer(
        text=(
            f"{len(children)} commands • Page {page + 1}/{pages} "
            "• ONYX Help"
        )
    )

    return embed


class HelpCategorySelect(discord.ui.Select):
    def __init__(self, view):
        self.help_view = view

        options = [
            discord.SelectOption(
                label=name[:100],
                description=f"{len(items)} commands",
                value=name
            )
            for name, items in view.categories.items()
        ][:25]

        super().__init__(
            placeholder="Select a command category...",
            min_values=1,
            max_values=1,
            options=options,
            row=0
        )

    async def callback(self, interaction):
        self.help_view.category = self.values[0]
        self.help_view.page = 0

        self.help_view.refresh_controls()

        await interaction.response.edit_message(
            embed=_help_embed(
                self.help_view.prefix,
                self.help_view.category,
                0,
                self.help_view.owner_mode,
                self.help_view.categories
            ),
            view=self.help_view
        )


class OnyxHelpView(discord.ui.View):
    def __init__(
        self,
        prefix,
        author_id,
        owner_mode=False
    ):
        super().__init__(timeout=180)

        self.prefix = prefix
        self.author_id = author_id
        self.owner_mode = owner_mode

        self.categories = get_help_categories(owner_mode)

        self.category = None
        self.page = 0

        if self.categories:
            self.add_item(
                HelpCategorySelect(self)
            )

        self.previous_button = discord.ui.Button(
            label="Previous",
            style=discord.ButtonStyle.secondary,
            emoji="◀️",
            row=1,
            disabled=True
        )

        self.next_button = discord.ui.Button(
            label="Next",
            style=discord.ButtonStyle.secondary,
            emoji="▶️"
        )

        self.previous_button.callback = self.previous
        self.next_button.callback = self.next

        self.pagination_added = False

    def refresh_controls(self):
        count = len(
            self.categories.get(self.category, [])
        )

        pages = max(
            1,
            (count + COMMANDS_PER_PAGE - 1)
            // COMMANDS_PER_PAGE
        )

        if pages > 1 and not self.pagination_added:
            self.add_item(self.previous_button)
            self.add_item(self.next_button)
            self.pagination_added = True

        elif pages <= 1 and self.pagination_added:
            self.remove_item(self.previous_button)
            self.remove_item(self.next_button)
            self.pagination_added = False

        if self.pagination_added:
            self.previous_button.disabled = self.page <= 0
            self.next_button.disabled = self.page >= pages - 1

    async def change_page(self, interaction, delta):
        pages = max(
            1,
            (
                len(self.categories.get(self.category, []))
                + COMMANDS_PER_PAGE - 1
            ) // COMMANDS_PER_PAGE
        )

        target = self.page + delta

        if not 0 <= target < pages:
            return await interaction.response.defer()

        self.page = target
        self.refresh_controls()

        await interaction.response.edit_message(
            embed=_help_embed(
                self.prefix,
                self.category,
                self.page,
                self.owner_mode,
                self.categories
            ),
            view=self
        )

    async def previous(self, interaction):
        await self.change_page(interaction, -1)

    async def next(self, interaction):
        await self.change_page(interaction, 1)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.author_id:
            command = (
                " ,owner commands"
                if self.owner_mode
                else " ,help"
            )

            await interaction.response.send_message(
                f"This help menu belongs to the person who opened it. "
                f"Use `{command.strip()}` to open your own.",
                ephemeral=True
            )

            return False

        return True

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class GroupCommandSelect(discord.ui.Select):
    def __init__(self, view):
        self.group_view = view
        options = view.get_options()

        super().__init__(
            placeholder="Choose a command to view its details...",
            min_values=1,
            max_values=1,
            options=options,
            row=0
        )

    async def callback(self, interaction):
        selected = bot.get_command(self.values[0])

        if (
            selected is None
            or selected.hidden
            or _is_owner_restricted(selected)
        ):
            return await interaction.response.send_message(
                "That command is no longer available.",
                ephemeral=True
            )

        self.group_view.selected = selected

        await interaction.response.edit_message(
            embed=_group_help_embed(
                self.group_view.prefix,
                self.group_view.group,
                self.group_view.page,
                selected
            ),
            view=self.group_view
        )


class GroupHelpView(discord.ui.View):
    def __init__(
        self,
        prefix,
        author_id,
        group
    ):
        super().__init__(timeout=180)

        self.prefix = prefix
        self.author_id = author_id
        self.group = group

        self.page = 0
        self.selected = None

        self.commands = _visible_group_commands(group)

        self.command_select = GroupCommandSelect(self)
        self.add_item(self.command_select)

        self.previous_button = discord.ui.Button(
            label="Previous commands",
            style=discord.ButtonStyle.secondary,
            emoji="◀️",
            row=1,
            disabled=True
        )

        self.next_button = discord.ui.Button(
            label="More commands",
            style=discord.ButtonStyle.secondary,
            emoji="▶️",
            row=1
        )

        self.previous_button.callback = self.previous
        self.next_button.callback = self.next

        self.pagination_added = False
        self.refresh_controls()

    def get_options(self):
        subset = self.commands[
            self.page * GROUP_OPTIONS_PER_PAGE:
            (self.page + 1) * GROUP_OPTIONS_PER_PAGE
        ]

        return [
            discord.SelectOption(
                label=child.qualified_name[:100],
                description=(
                    child.short_doc
                    or child.brief
                    or "View command details"
                )[:100],
                value=child.qualified_name
            )
            for child in subset
        ] or [
            discord.SelectOption(
                label="No visible subcommands",
                value=self.group.qualified_name,
                description="This group has no visible subcommands."
            )
        ]

    def refresh_controls(self):
        pages = max(
            1,
            (len(self.commands) + GROUP_OPTIONS_PER_PAGE - 1)
            // GROUP_OPTIONS_PER_PAGE
        )

        if pages > 1 and not self.pagination_added:
            self.add_item(self.previous_button)
            self.add_item(self.next_button)
            self.pagination_added = True

        elif pages <= 1 and self.pagination_added:
            self.remove_item(self.previous_button)
            self.remove_item(self.next_button)
            self.pagination_added = False

        if self.pagination_added:
            self.previous_button.disabled = self.page <= 0
            self.next_button.disabled = self.page >= pages - 1

    async def change_page(self, interaction, delta):
        pages = max(
            1,
            (len(self.commands) + GROUP_OPTIONS_PER_PAGE - 1)
            // GROUP_OPTIONS_PER_PAGE
        )

        target = self.page + delta

        if not 0 <= target < pages:
            return await interaction.response.defer()

        self.page = target
        self.selected = None

        self.remove_item(self.command_select)

        self.command_select = GroupCommandSelect(self)
        self.add_item(self.command_select)

        self.refresh_controls()

        await interaction.response.edit_message(
            embed=_group_help_embed(
                self.prefix,
                self.group,
                self.page
            ),
            view=self
        )

    async def previous(self, interaction):
        await self.change_page(interaction, -1)

    async def next(self, interaction):
        await self.change_page(interaction, 1)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "This help menu belongs to the person who opened it. "
                "Use `,help` to open your own.",
                ephemeral=True
            )

            return False

        return True

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


async def _send_help(ctx, command_query=None):
    prefix = ctx.prefix

    if command_query:
        query = command_query.strip().casefold()

        command = (
            bot.get_command(query.replace(" ", "_"))
            or bot.get_command(query)
        )

        if command is None:
            for path, aliases in COMMAND_ALIASES.items():
                if query in {
                    alias.casefold()
                    for alias in aliases
                }:
                    command = bot.get_command(path)

                    if command is not None:
                        break

        if (
            command is None
            or command.hidden
            or _is_owner_restricted(command)
        ):
            return await ctx.send(
                f"I couldn't find `{command_query}`. "
                f"Use `{prefix}help` to browse public commands."
            )

        if (
            isinstance(command, commands.Group)
            and _visible_group_commands(command)
        ):
            return await ctx.send(
                embed=_group_help_embed(prefix, command),
                view=GroupHelpView(
                    prefix,
                    ctx.author.id,
                    command
                )
            )

        return await ctx.send(
            embed=_command_detail_embed(prefix, command)
        )

    categories = get_help_categories(False)

    await ctx.send(
        embed=_help_embed(
            prefix,
            categories=categories
        ),
        view=OnyxHelpView(
            prefix,
            ctx.author.id,
            owner_mode=False
        )
    )


@bot.group(
    name="owner",
    aliases=[
        "ownerhelp",
        "ownercommands",
        "hiddencommands"
    ],
    invoke_without_command=True,
    hidden=True
)
@commands.is_owner()
async def owner_directory(ctx):
    """Open the owner-only command directory."""
    categories = get_help_categories(True)

    if not categories:
        return await ctx.send(
            "No hidden or owner-restricted commands are currently loaded."
        )

    await ctx.send(
        embed=_help_embed(
            ctx.prefix,
            owner_mode=True,
            categories=categories
        ),
        view=OnyxHelpView(
            ctx.prefix,
            ctx.author.id,
            owner_mode=True
        )
    )


@owner_directory.command(name="commands")
@commands.is_owner()
async def owner_commands(ctx):
    """Browse all hidden and owner-restricted commands."""
    categories = get_help_categories(True)

    if not categories:
        return await ctx.send(
            "No hidden or owner-restricted commands are currently loaded."
        )

    await ctx.send(
        embed=_help_embed(
            ctx.prefix,
            owner_mode=True,
            categories=categories
        ),
        view=OnyxHelpView(
            ctx.prefix,
            ctx.author.id,
            owner_mode=True
        )
    )


@bot.command(name="help")
async def prefix_help(ctx, *, command: str = None):
    await _send_help(ctx, command)


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError(
            "DISCORD_TOKEN is missing. Add it to Render's environment "
            "variables or your local .env file. Never commit the real token."
        )

    if not OWNER_ID:
        log.warning(
            "BOT_OWNER_ID is not set. Owner-only commands may not work "
            "until configured."
        )

    bot.run(TOKEN)
