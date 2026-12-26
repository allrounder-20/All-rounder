import os
import re
from typing import Dict, List, Optional, Tuple

import asyncpg
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")
DEFAULT_PREFIX = os.getenv("BOT_PREFIX", ":")
HELP_IMAGE_PATH = "assets/allrounder_help.png"

MAIN_MODULES: List[Tuple[str, str]] = [
    ("Home", "Return to the main help page"),
    ("Security", "Verification, honeypot and raid protection"),
    ("General", "Server utilities, lists, avatar and more"),
    ("Information", "Bot info, server stats and user details"),
    ("Moderation", "Ban, kick, mute, lock and more"),
    ("AutoRole", "Auto-assign roles to new members and bots"),
    ("Antinuke", "Protect your server from raids and nukes"),
    ("AutoMod", "Automatic message moderation filters"),
    ("Tickets", "Support ticket system management"),
    ("Welcome", "Welcome and farewell message setup"),
    ("Logging", "Server event logging configuration"),
    ("Fun", "Games, memes and fun commands"),
    ("Roleplay", "Hug, kiss, slap and expressive actions"),
    ("Social", "Social media, web search and crypto"),
    ("Utility", "Conversions, files, to-do and ignore"),
]

EXTRA_MODULES: List[Tuple[str, str]] = [
    ("Music", "Play music, queue, loop, 24/7 and a control panel"),
    ("Animals", "Cute animal images and random facts"),
    ("Giveaway", "Create, end, extend and reroll giveaways"),
    ("Custom Roles", "Reserved-word self-roles (friend, girl, staff, vip)"),
    ("Main Roles", "Protect important roles from being pinged or removed"),
    ("Vanity Roles", "Automatic vanity URL role rewards"),
    ("Feedback", "Feedback panel and submission system"),
    ("Join2Create", "Dynamic voice channel creation"),
    ("Automation", "Autoreact, autoresponder and autoping triggers"),
    ("Profiles", "User and bot profile customization"),
    ("Media", "Media-only channels and profile pics"),
    ("Misc", "Calculator, matrix, QR and more"),
    ("Management", "Server extra owners and anti-betray"),
    ("Tracking", "Message and invite leaderboards"),
    ("Voice", "Voice channel moderation tools"),
    ("Artificial Intelligence", "AI chat, image analysis and more"),
    ("Reaction Roles", "Self-assignable reaction role menus"),
    ("Counting", "Counting channel with last-delete rollback"),
]

# Compiled non-premium command catalog (254 unique commands, excluding premium)
COMMAND_MODULES: Dict[str, List[str]] = {
    "Tickets": [
        "ticket add", "ticket addcategory", "ticket addrole", "ticket claim", "ticket close",
        "ticket delete", "ticket edit", "ticket hidecategory", "ticket importpanel", "ticket open",
        "ticket panel", "ticket panelid", "ticket presets", "ticket remove", "ticket removecategory",
        "ticket removerole", "ticket rename", "ticket reset", "ticket setup", "ticket transcript",
        "ticket transfer", "ticket welcome",
    ],
    "Antinuke": [
        "antinuke disable", "antinuke enable", "antinuke extraownerwhitelist", "antinuke limit",
        "antinuke punishment", "antinuke reset", "antinuke settings", "antinuke status",
        "antinuke whitelist", "antinuke wlshow",
    ],
    "Security": [
        "antiraid action", "antiraid age", "antiraid disable", "antiraid duration",
        "antiraid enable", "antiraid lockdown", "antiraid logs", "antiraid raidmode",
        "antiraid status", "antiraid threshold", "antiraid whitelist", "antibetray config",
        "antibetray disable", "antibetray enable", "antibetray settings", "antibetray setup",
        "antibetray status", "antibot add", "antibot config", "antibot remove",
        "antibot reset", "antibot whitelist add", "antibot whitelist remove", "verification",
        "honeypot", "lockdown lock", "lockdown unlock", "panicmode disable", "panicmode enable",
        "panicmode reset", "panicmode setup", "panicmode show",
    ],
    "AutoMod": [
        "automod disable", "automod enable", "automod ignore channel", "automod ignore role",
        "automod punishment", "automod reset", "automod settings", "automod setup",
        "automod unignore channel", "automod unignore role", "automod whitelist", "automod wlshow",
    ],
    "Utility": [
        "ignore bypass add", "ignore bypass remove", "ignore bypass show", "ignore channel add",
        "ignore channel remove", "ignore channel show", "ignore command add", "ignore command remove",
        "ignore command show", "ignore user add", "ignore user remove", "ignore user show",
        "setprefix", "hash", "help", "invite", "makeqr", "ping", "support", "unlock", "urban",
    ],
    "Moderation": [
        "ban", "clearwarns", "clone", "hide hide", "hide unhide", "hideall", "kick", "lock",
        "modlog case", "modlog channel", "modlog off", "modlog on", "modlog reason", "modlog show",
        "modlog user", "mute", "purge", "slowmode", "snipe", "softban", "temprole", "unban",
        "unbanall", "unhideall", "unmute",
    ],
    "Custom Roles": [
        "friend", "girl", "rolegive", "roleicon", "roleremove", "setup create", "setup list",
        "setup remove", "setup reqrole", "setup reset", "staff", "vip",
    ],
    "Reaction Roles": [
        "reactionroles remove", "reactionroles setup",
    ],
    "Voice": [
        "voice deafen", "voice deafenall", "voice kick", "voice kickall", "voice lock",
        "voice move", "voice moveall", "voice mute", "voice muteall", "voice private",
        "voice pull", "voice pullall", "voice undeafen", "voice undeafenall", "voice unlock",
        "voice unmute", "voice unmuteall", "voice unprivate",
    ],
    "Join2Create": [
        "j2c config", "j2c reset", "j2c setup",
    ],
    "Music": [
        "music 247", "music clearqueue", "music connect", "music disconnect", "music loop",
        "music lyrics", "music nowplaying", "music panel", "music pause", "music play",
        "music playnext", "music previous", "music queue", "music remove", "music resume",
        "music seek", "music shuffle", "music skip", "music stop", "music volume", "play",
    ],
    "Logging": [
        "logging config", "logging reset", "logging setup",
    ],
    "Welcome": [
        "autoping", "boostannounce channel", "boostannounce message", "boostannounce off",
        "boostannounce on", "boostannounce show", "boostannounce test", "farewell config",
        "farewell reset", "farewell setup", "farewell test", "greet config", "greet reset",
        "greet setup", "greet test",
    ],
    "Automation": [
        "autoreact add", "autoreact list", "autoreact remove", "autoreact reset",
        "autoresponder add", "autoresponder clear", "autoresponder editreply",
        "autoresponder list", "autoresponder remove", "container", "embed create", "embed editor",
    ],
    "Media": [
        "media bypass", "media config", "media remove", "media setup", "banner", "steal",
    ],
    "Feedback": [
        "feedback config", "feedback panel", "feedback reset", "feedback setup",
    ],
    "Giveaway": [
        "giveaway embed reset", "giveaway embed set", "giveaway end", "giveaway extend",
        "giveaway list", "giveaway reroll", "giveaway start",
    ],
    "Misc": [
        "starboard emoji", "starboard off", "starboard on", "starboard selfstar",
        "starboard setup", "starboard show", "starboard threshold", "suggestion approve",
        "suggestion consider", "suggestion deny", "suggestion implement", "suggestion manager",
        "suggestion notify", "suggestion off", "suggestion on", "suggestion setup",
        "suggestion show", "suggestion threads", "misc calc", "misc define", "misc matrix",
        "misc size",
    ],
    "Tracking": [
        "birthday channel", "birthday message", "birthday off", "birthday on",
        "birthday remove", "birthday role", "birthday set", "birthday show",
        "birthday timezone", "birthday upcoming", "birthday view", "confession manager",
        "confession off", "confession on", "confession reveal", "confession setup",
        "confession show", "confession threads", "invites config", "invites disable",
        "invites setup", "invites stats", "resetinvites", "leaderboard daily",
        "leaderboard invites", "leaderboard messages", "leaderboard voice", "levels",
        "membercount", "messages", "rank",
    ],
    "Information": [
        "list admins", "list boosters", "list bots", "list createpos", "list early",
        "list emojis", "list inrole", "list invoice", "list mods", "list roles",
        "serverinfo", "serverstats add", "serverstats list", "serverstats refresh",
        "serverstats remove", "serverstats setup", "stats channelinfo", "stats emojiinfo",
        "stats emojistats", "stats emptyroles", "stats firstjoins", "stats joined",
        "stats joinedatpos", "stats joinpos", "stats lastjoins", "stats listchannels",
        "stats permissions", "stats rolecall", "stats rolecount", "stats roleinfo",
        "stats roleperms", "stats topic", "avatar", "botinfo", "channelinfo", "userinfo",
        "users",
    ],
    "Profiles": [
        "botprofile avatar", "botprofile banner", "botprofile bio", "botprofile reset",
        "server avatar", "server banner", "server bio", "server icon", "server name",
        "server resetprofile", "tag", "tagset autotag", "tagset off", "tagset on",
        "tagset set", "tagset show", "nick", "profile background", "profile card",
        "profile description", "profile reset", "profile social", "profile view",
    ],
    "Artificial Intelligence": [
        "ai analyse", "ai ask", "ai disable", "ai enable",
    ],
    "Vanity Roles": [
        "vanityroles config", "vanityroles logs", "vanityroles reset", "vanityroles setup",
    ],
    "Social": [
        "youtube", "ytnotify add", "ytnotify list", "ytnotify message", "ytnotify remove",
    ],
}

TOTAL_NON_PREMIUM_COMMANDS = sum(len(cmds) for cmds in COMMAND_MODULES.values())


class AllRounderBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        intents.guilds = True

        super().__init__(
            command_prefix=self.get_prefix,
            intents=intents,
            help_command=None,
            case_insensitive=True,
        )
        self.pool: Optional[asyncpg.Pool] = None

    async def get_prefix(self, message: discord.Message) -> List[str]:
        prefix = DEFAULT_PREFIX
        if message.guild and self.pool:
            async with self.pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT prefix FROM guild_settings WHERE guild_id = $1",
                    message.guild.id,
                )
                if row and row["prefix"]:
                    prefix = row["prefix"]
        return commands.when_mentioned_or(prefix)(self, message)

    async def setup_hook(self) -> None:
        if DATABASE_URL:
            self.pool = await asyncpg.create_pool(dsn=DATABASE_URL, min_size=1, max_size=5)
            async with self.pool.acquire() as conn:
                await conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS guild_settings (
                        guild_id BIGINT PRIMARY KEY,
                        prefix TEXT NOT NULL DEFAULT ':'
                    );
                    CREATE TABLE IF NOT EXISTS counting_config (
                        guild_id BIGINT PRIMARY KEY,
                        channel_id BIGINT NOT NULL,
                        enabled BOOLEAN NOT NULL DEFAULT TRUE
                    );
                    CREATE TABLE IF NOT EXISTS counting_entries (
                        guild_id BIGINT NOT NULL,
                        message_id BIGINT PRIMARY KEY,
                        user_id BIGINT NOT NULL,
                        value BIGINT NOT NULL,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    );
                    """
                )
        await self.tree.sync()

    async def on_ready(self) -> None:
        await self.change_presence(
            status=discord.Status.dnd,
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name=f"{DEFAULT_PREFIX}h | AllRounder",
            ),
        )
        print(f"Logged in as {self.user} (DND active, {TOTAL_NON_PREMIUM_COMMANDS} commands)")


bot = AllRounderBot()


def build_help_embed(guild_prefix: str, latency_ms: int, total_cmds: int) -> discord.Embed:
    main_lines = "\n".join(f"• **{name}**" for name, _ in MAIN_MODULES)
    extra_lines = "\n".join(f"• **{name}**" for name, _ in EXTRA_MODULES)

    embed = discord.Embed(
        title="AllRounder Help Menu",
        description=(
            f"**Server Prefix:** `{guild_prefix}` (No-Prefix: `H`/`h`, Prefix: `{guild_prefix}h`, Slash: `/help`)\n"
            f"**Latency:** `{latency_ms}ms`\n"
            f"**Total Commands:** `{total_cmds}`"
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(name="Main Modules", value=main_lines, inline=False)
    embed.add_field(name="Extra Modules", value=extra_lines, inline=False)
    embed.set_thumbnail(url="attachment://allrounder_help.png")
    return embed


class ModuleSelect(discord.ui.Select):
    def __init__(self, placeholder: str, modules: List[Tuple[str, str]]) -> None:
        options = [
            discord.SelectOption(label=name, description=desc[:100])
            for name, desc in modules[:25]
        ]
        super().__init__(placeholder=placeholder, min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        selected = self.values[0]
        cmds = COMMAND_MODULES.get(selected, [])
        if cmds:
            preview = ", ".join(f"`{c}`" for c in cmds[:25])
            extra = f"\n*(+{len(cmds) - 25} more)*" if len(cmds) > 25 else ""
            content = f"**{selected}** ({len(cmds)} commands):\n{preview}{extra}"
        else:
            content = f"**{selected}** module selected."
        await interaction.response.send_message(content[:2000], ephemeral=True)


class HelpView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=180)
        self.add_item(ModuleSelect("Main Modules", MAIN_MODULES))
        self.add_item(ModuleSelect("Extra Modules", EXTRA_MODULES))


async def send_help_response(ctx_or_inter) -> None:
    latency_ms = round(bot.latency * 1000)
    guild = ctx_or_inter.guild
    prefix = DEFAULT_PREFIX

    if guild and bot.pool:
        async with bot.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT prefix FROM guild_settings WHERE guild_id = $1",
                guild.id,
            )
            if row and row["prefix"]:
                prefix = row["prefix"]

    embed = build_help_embed(prefix, latency_ms, TOTAL_NON_PREMIUM_COMMANDS)
    view = HelpView()

    file_kwargs = {}
    if os.path.exists(HELP_IMAGE_PATH):
        file_kwargs["file"] = discord.File(HELP_IMAGE_PATH, filename="allrounder_help.png")

    if isinstance(ctx_or_inter, discord.Interaction):
        await ctx_or_inter.response.send_message(embed=embed, view=view, **file_kwargs)
    else:
        await ctx_or_inter.reply(embed=embed, view=view, **file_kwargs)


@bot.tree.command(name="help", description="Show the AllRounder help menu")
async def slash_help(interaction: discord.Interaction) -> None:
    await send_help_response(interaction)


@bot.tree.command(name="counting_setup", description="Set the counting channel for this server")
@app_commands.describe(channel="Channel to use for counting")
async def counting_setup(interaction: discord.Interaction, channel: discord.TextChannel) -> None:
    if not bot.pool:
        await interaction.response.send_message("Database not configured.", ephemeral=True)
        return
    async with bot.pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO counting_config (guild_id, channel_id, enabled)
            VALUES ($1, $2, TRUE)
            ON CONFLICT (guild_id)
            DO UPDATE SET channel_id = EXCLUDED.channel_id, enabled = TRUE
            """,
            interaction.guild_id,
            channel.id,
        )
    await interaction.response.send_message(f"Counting channel set to {channel.mention}.")


@bot.tree.command(name="counting_reset", description="Reset counting history in this server")
async def counting_reset(interaction: discord.Interaction) -> None:
    if not bot.pool:
        await interaction.response.send_message("Database not configured.", ephemeral=True)
        return
    async with bot.pool.acquire() as conn:
        await conn.execute("DELETE FROM counting_entries WHERE guild_id = $1", interaction.guild_id)
    await interaction.response.send_message("Counting reset to `0`. Next valid number is `1`.")


@bot.event
async def on_message(message: discord.Message) -> None:
    if message.author.bot or not message.guild:
        return

    content = message.content.strip()

    # Case-insensitive no-prefix help ("H" or "h")
    if re.fullmatch(r"h", content, flags=re.IGNORECASE):
        await send_help_response(message)
        return

    # Counting channel validation and consecutive-user protection
    if bot.pool:
        async with bot.pool.acquire() as conn:
            cfg = await conn.fetchrow(
                "SELECT channel_id, enabled FROM counting_config WHERE guild_id = $1",
                message.guild.id,
            )
            if cfg and cfg["enabled"] and message.channel.id == cfg["channel_id"]:
                if not re.fullmatch(r"\d+", content):
                    return

                number = int(content)
                last_entry = await conn.fetchrow(
                    """
                    SELECT message_id, user_id, value
                    FROM counting_entries
                    WHERE guild_id = $1
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    message.guild.id,
                )

                expected = (last_entry["value"] + 1) if last_entry else 1

                if last_entry and last_entry["user_id"] == message.author.id:
                    await message.delete()
                    return

                if number != expected:
                    await message.delete()
                    return

                await conn.execute(
                    """
                    INSERT INTO counting_entries (guild_id, message_id, user_id, value)
                    VALUES ($1, $2, $3, $4)
                    """,
                    message.guild.id,
                    message.id,
                    message.author.id,
                    number,
                )
                await message.add_reaction("✅")
                return

    await bot.process_commands(message)


@bot.command(name="h", aliases=["help"])
async def prefix_help(ctx: commands.Context) -> None:
    await send_help_response(ctx)


@bot.event
async def on_message_delete(message: discord.Message) -> None:
    if not message.guild or not bot.pool:
        return

    async with bot.pool.acquire() as conn:
        cfg = await conn.fetchrow(
            "SELECT channel_id, enabled FROM counting_config WHERE guild_id = $1",
            message.guild.id,
        )
        if not cfg or not cfg["enabled"] or message.channel.id != cfg["channel_id"]:
            return

        last_entry = await conn.fetchrow(
            """
            SELECT message_id, value
            FROM counting_entries
            WHERE guild_id = $1
            ORDER BY created_at DESC
            LIMIT 1
            """,
            message.guild.id,
        )

        if last_entry and last_entry["message_id"] == message.id:
            deleted_val = last_entry["value"]
            await conn.execute(
                "DELETE FROM counting_entries WHERE message_id = $1",
                message.id,
            )
            new_last = await conn.fetchrow(
                "SELECT value FROM counting_entries WHERE guild_id = $1 ORDER BY created_at DESC LIMIT 1",
                message.guild.id,
            )
            next_expected = (new_last["value"] + 1) if new_last else 1
            await message.channel.send(
                f"Message `{deleted_val}` was deleted. Rolled back — next valid number is `{next_expected}`.",
                delete_after=10,
            )


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise RuntimeError("DISCORD_TOKEN is missing.")
    bot.run(DISCORD_TOKEN)
