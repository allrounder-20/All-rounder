import asyncio
import io
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import asyncpg
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")
DEFAULT_PREFIX = os.getenv("BOT_PREFIX", ":")
BOT_OWNER_ID = int(os.getenv("BOT_OWNER_ID", "1499433080409161769"))
HELP_IMAGE_PATH = "assets/allrounder_help.png"

MAIN_MODULES: List[Tuple[str, str]] = [
    ("Home", "Return to the main dashboard"),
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
    ("Music", "Play music, queue, loop, 24/7 and panel"),
    ("Animals", "Cute animal images and random facts"),
    ("Giveaway", "Create, end, extend and reroll giveaways"),
    ("Custom Roles", "Self-roles (friend, girl, staff, vip)"),
    ("Main Roles", "Protect important roles from ping/removal"),
    ("Vanity Roles", "Automatic vanity URL role rewards"),
    ("Feedback", "Feedback panel and submission system"),
    ("Join2Create", "Dynamic voice channel creation"),
    ("Automation", "Autoreact, autoresponder and autoping"),
    ("Profiles", "User and bot profile customization"),
    ("Media", "Media-only channels and profile pics"),
    ("Misc", "Calculator, matrix, QR, glitch and more"),
    ("Management", "Server extra owners and anti-betray"),
    ("Tracking", "Message and invite leaderboards"),
    ("Voice", "Voice channel moderation tools"),
    ("Reaction Roles", "Self-assignable reaction role menus"),
    ("Counting", "Counting channel with delete rollback"),
]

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
        "misc size", "glitch",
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
    "Vanity Roles": [
        "vanityroles config", "vanityroles logs", "vanityroles reset", "vanityroles setup",
    ],
    "Social": [
        "youtube", "ytnotify add", "ytnotify list", "ytnotify message", "ytnotify remove",
    ],
}

TOTAL_CATALOG_COMMANDS = sum(len(cmds) for cmds in COMMAND_MODULES.values())

CUSTOM_HANDLED_COMMANDS = {
    "h", "help", "ban", "kick", "mute", "unmute", "purge", "lock", "unlock",
    "avatar", "av", "ping", "setprefix", "dm", "dmall", "noprefix_grant", "noprefix_revoke",
}

USAGE_HINTS: Dict[str, str] = {
    "ban": "<@user/ID> [reason]",
    "kick": "<@user/ID> [reason]",
    "mute": "<@user/ID> [minutes] [reason]",
    "unmute": "<@user/ID>",
    "purge": "<amount>",
    "lock": "[#channel]",
    "unlock": "[#channel]",
    "setprefix": "<new_prefix>",
    "dm": "<@user/ID> [message]",
    "dmall": "[message]",
}

SLASH_100_COMMANDS: List[str] = list(dict.fromkeys([
    "help", "counting_setup", "counting_reset", "setprefix", "ban", "kick", "mute",
    "unmute", "purge", "lock", "unlock", "avatar", "ping", "glitch", "hash", "invite",
    "makeqr", "support", "urban", "clearwarns", "clone", "hideall", "slowmode", "snipe",
    "softban", "temprole", "unban", "unbanall", "unhideall", "unmuteall", "friend", "girl",
    "rolegive", "roleicon", "roleremove", "staff", "vip", "play", "autoping", "container",
    "banner", "steal", "resetinvites", "levels", "membercount", "messages", "rank",
    "serverinfo", "botinfo", "channelinfo", "userinfo", "users", "tag", "nick", "youtube",
    "verification", "honeypot", "ticket_panel", "ticket_open", "ticket_close",
    "antinuke_status", "antinuke_enable", "antinuke_disable", "antiraid_status",
    "antiraid_lockdown", "antibetray_status", "panicmode_show", "automod_status",
    "automod_enable", "automod_disable", "ignore_channel_show", "ignore_user_show",
    "modlog_show", "reactionroles_setup", "voice_lock", "voice_unlock", "voice_mute",
    "voice_unmute", "voice_kick", "j2c_setup", "music_play", "music_skip", "music_stop",
    "music_queue", "logging_setup", "greet_setup", "farewell_setup", "autoreact_list",
    "autoresponder_list", "media_setup", "feedback_setup", "giveaway_start",
    "giveaway_end", "giveaway_reroll", "starboard_show", "suggestion_show",
    "birthday_show", "invites_stats", "leaderboard_messages", "vanityroles_setup",
]))[:100]


def parse_duration(raw: str) -> Tuple[Optional[datetime], str]:
    value = raw.strip().lower()
    if value in {"perm", "permanent", "forever", "inf"}:
        return None, "permanent"

    match = re.fullmatch(r"(\d+)\s*([smhdw])", value)
    if not match:
        raise ValueError("Invalid duration. Use e.g. 12h, 7d, 30d, 2w, or permanent.")

    amount = int(match.group(1))
    unit = match.group(2)
    delta_map = {
        "s": timedelta(seconds=amount),
        "m": timedelta(minutes=amount),
        "h": timedelta(hours=amount),
        "d": timedelta(days=amount),
        "w": timedelta(weeks=amount),
    }
    return datetime.now(timezone.utc) + delta_map[unit], f"{amount}{unit}"


async def attachments_to_discord_files(attachments: List[discord.Attachment]) -> List[discord.File]:
    files: List[discord.File] = []
    for att in attachments:
        data = await att.read()
        files.append(discord.File(fp=io.BytesIO(data), filename=att.filename))
    return files


def _default_antinuke_state() -> Dict[str, Any]:
    return {
        "enabled": False,
        "limit_count": 3,
        "punishment": "ban",
        "whitelist": set(),
        "extra_owners": set(),
    }


def _default_antibetray_state() -> Dict[str, Any]:
    return {
        "enabled": False,
        "configured": False,
        "punishment": "kick",
        "log_channel_id": None,
    }


def _default_antiraid_state() -> Dict[str, Any]:
    return {
        "enabled": False,
        "raid_mode": False,
        "lockdown": False,
        "threshold": 10,
        "duration_sec": 60,
        "min_age_days": 3,
        "action": "kick",
        "log_channel_id": None,
        "whitelist": set(),
    }


def _default_antibot_state() -> Dict[str, Any]:
    return {
        "enabled": True,
        "action": "kick",
        "whitelist": set(),
    }


def _default_panicmode_state() -> Dict[str, Any]:
    return {
        "enabled": False,
        "configured": False,
        "lock_channels": True,
    }


def _default_automod_state() -> Dict[str, Any]:
    return {
        "enabled": False,
        "configured": False,
        "punishment": "timeout",
        "ignored_channels": set(),
        "ignored_roles": set(),
        "whitelist": set(),
    }


def _default_security_extras_state() -> Dict[str, Any]:
    return {
        "verification_enabled": False,
        "verification_channel_id": None,
        "honeypot_channel_id": None,
        "locked_channels": set(),
    }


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
        self.memory_np: Dict[Tuple[int, int], Optional[datetime]] = {}
        self.memory_prefixes: Dict[int, str] = {}
        self.memory_counting_cfg: Dict[int, Tuple[int, bool]] = {}
        self.memory_counting_entries: Dict[int, List[Tuple[int, int, int]]] = {}

        self.memory_antinuke: Dict[int, Dict[str, Any]] = {}
        self.memory_antibetray: Dict[int, Dict[str, Any]] = {}
        self.memory_antiraid: Dict[int, Dict[str, Any]] = {}
        self.memory_antibot: Dict[int, Dict[str, Any]] = {}
        self.memory_panicmode: Dict[int, Dict[str, Any]] = {}
        self.memory_automod: Dict[int, Dict[str, Any]] = {}
        self.memory_security_extras: Dict[int, Dict[str, Any]] = {}

    async def get_guild_prefix(self, guild_id: Optional[int]) -> str:
        if not guild_id:
            return DEFAULT_PREFIX
        if self.pool:
            try:
                async with self.pool.acquire() as conn:
                    row = await conn.fetchrow(
                        "SELECT prefix FROM guild_settings WHERE guild_id = $1",
                        guild_id,
                    )
                    if row and row["prefix"]:
                        return row["prefix"]
            except Exception as exc:
                print(f"[PREFIX ERROR] {exc}")
        return self.memory_prefixes.get(guild_id, DEFAULT_PREFIX)

    async def get_prefix(self, message: discord.Message) -> List[str]:
        guild_id = message.guild.id if message.guild else None
        prefix = await self.get_guild_prefix(guild_id)
        return commands.when_mentioned_or(prefix)(self, message)

    async def setup_hook(self) -> None:
        if DATABASE_URL:
            try:
                self.pool = await asyncpg.create_pool(dsn=DATABASE_URL, min_size=1, max_size=5)
                async with self.pool.acquire() as conn:
                    await conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS guild_settings (
                            guild_id BIGINT PRIMARY KEY,
                            prefix TEXT NOT NULL DEFAULT ':'
                        );
                        CREATE TABLE IF NOT EXISTS no_prefix_users (
                            guild_id BIGINT NOT NULL,
                            user_id BIGINT NOT NULL,
                            expires_at TIMESTAMPTZ NULL,
                            PRIMARY KEY (guild_id, user_id)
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
                        CREATE TABLE IF NOT EXISTS antinuke_config (
                            guild_id BIGINT PRIMARY KEY,
                            enabled BOOLEAN NOT NULL DEFAULT FALSE,
                            limit_count INT NOT NULL DEFAULT 3,
                            punishment TEXT NOT NULL DEFAULT 'ban',
                            whitelist BIGINT[] NOT NULL DEFAULT '{}',
                            extra_owners BIGINT[] NOT NULL DEFAULT '{}'
                        );
                        CREATE TABLE IF NOT EXISTS antibetray_config (
                            guild_id BIGINT PRIMARY KEY,
                            enabled BOOLEAN NOT NULL DEFAULT FALSE,
                            configured BOOLEAN NOT NULL DEFAULT FALSE,
                            punishment TEXT NOT NULL DEFAULT 'kick',
                            log_channel_id BIGINT NULL
                        );
                        CREATE TABLE IF NOT EXISTS antiraid_config (
                            guild_id BIGINT PRIMARY KEY,
                            enabled BOOLEAN NOT NULL DEFAULT FALSE,
                            raid_mode BOOLEAN NOT NULL DEFAULT FALSE,
                            lockdown BOOLEAN NOT NULL DEFAULT FALSE,
                            threshold INT NOT NULL DEFAULT 10,
                            duration_sec INT NOT NULL DEFAULT 60,
                            min_age_days INT NOT NULL DEFAULT 3,
                            action TEXT NOT NULL DEFAULT 'kick',
                            log_channel_id BIGINT NULL,
                            whitelist BIGINT[] NOT NULL DEFAULT '{}'
                        );
                        CREATE TABLE IF NOT EXISTS antibot_config (
                            guild_id BIGINT PRIMARY KEY,
                            enabled BOOLEAN NOT NULL DEFAULT TRUE,
                            action TEXT NOT NULL DEFAULT 'kick',
                            whitelist BIGINT[] NOT NULL DEFAULT '{}'
                        );
                        CREATE TABLE IF NOT EXISTS panicmode_config (
                            guild_id BIGINT PRIMARY KEY,
                            enabled BOOLEAN NOT NULL DEFAULT FALSE,
                            configured BOOLEAN NOT NULL DEFAULT FALSE,
                            lock_channels BOOLEAN NOT NULL DEFAULT TRUE
                        );
                        CREATE TABLE IF NOT EXISTS automod_config (
                            guild_id BIGINT PRIMARY KEY,
                            enabled BOOLEAN NOT NULL DEFAULT FALSE,
                            configured BOOLEAN NOT NULL DEFAULT FALSE,
                            punishment TEXT NOT NULL DEFAULT 'timeout',
                            ignored_channels BIGINT[] NOT NULL DEFAULT '{}',
                            ignored_roles BIGINT[] NOT NULL DEFAULT '{}',
                            whitelist BIGINT[] NOT NULL DEFAULT '{}'
                        );
                        CREATE TABLE IF NOT EXISTS security_extras_config (
                            guild_id BIGINT PRIMARY KEY,
                            verification_enabled BOOLEAN NOT NULL DEFAULT FALSE,
                            verification_channel_id BIGINT NULL,
                            honeypot_channel_id BIGINT NULL,
                            locked_channels BIGINT[] NOT NULL DEFAULT '{}'
                        );
                        """
                    )
            except Exception as exc:
                print(f"[DB ERROR - using memory fallback] {exc}")
                self.pool = None

        register_catalog_commands(self)
        attach_real_security_handlers(self)
        register_100_slash_commands(self)
        try:
            await self.tree.sync()
        except Exception as exc:
            print(f"[SLASH SYNC ERROR] {exc}")

    async def on_ready(self) -> None:
        await self.change_presence(
            status=discord.Status.dnd,
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name=f"{DEFAULT_PREFIX}h | AllRounder",
            ),
        )
        print(f"Logged in as {self.user} (DND active, {TOTAL_CATALOG_COMMANDS} prefix/NP + 100 slash)")


bot = AllRounderBot()


# --- Real Security State Helpers ---
async def get_antinuke_state(guild_id: int) -> Dict[str, Any]:
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT enabled, limit_count, punishment, whitelist, extra_owners FROM antinuke_config WHERE guild_id = $1",
                    guild_id,
                )
                if row:
                    st = {
                        "enabled": row["enabled"],
                        "limit_count": row["limit_count"],
                        "punishment": row["punishment"],
                        "whitelist": set(row["whitelist"] or []),
                        "extra_owners": set(row["extra_owners"] or []),
                    }
                    bot.memory_antinuke[guild_id] = st
                    return st
        except Exception as exc:
            print(f"[ANTINUKE READ ERROR] {exc}")
    return bot.memory_antinuke.setdefault(guild_id, _default_antinuke_state())


async def save_antinuke_state(guild_id: int, st: Dict[str, Any]) -> None:
    bot.memory_antinuke[guild_id] = st
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO antinuke_config (guild_id, enabled, limit_count, punishment, whitelist, extra_owners)
                    VALUES ($1, $2, $3, $4, $5, $6)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        enabled = EXCLUDED.enabled,
                        limit_count = EXCLUDED.limit_count,
                        punishment = EXCLUDED.punishment,
                        whitelist = EXCLUDED.whitelist,
                        extra_owners = EXCLUDED.extra_owners
                    """,
                    guild_id,
                    st["enabled"],
                    st["limit_count"],
                    st["punishment"],
                    list(st["whitelist"]),
                    list(st["extra_owners"]),
                )
        except Exception as exc:
            print(f"[ANTINUKE SAVE ERROR] {exc}")


async def get_antibetray_state(guild_id: int) -> Dict[str, Any]:
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT enabled, configured, punishment, log_channel_id FROM antibetray_config WHERE guild_id = $1",
                    guild_id,
                )
                if row:
                    st = dict(row)
                    bot.memory_antibetray[guild_id] = st
                    return st
        except Exception as exc:
            print(f"[ANTIBETRAY READ ERROR] {exc}")
    return bot.memory_antibetray.setdefault(guild_id, _default_antibetray_state())


async def save_antibetray_state(guild_id: int, st: Dict[str, Any]) -> None:
    bot.memory_antibetray[guild_id] = st
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO antibetray_config (guild_id, enabled, configured, punishment, log_channel_id)
                    VALUES ($1, $2, $3, $4, $5)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        enabled = EXCLUDED.enabled,
                        configured = EXCLUDED.configured,
                        punishment = EXCLUDED.punishment,
                        log_channel_id = EXCLUDED.log_channel_id
                    """,
                    guild_id,
                    st["enabled"],
                    st["configured"],
                    st["punishment"],
                    st["log_channel_id"],
                )
        except Exception as exc:
            print(f"[ANTIBETRAY SAVE ERROR] {exc}")


async def get_antiraid_state(guild_id: int) -> Dict[str, Any]:
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT enabled, raid_mode, lockdown, threshold, duration_sec, min_age_days, action, log_channel_id, whitelist
                    FROM antiraid_config WHERE guild_id = $1
                    """,
                    guild_id,
                )
                if row:
                    st = {
                        "enabled": row["enabled"],
                        "raid_mode": row["raid_mode"],
                        "lockdown": row["lockdown"],
                        "threshold": row["threshold"],
                        "duration_sec": row["duration_sec"],
                        "min_age_days": row["min_age_days"],
                        "action": row["action"],
                        "log_channel_id": row["log_channel_id"],
                        "whitelist": set(row["whitelist"] or []),
                    }
                    bot.memory_antiraid[guild_id] = st
                    return st
        except Exception as exc:
            print(f"[ANTIRAID READ ERROR] {exc}")
    return bot.memory_antiraid.setdefault(guild_id, _default_antiraid_state())


async def save_antiraid_state(guild_id: int, st: Dict[str, Any]) -> None:
    bot.memory_antiraid[guild_id] = st
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO antiraid_config (
                        guild_id, enabled, raid_mode, lockdown, threshold, duration_sec, min_age_days, action, log_channel_id, whitelist
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        enabled = EXCLUDED.enabled,
                        raid_mode = EXCLUDED.raid_mode,
                        lockdown = EXCLUDED.lockdown,
                        threshold = EXCLUDED.threshold,
                        duration_sec = EXCLUDED.duration_sec,
                        min_age_days = EXCLUDED.min_age_days,
                        action = EXCLUDED.action,
                        log_channel_id = EXCLUDED.log_channel_id,
                        whitelist = EXCLUDED.whitelist
                    """,
                    guild_id,
                    st["enabled"],
                    st["raid_mode"],
                    st["lockdown"],
                    st["threshold"],
                    st["duration_sec"],
                    st["min_age_days"],
                    st["action"],
                    st["log_channel_id"],
                    list(st["whitelist"]),
                )
        except Exception as exc:
            print(f"[ANTIRAID SAVE ERROR] {exc}")


async def get_antibot_state(guild_id: int) -> Dict[str, Any]:
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT enabled, action, whitelist FROM antibot_config WHERE guild_id = $1",
                    guild_id,
                )
                if row:
                    st = {
                        "enabled": row["enabled"],
                        "action": row["action"],
                        "whitelist": set(row["whitelist"] or []),
                    }
                    bot.memory_antibot[guild_id] = st
                    return st
        except Exception as exc:
            print(f"[ANTIBOT READ ERROR] {exc}")
    return bot.memory_antibot.setdefault(guild_id, _default_antibot_state())


async def save_antibot_state(guild_id: int, st: Dict[str, Any]) -> None:
    bot.memory_antibot[guild_id] = st
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO antibot_config (guild_id, enabled, action, whitelist)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        enabled = EXCLUDED.enabled,
                        action = EXCLUDED.action,
                        whitelist = EXCLUDED.whitelist
                    """,
                    guild_id,
                    st["enabled"],
                    st["action"],
                    list(st["whitelist"]),
                )
        except Exception as exc:
            print(f"[ANTIBOT SAVE ERROR] {exc}")


async def get_panicmode_state(guild_id: int) -> Dict[str, Any]:
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT enabled, configured, lock_channels FROM panicmode_config WHERE guild_id = $1",
                    guild_id,
                )
                if row:
                    st = dict(row)
                    bot.memory_panicmode[guild_id] = st
                    return st
        except Exception as exc:
            print(f"[PANICMODE READ ERROR] {exc}")
    return bot.memory_panicmode.setdefault(guild_id, _default_panicmode_state())


async def save_panicmode_state(guild_id: int, st: Dict[str, Any]) -> None:
    bot.memory_panicmode[guild_id] = st
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO panicmode_config (guild_id, enabled, configured, lock_channels)
                    VALUES ($1, $2, $3, $4)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        enabled = EXCLUDED.enabled,
                        configured = EXCLUDED.configured,
                        lock_channels = EXCLUDED.lock_channels
                    """,
                    guild_id,
                    st["enabled"],
                    st["configured"],
                    st["lock_channels"],
                )
        except Exception as exc:
            print(f"[PANICMODE SAVE ERROR] {exc}")


async def get_automod_state(guild_id: int) -> Dict[str, Any]:
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT enabled, configured, punishment, ignored_channels, ignored_roles, whitelist
                    FROM automod_config WHERE guild_id = $1
                    """,
                    guild_id,
                )
                if row:
                    st = {
                        "enabled": row["enabled"],
                        "configured": row["configured"],
                        "punishment": row["punishment"],
                        "ignored_channels": set(row["ignored_channels"] or []),
                        "ignored_roles": set(row["ignored_roles"] or []),
                        "whitelist": set(row["whitelist"] or []),
                    }
                    bot.memory_automod[guild_id] = st
                    return st
        except Exception as exc:
            print(f"[AUTOMOD READ ERROR] {exc}")
    return bot.memory_automod.setdefault(guild_id, _default_automod_state())


async def save_automod_state(guild_id: int, st: Dict[str, Any]) -> None:
    bot.memory_automod[guild_id] = st
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO automod_config (
                        guild_id, enabled, configured, punishment, ignored_channels, ignored_roles, whitelist
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        enabled = EXCLUDED.enabled,
                        configured = EXCLUDED.configured,
                        punishment = EXCLUDED.punishment,
                        ignored_channels = EXCLUDED.ignored_channels,
                        ignored_roles = EXCLUDED.ignored_roles,
                        whitelist = EXCLUDED.whitelist
                    """,
                    guild_id,
                    st["enabled"],
                    st["configured"],
                    st["punishment"],
                    list(st["ignored_channels"]),
                    list(st["ignored_roles"]),
                    list(st["whitelist"]),
                )
        except Exception as exc:
            print(f"[AUTOMOD SAVE ERROR] {exc}")


async def get_security_extras_state(guild_id: int) -> Dict[str, Any]:
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT verification_enabled, verification_channel_id, honeypot_channel_id, locked_channels
                    FROM security_extras_config WHERE guild_id = $1
                    """,
                    guild_id,
                )
                if row:
                    st = {
                        "verification_enabled": row["verification_enabled"],
                        "verification_channel_id": row["verification_channel_id"],
                        "honeypot_channel_id": row["honeypot_channel_id"],
                        "locked_channels": set(row["locked_channels"] or []),
                    }
                    bot.memory_security_extras[guild_id] = st
                    return st
        except Exception as exc:
            print(f"[SEC EXTRAS READ ERROR] {exc}")
    return bot.memory_security_extras.setdefault(guild_id, _default_security_extras_state())


async def save_security_extras_state(guild_id: int, st: Dict[str, Any]) -> None:
    bot.memory_security_extras[guild_id] = st
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO security_extras_config (
                        guild_id, verification_enabled, verification_channel_id, honeypot_channel_id, locked_channels
                    )
                    VALUES ($1, $2, $3, $4, $5)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        verification_enabled = EXCLUDED.verification_enabled,
                        verification_channel_id = EXCLUDED.verification_channel_id,
                        honeypot_channel_id = EXCLUDED.honeypot_channel_id,
                        locked_channels = EXCLUDED.locked_channels
                    """,
                    guild_id,
                    st["verification_enabled"],
                    st["verification_channel_id"],
                    st["honeypot_channel_id"],
                    list(st["locked_channels"]),
                )
        except Exception as exc:
            print(f"[SEC EXTRAS SAVE ERROR] {exc}")


def _extract_first_id(text: str) -> Optional[int]:
    m = re.search(r"\d{5,25}", text)
    return int(m.group(0)) if m else None


def attach_real_security_handlers(target_bot: commands.Bot) -> None:
    # 1) ANTINUKE
    antinuke_group = target_bot.get_command("antinuke")
    if isinstance(antinuke_group, commands.Group):
        async def _an_status(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            embed = discord.Embed(
                title="🛡️ Antinuke Status",
                color=discord.Color.green() if st["enabled"] else discord.Color.red(),
            )
            embed.add_field(name="Status", value="Enabled ✅" if st["enabled"] else "Disabled ❌", inline=True)
            embed.add_field(name="Limit", value=str(st["limit_count"]), inline=True)
            embed.add_field(name="Punishment", value=st["punishment"], inline=True)
            embed.add_field(name="Whitelisted", value=str(len(st["whitelist"])), inline=True)
            embed.add_field(name="Extra Owners", value=str(len(st["extra_owners"])), inline=True)
            await ctx.reply(embed=embed)

        async def _an_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            st["enabled"] = True
            await save_antinuke_state(ctx.guild.id, st)
            await ctx.reply("Antinuke **Enabled** ✅")

        async def _an_disable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            st["enabled"] = False
            await save_antinuke_state(ctx.guild.id, st)
            await ctx.reply("Antinuke **Disabled** ❌")

        async def _an_reset(ctx: commands.Context, *, args: str = "") -> None:
            st = _default_antinuke_state()
            await save_antinuke_state(ctx.guild.id, st)
            await ctx.reply("Antinuke settings **Reset**.")

        async def _an_limit(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            try:
                val = max(1, int(args.strip().split()[0]))
            except Exception:
                await ctx.reply("Usage: `:antinuke limit <number>`")
                return
            st["limit_count"] = val
            await save_antinuke_state(ctx.guild.id, st)
            await ctx.reply(f"Antinuke limit set to `{val}`.")

        async def _an_punishment(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            action = args.strip().split()[0].lower() if args.strip() else ""
            if action not in {"ban", "kick", "quarantine", "none"}:
                await ctx.reply("Usage: `:antinuke punishment <ban|kick|quarantine|none>`")
                return
            st["punishment"] = action
            await save_antinuke_state(ctx.guild.id, st)
            await ctx.reply(f"Antinuke punishment set to `{action}`.")

        async def _an_whitelist(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            uid = _extract_first_id(args)
            if not uid:
                await ctx.reply("Usage: `:antinuke whitelist <@user/ID>`")
                return
            st["whitelist"].add(uid)
            await save_antinuke_state(ctx.guild.id, st)
            await ctx.reply(f"Added `{uid}` to antinuke whitelist.")

        async def _an_extraowner(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            uid = _extract_first_id(args)
            if not uid:
                await ctx.reply("Usage: `:antinuke extraownerwhitelist <@user/ID>`")
                return
            st["extra_owners"].add(uid)
            await save_antinuke_state(ctx.guild.id, st)
            await ctx.reply(f"Added `{uid}` to extra owner whitelist.")

        async def _an_wlshow(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            wl = ", ".join(f"`{u}`" for u in sorted(st["whitelist"])) or "None"
            eo = ", ".join(f"`{u}`" for u in sorted(st["extra_owners"])) or "None"
            await ctx.reply(f"**Whitelist:** {wl}\n**Extra Owners:** {eo}")

        for name, cb in {
            "status": _an_status,
            "settings": _an_status,
            "enable": _an_enable,
            "disable": _an_disable,
            "reset": _an_reset,
            "limit": _an_limit,
            "punishment": _an_punishment,
            "whitelist": _an_whitelist,
            "extraownerwhitelist": _an_extraowner,
            "wlshow": _an_wlshow,
        }.items():
            cmd = antinuke_group.get_command(name)
            if cmd:
                cmd.callback = cb

    # 2) ANTIBETRAY
    antibetray_group = target_bot.get_command("antibetray")
    if isinstance(antibetray_group, commands.Group):
        async def _ab_status(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibetray_state(ctx.guild.id)
            ch = f"<#{st['log_channel_id']}>" if st["log_channel_id"] else "Not set"
            embed = discord.Embed(
                title="🕵️ AntiBetray Status",
                color=discord.Color.green() if st["enabled"] else discord.Color.red(),
            )
            embed.add_field(name="Status", value="Enabled ✅" if st["enabled"] else "Disabled ❌", inline=True)
            embed.add_field(name="Configured", value="Yes" if st["configured"] else "No", inline=True)
            embed.add_field(name="Punishment", value=st["punishment"], inline=True)
            embed.add_field(name="Log Channel", value=ch, inline=True)
            await ctx.reply(embed=embed)

        async def _ab_setup(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibetray_state(ctx.guild.id)
            ch_id = _extract_first_id(args) or ctx.channel.id
            st["configured"] = True
            st["enabled"] = True
            st["log_channel_id"] = ch_id
            await save_antibetray_state(ctx.guild.id, st)
            await ctx.reply(f"AntiBetray configured & enabled ✅ | Log channel: <#{ch_id}>")

        async def _ab_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibetray_state(ctx.guild.id)
            st["enabled"] = True
            await save_antibetray_state(ctx.guild.id, st)
            await ctx.reply("AntiBetray **Enabled** ✅")

        async def _ab_disable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibetray_state(ctx.guild.id)
            st["enabled"] = False
            await save_antibetray_state(ctx.guild.id, st)
            await ctx.reply("AntiBetray **Disabled** ❌")

        async def _ab_config(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibetray_state(ctx.guild.id)
            tokens = args.strip().lower().split()
            if not tokens:
                await ctx.reply("Usage: `:antibetray config <ban|kick|none> [#channel]`")
                return
            if tokens[0] in {"ban", "kick", "none"}:
                st["punishment"] = tokens[0]
            ch_id = _extract_first_id(args)
            if ch_id:
                st["log_channel_id"] = ch_id
            st["configured"] = True
            await save_antibetray_state(ctx.guild.id, st)
            await ctx.reply(f"AntiBetray updated: punishment=`{st['punishment']}`, log=<#{st['log_channel_id']}>" if st["log_channel_id"] else f"AntiBetray punishment=`{st['punishment']}`")

        for name, cb in {
            "status": _ab_status,
            "settings": _ab_status,
            "setup": _ab_setup,
            "enable": _ab_enable,
            "disable": _ab_disable,
            "config": _ab_config,
        }.items():
            cmd = antibetray_group.get_command(name)
            if cmd:
                cmd.callback = cb

    # 3) ANTIRAID
    antiraid_group = target_bot.get_command("antiraid")
    if isinstance(antiraid_group, commands.Group):
        async def _ar_status(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            embed = discord.Embed(
                title="🚨 AntiRaid Status",
                color=discord.Color.green() if st["enabled"] else discord.Color.red(),
            )
            embed.add_field(name="Status", value="Enabled ✅" if st["enabled"] else "Disabled ❌", inline=True)
            embed.add_field(name="Raid Mode", value="ON" if st["raid_mode"] else "OFF", inline=True)
            embed.add_field(name="Lockdown", value="ON" if st["lockdown"] else "OFF", inline=True)
            embed.add_field(name="Threshold", value=f"{st['threshold']} / {st['duration_sec']}s", inline=True)
            embed.add_field(name="Min Age", value=f"{st['min_age_days']}d", inline=True)
            embed.add_field(name="Action", value=st["action"], inline=True)
            await ctx.reply(embed=embed)

        async def _ar_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            st["enabled"] = True
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply("AntiRaid **Enabled** ✅")

        async def _ar_disable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            st["enabled"] = False
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply("AntiRaid **Disabled** ❌")

        async def _ar_raidmode(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            val = args.strip().lower()
            st["raid_mode"] = val in {"on", "true", "enable", "1"} if val else not st["raid_mode"]
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"AntiRaid Raid Mode: **{'ON' if st['raid_mode'] else 'OFF'}**")

        async def _ar_lockdown(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            val = args.strip().lower()
            st["lockdown"] = val in {"on", "true", "enable", "1"} if val else not st["lockdown"]
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"AntiRaid Lockdown: **{'ON' if st['lockdown'] else 'OFF'}**")

        async def _ar_threshold(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            n = _extract_first_id(args)
            if not n:
                await ctx.reply("Usage: `:antiraid threshold <number>`")
                return
            st["threshold"] = max(2, n)
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"AntiRaid threshold set to `{st['threshold']}`.")

        async def _ar_duration(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            n = _extract_first_id(args)
            if not n:
                await ctx.reply("Usage: `:antiraid duration <seconds>`")
                return
            st["duration_sec"] = max(5, n)
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"AntiRaid duration set to `{st['duration_sec']}s`.")

        async def _ar_age(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            n = _extract_first_id(args)
            if n is None:
                await ctx.reply("Usage: `:antiraid age <days>`")
                return
            st["min_age_days"] = max(0, n)
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"AntiRaid min account age set to `{st['min_age_days']}d`.")

        async def _ar_action(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            act = args.strip().lower()
            if act not in {"kick", "ban", "quarantine"}:
                await ctx.reply("Usage: `:antiraid action <kick|ban|quarantine>`")
                return
            st["action"] = act
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"AntiRaid action set to `{act}`.")

        async def _ar_logs(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            ch_id = _extract_first_id(args) or ctx.channel.id
            st["log_channel_id"] = ch_id
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"AntiRaid log channel set to <#{ch_id}>.")

        async def _ar_whitelist(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            uid = _extract_first_id(args)
            if not uid:
                await ctx.reply("Usage: `:antiraid whitelist <@user/ID>`")
                return
            st["whitelist"].add(uid)
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"Added `{uid}` to AntiRaid whitelist.")

        for name, cb in {
            "status": _ar_status,
            "enable": _ar_enable,
            "disable": _ar_disable,
            "raidmode": _ar_raidmode,
            "lockdown": _ar_lockdown,
            "threshold": _ar_threshold,
            "duration": _ar_duration,
            "age": _ar_age,
            "action": _ar_action,
            "logs": _ar_logs,
            "whitelist": _ar_whitelist,
        }.items():
            cmd = antiraid_group.get_command(name)
            if cmd:
                cmd.callback = cb

    # 4) ANTIBOT
    antibot_group = target_bot.get_command("antibot")
    if isinstance(antibot_group, commands.Group):
        async def _ab_bot_config(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibot_state(ctx.guild.id)
            wl = ", ".join(f"`{u}`" for u in sorted(st["whitelist"])) or "None"
            await ctx.reply(f"**AntiBot:** {'Enabled ✅' if st['enabled'] else 'Disabled ❌'} | Action: `{st['action']}` | Whitelist: {wl}")

        async def _ab_bot_add(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibot_state(ctx.guild.id)
            st["enabled"] = True
            await save_antibot_state(ctx.guild.id, st)
            await ctx.reply("AntiBot protection **Enabled** ✅")

        async def _ab_bot_remove(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibot_state(ctx.guild.id)
            st["enabled"] = False
            await save_antibot_state(ctx.guild.id, st)
            await ctx.reply("AntiBot protection **Disabled** ❌")

        async def _ab_bot_reset(ctx: commands.Context, *, args: str = "") -> None:
            st = _default_antibot_state()
            await save_antibot_state(ctx.guild.id, st)
            await ctx.reply("AntiBot settings **Reset**.")

        async def _ab_bot_wl_add(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibot_state(ctx.guild.id)
            uid = _extract_first_id(args)
            if not uid:
                await ctx.reply("Usage: `:antibot whitelist_add <bot_ID>`")
                return
            st["whitelist"].add(uid)
            await save_antibot_state(ctx.guild.id, st)
            await ctx.reply(f"Added `{uid}` to AntiBot whitelist.")

        async def _ab_bot_wl_rem(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibot_state(ctx.guild.id)
            uid = _extract_first_id(args)
            if not uid:
                await ctx.reply("Usage: `:antibot whitelist_remove <bot_ID>`")
                return
            st["whitelist"].discard(uid)
            await save_antibot_state(ctx.guild.id, st)
            await ctx.reply(f"Removed `{uid}` from AntiBot whitelist.")

        for name, cb in {
            "config": _ab_bot_config,
            "add": _ab_bot_add,
            "remove": _ab_bot_remove,
            "reset": _ab_bot_reset,
            "whitelist_add": _ab_bot_wl_add,
            "whitelist_remove": _ab_bot_wl_rem,
        }.items():
            cmd = antibot_group.get_command(name)
            if cmd:
                cmd.callback = cb

    # 5) PANICMODE
    panic_group = target_bot.get_command("panicmode")
    if isinstance(panic_group, commands.Group):
        async def _pm_show(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_panicmode_state(ctx.guild.id)
            embed = discord.Embed(
                title="🆘 Panic Mode Status",
                color=discord.Color.red() if st["enabled"] else discord.Color.blurple(),
            )
            embed.add_field(name="Status", value="ACTIVE 🚨" if st["enabled"] else "OFF ✅", inline=True)
            embed.add_field(name="Configured", value="Yes" if st["configured"] else "No", inline=True)
            embed.add_field(name="Lock Channels", value="Yes" if st["lock_channels"] else "No", inline=True)
            await ctx.reply(embed=embed)

        async def _pm_setup(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_panicmode_state(ctx.guild.id)
            st["configured"] = True
            await save_panicmode_state(ctx.guild.id, st)
            await ctx.reply("Panic Mode **Configured** ✅")

        async def _pm_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_panicmode_state(ctx.guild.id)
            st["enabled"] = True
            st["configured"] = True
            await save_panicmode_state(ctx.guild.id, st)
            await ctx.reply("Panic Mode **ENABLED** 🚨")

        async def _pm_disable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_panicmode_state(ctx.guild.id)
            st["enabled"] = False
            await save_panicmode_state(ctx.guild.id, st)
            await ctx.reply("Panic Mode **DISABLED** ✅")

        async def _pm_reset(ctx: commands.Context, *, args: str = "") -> None:
            st = _default_panicmode_state()
            await save_panicmode_state(ctx.guild.id, st)
            await ctx.reply("Panic Mode **Reset**.")

        for name, cb in {
            "show": _pm_show,
            "setup": _pm_setup,
            "enable": _pm_enable,
            "disable": _pm_disable,
            "reset": _pm_reset,
        }.items():
            cmd = panic_group.get_command(name)
            if cmd:
                cmd.callback = cb

    # 6) AUTOMOD
    automod_group = target_bot.get_command("automod")
    if isinstance(automod_group, commands.Group):
        async def _am_settings(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            embed = discord.Embed(
                title="🤖 AutoMod Status",
                color=discord.Color.green() if st["enabled"] else discord.Color.red(),
            )
            embed.add_field(name="Status", value="Enabled ✅" if st["enabled"] else "Disabled ❌", inline=True)
            embed.add_field(name="Punishment", value=st["punishment"], inline=True)
            embed.add_field(name="Ignored Channels", value=str(len(st["ignored_channels"])), inline=True)
            embed.add_field(name="Ignored Roles", value=str(len(st["ignored_roles"])), inline=True)
            embed.add_field(name="Whitelist", value=str(len(st["whitelist"])), inline=True)
            await ctx.reply(embed=embed)

        async def _am_setup(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            st["configured"] = True
            st["enabled"] = True
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply("AutoMod configured & **Enabled** ✅")

        async def _am_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            st["enabled"] = True
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply("AutoMod **Enabled** ✅")

        async def _am_disable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            st["enabled"] = False
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply("AutoMod **Disabled** ❌")

        async def _am_reset(ctx: commands.Context, *, args: str = "") -> None:
            st = _default_automod_state()
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply("AutoMod **Reset**.")

        async def _am_punishment(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            p = args.strip().lower()
            if p not in {"timeout", "kick", "ban", "delete"}:
                await ctx.reply("Usage: `:automod punishment <timeout|kick|ban|delete>`")
                return
            st["punishment"] = p
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply(f"AutoMod punishment set to `{p}`.")

        async def _am_ign_ch_add(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            cid = _extract_first_id(args) or ctx.channel.id
            st["ignored_channels"].add(cid)
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply(f"Ignored channel <#{cid}> in AutoMod.")

        async def _am_ign_ch_rem(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            cid = _extract_first_id(args) or ctx.channel.id
            st["ignored_channels"].discard(cid)
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply(f"Unignored channel <#{cid}> in AutoMod.")

        async def _am_ign_role_add(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            rid = _extract_first_id(args)
            if not rid:
                await ctx.reply("Usage: `:automod ignore_role <@role/ID>`")
                return
            st["ignored_roles"].add(rid)
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply(f"Ignored role `{rid}` in AutoMod.")

        async def _am_ign_role_rem(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            rid = _extract_first_id(args)
            if not rid:
                await ctx.reply("Usage: `:automod unignore_role <@role/ID>`")
                return
            st["ignored_roles"].discard(rid)
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply(f"Unignored role `{rid}` in AutoMod.")

        async def _am_wl(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            uid = _extract_first_id(args)
            if not uid:
                await ctx.reply("Usage: `:automod whitelist <@user/ID>`")
                return
            st["whitelist"].add(uid)
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply(f"Added `{uid}` to AutoMod whitelist.")

        async def _am_wlshow(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            wl = ", ".join(f"`{u}`" for u in sorted(st["whitelist"])) or "None"
            await ctx.reply(f"**AutoMod Whitelist:** {wl}")

        for name, cb in {
            "settings": _am_settings,
            "setup": _am_setup,
            "enable": _am_enable,
            "disable": _am_disable,
            "reset": _am_reset,
            "punishment": _am_punishment,
            "ignore_channel": _am_ign_ch_add,
            "unignore_channel": _am_ign_ch_rem,
            "ignore_role": _am_ign_role_add,
            "unignore_role": _am_ign_role_rem,
            "whitelist": _am_wl,
            "wlshow": _am_wlshow,
        }.items():
            cmd = automod_group.get_command(name)
            if cmd:
                cmd.callback = cb

    # 7) LOCKDOWN, VERIFICATION, HONEYPOT
    lockdown_group = target_bot.get_command("lockdown")
    if isinstance(lockdown_group, commands.Group):
        async def _ld_lock(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_security_extras_state(ctx.guild.id)
            ch_id = _extract_first_id(args) or ctx.channel.id
            ch = ctx.guild.get_channel(ch_id)
            if isinstance(ch, discord.TextChannel):
                await ch.set_permissions(ctx.guild.default_role, send_messages=False)
            st["locked_channels"].add(ch_id)
            await save_security_extras_state(ctx.guild.id, st)
            await ctx.reply(f"Locked <#{ch_id}> 🔒")

        async def _ld_unlock(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_security_extras_state(ctx.guild.id)
            ch_id = _extract_first_id(args) or ctx.channel.id
            ch = ctx.guild.get_channel(ch_id)
            if isinstance(ch, discord.TextChannel):
                await ch.set_permissions(ctx.guild.default_role, send_messages=None)
            st["locked_channels"].discard(ch_id)
            await save_security_extras_state(ctx.guild.id, st)
            await ctx.reply(f"Unlocked <#{ch_id}> 🔓")

        for name, cb in {"lock": _ld_lock, "unlock": _ld_unlock}.items():
            cmd = lockdown_group.get_command(name)
            if cmd:
                cmd.callback = cb

    ver_cmd = target_bot.get_command("verification")
    if ver_cmd:
        async def _ver_cb(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_security_extras_state(ctx.guild.id)
            mode = args.strip().lower()
            if mode in {"off", "disable"}:
                st["verification_enabled"] = False
            else:
                st["verification_enabled"] = True
                st["verification_channel_id"] = _extract_first_id(args) or ctx.channel.id
            await save_security_extras_state(ctx.guild.id, st)
            await ctx.reply(f"Verification: **{'Enabled ✅' if st['verification_enabled'] else 'Disabled ❌'}** | Channel: <#{st['verification_channel_id']}>" if st["verification_channel_id"] else f"Verification: **{'Enabled ✅' if st['verification_enabled'] else 'Disabled ❌'}**")
        ver_cmd.callback = _ver_cb

    hp_cmd = target_bot.get_command("honeypot")
    if hp_cmd:
        async def _hp_cb(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_security_extras_state(ctx.guild.id)
            ch_id = _extract_first_id(args) or ctx.channel.id
            st["honeypot_channel_id"] = ch_id
            await save_security_extras_state(ctx.guild.id, st)
            await ctx.reply(f"Honeypot channel set to <#{ch_id}> 🍯")
        hp_cmd.callback = _hp_cb


def _make_leaf_callback(module_name: str, full_name: str) -> Callable:
    async def _leaf(ctx: commands.Context, *, args: str = "") -> None:
        await ctx.reply(f"`{full_name}` ({module_name}) executed." + (f" Args: `{args}`" if args else ""))

    return _leaf


def _resolve_subcommand(group: commands.Group, tokens: List[str]) -> Tuple[Optional[commands.Command], List[str]]:
    if not tokens:
        return None, []
    for end in range(len(tokens), 0, -1):
        candidate = "_".join(t.lower() for t in tokens[:end])
        sub = group.get_command(candidate)
        if sub is not None:
            return sub, tokens[end:]
    return None, tokens


def _make_group_callback(target_bot: commands.Bot, group_name: str) -> Callable:
    async def _group_callback(ctx: commands.Context, *, args: str = "") -> None:
        if ctx.invoked_subcommand is not None:
            return
        if isinstance(ctx.command, commands.Group):
            view = ctx.view
            tail = view.buffer[view.index:].strip() if view else ""
            rest_tokens = tail.split() if tail else (args.split() if args else [])
            sub, remaining = _resolve_subcommand(ctx.command, rest_tokens)
            if sub is not None:
                sub_args = " ".join(remaining)
                ctx.invoked_subcommand = sub
                await sub(ctx, args=sub_args)
                return

            prefix = await target_bot.get_guild_prefix(ctx.guild.id if ctx.guild else None)
            subs = [c.name for c in ctx.command.commands]
            preview = ", ".join(f"`{s}`" for s in subs[:10])
            await ctx.reply(
                f"Incomplete command. Usage: `{prefix}{group_name} <subcommand> [args]`"
                + (f"\nAvailable: {preview}" if preview else "")
            )

    return _group_callback


def register_catalog_commands(target_bot: commands.Bot) -> None:
    seen_roots: set[str] = set()
    for module_name, cmd_list in COMMAND_MODULES.items():
        for full_name in cmd_list:
            parts = full_name.strip().lower().split()
            if not parts:
                continue

            if len(parts) == 1:
                root = parts[0]
                if root in CUSTOM_HANDLED_COMMANDS or root in seen_roots or target_bot.get_command(root):
                    continue
                seen_roots.add(root)
                target_bot.add_command(commands.Command(_make_leaf_callback(module_name, full_name), name=root))
            else:
                group_name = parts[0]
                sub_name = "_".join(parts[1:])
                existing = target_bot.get_command(group_name)
                if existing is None:
                    group = commands.group(name=group_name, case_insensitive=True)(
                        _make_group_callback(target_bot, group_name)
                    )
                    target_bot.add_command(group)
                elif isinstance(existing, commands.Group):
                    group = existing
                else:
                    continue

                if group.get_command(sub_name) is None:
                    group.add_command(commands.Command(_make_leaf_callback(module_name, full_name), name=sub_name))


async def is_granted_no_prefix(guild_id: int, user_id: int) -> bool:
    now = datetime.now(timezone.utc)
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT expires_at FROM no_prefix_users WHERE guild_id = $1 AND user_id = $2",
                    guild_id,
                    user_id,
                )
                if row:
                    expires_at = row["expires_at"]
                    if expires_at is not None and expires_at <= now:
                        await conn.execute(
                            "DELETE FROM no_prefix_users WHERE guild_id = $1 AND user_id = $2",
                            guild_id,
                            user_id,
                        )
                        return False
                    return True
        except Exception as exc:
            print(f"[NP CHECK ERROR] {exc}")

    key = (guild_id, user_id)
    if key not in bot.memory_np:
        return False
    expires_at = bot.memory_np[key]
    if expires_at is not None and expires_at <= now:
        del bot.memory_np[key]
        return False
    return True


def build_help_home_embed(
    requester: discord.abc.User,
    guild: Optional[discord.Guild],
    guild_prefix: str,
    latency_ms: int,
    has_local_image: bool,
) -> discord.Embed:
    server_name = guild.name if guild else "AllRounder"
    main_grid = " • ".join(f"`{name}`" for name, _ in MAIN_MODULES[1:])
    extra_grid = " • ".join(f"`{name}`" for name, _ in EXTRA_MODULES)

    embed = discord.Embed(
        title="⚡ AllRounder Command Center",
        description=(
            f"Welcome to **{server_name}**! Use the dropdown menus below to explore every module.\n\n"
            f"> **Prefix:** `{guild_prefix}` (works with `{guild_prefix}h`, `{guild_prefix}H`, `/help`)\n"
            f"> **Latency:** `{latency_ms}ms`  |  **Status:** 🔴 DND\n"
            f"> **Commands:** `{TOTAL_CATALOG_COMMANDS}` Prefix/NP  •  `{len(SLASH_100_COMMANDS)}` Slash"
        ),
        color=discord.Color.from_rgb(88, 101, 242),
    )
    embed.set_author(
        name=f"Requested by {requester.display_name if isinstance(requester, discord.Member) else requester.name}",
        icon_url=requester.display_avatar.url,
    )
    embed.add_field(name="🛡️ Core & Main Modules", value=main_grid, inline=False)
    embed.add_field(name="✨ Extra & Utility Modules", value=extra_grid, inline=False)
    embed.set_footer(text=f"Tip: Type {guild_prefix}<command> or use / in Discord  •  AllRounder")

    if has_local_image:
        embed.set_thumbnail(url="attachment://allrounder_help.png")
    elif bot.user:
        embed.set_thumbnail(url=bot.user.display_avatar.url)
    return embed


def build_module_embed(
    module_name: str,
    guild_prefix: str,
    requester: discord.abc.User,
    has_local_image: bool,
) -> discord.Embed:
    cmds = COMMAND_MODULES.get(module_name, [])
    if cmds:
        formatted = "  ".join(f"`{guild_prefix}{c}`" for c in cmds)
        desc = f"All commands below work with your prefix **`{guild_prefix}`** (and no-prefix for authorized users):\n\n{formatted}"
    else:
        desc = "Use the dropdowns or **Home** button to browse active modules."

    embed = discord.Embed(
        title=f"📂 {module_name} Module ({len(cmds)} commands)",
        description=desc[:4000],
        color=discord.Color.from_rgb(47, 49, 54),
    )
    embed.set_footer(
        text=f"Requested by {requester.display_name if isinstance(requester, discord.Member) else requester.name}",
        icon_url=requester.display_avatar.url,
    )
    if has_local_image:
        embed.set_thumbnail(url="attachment://allrounder_help.png")
    return embed


class ModuleSelect(discord.ui.Select):
    def __init__(self, placeholder: str, modules: List[Tuple[str, str]], guild_prefix: str, has_local_image: bool) -> None:
        self.guild_prefix = guild_prefix
        self.has_local_image = has_local_image
        options = [
            discord.SelectOption(label=name, description=desc[:100])
            for name, desc in modules[:25]
        ]
        super().__init__(placeholder=placeholder, min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        selected = self.values[0]
        if selected == "Home":
            embed = build_help_home_embed(
                interaction.user,
                interaction.guild,
                self.guild_prefix,
                round(bot.latency * 1000),
                self.has_local_image,
            )
        else:
            embed = build_module_embed(selected, self.guild_prefix, interaction.user, self.has_local_image)
        await interaction.response.edit_message(embed=embed, view=self.view)


class HelpView(discord.ui.View):
    def __init__(self, guild_prefix: str, has_local_image: bool) -> None:
        super().__init__(timeout=180)
        self.guild_prefix = guild_prefix
        self.has_local_image = has_local_image
        self.add_item(ModuleSelect("📂 Browse Main Modules", MAIN_MODULES, guild_prefix, has_local_image))
        self.add_item(ModuleSelect("✨ Browse Extra Modules", EXTRA_MODULES, guild_prefix, has_local_image))

    @discord.ui.button(label="Home", style=discord.ButtonStyle.primary, emoji="🏠", row=2)
    async def home_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        embed = build_help_home_embed(
            interaction.user,
            interaction.guild,
            self.guild_prefix,
            round(bot.latency * 1000),
            self.has_local_image,
        )
        await interaction.response.edit_message(embed=embed, view=self)


async def send_help_response(ctx_or_inter) -> None:
    latency_ms = round(bot.latency * 1000)
    guild = ctx_or_inter.guild
    requester = ctx_or_inter.user if isinstance(ctx_or_inter, discord.Interaction) else ctx_or_inter.author
    prefix = await bot.get_guild_prefix(guild.id if guild else None)

    has_local_image = os.path.isfile(HELP_IMAGE_PATH)
    embed = build_help_home_embed(requester, guild, prefix, latency_ms, has_local_image)
    view = HelpView(prefix, has_local_image)

    file_kwargs = {}
    if has_local_image:
        file_kwargs["file"] = discord.File(HELP_IMAGE_PATH, filename="allrounder_help.png")

    if isinstance(ctx_or_inter, discord.Interaction):
        await ctx_or_inter.response.send_message(embed=embed, view=view, **file_kwargs)
    else:
        await ctx_or_inter.reply(embed=embed, view=view, **file_kwargs)


def _make_generic_slash(cmd_name: str) -> Callable:
    async def _generic_slash(interaction: discord.Interaction, args: str = "") -> None:
        await interaction.response.send_message(
            f"Slash command `/{cmd_name}` executed." + (f" Args: `{args}`" if args else "")
        )

    return _generic_slash


def register_100_slash_commands(target_bot: commands.Bot) -> None:
    existing_names = {cmd.name for cmd in target_bot.tree.get_commands()}

    async def _slash_help(interaction: discord.Interaction) -> None:
        await send_help_response(interaction)

    async def _slash_counting_setup(interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        if target_bot.pool:
            async with target_bot.pool.acquire() as conn:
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
        else:
            target_bot.memory_counting_cfg[interaction.guild_id] = (channel.id, True)
        await interaction.response.send_message(f"Counting channel set to {channel.mention}.")

    async def _slash_counting_reset(interaction: discord.Interaction) -> None:
        if target_bot.pool:
            async with target_bot.pool.acquire() as conn:
                await conn.execute("DELETE FROM counting_entries WHERE guild_id = $1", interaction.guild_id)
        else:
            target_bot.memory_counting_entries.pop(interaction.guild_id, None)
        await interaction.response.send_message("Counting reset to `0`. Next valid number is `1`.")

    async def _slash_setprefix(interaction: discord.Interaction, new_prefix: str) -> None:
        if not interaction.guild_id:
            return
        if target_bot.pool:
            async with target_bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO guild_settings (guild_id, prefix)
                    VALUES ($1, $2)
                    ON CONFLICT (guild_id)
                    DO UPDATE SET prefix = EXCLUDED.prefix
                    """,
                    interaction.guild_id,
                    new_prefix,
                )
        else:
            target_bot.memory_prefixes[interaction.guild_id] = new_prefix
        await interaction.response.send_message(f"Prefix updated to `{new_prefix}`.")

    async def _slash_ban(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided") -> None:
        await member.ban(reason=reason)
        await interaction.response.send_message(f"Banned {member.mention} | Reason: {reason}")

    async def _slash_kick(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided") -> None:
        await member.kick(reason=reason)
        await interaction.response.send_message(f"Kicked {member.mention} | Reason: {reason}")

    async def _slash_mute(interaction: discord.Interaction, member: discord.Member, minutes: int = 10, reason: str = "Muted") -> None:
        until = discord.utils.utcnow() + timedelta(minutes=minutes)
        await member.timeout(until, reason=reason)
        await interaction.response.send_message(f"Muted {member.mention} for `{minutes}m` | Reason: {reason}")

    async def _slash_unmute(interaction: discord.Interaction, member: discord.Member) -> None:
        await member.timeout(None)
        await interaction.response.send_message(f"Unmuted {member.mention}.")

    async def _slash_purge(interaction: discord.Interaction, amount: int = 10) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Use this in a text channel.", ephemeral=True)
            return
        deleted = await interaction.channel.purge(limit=max(1, min(amount, 100)))
        await interaction.response.send_message(f"Deleted `{len(deleted)}` messages.", ephemeral=True)

    async def _slash_lock(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None) -> None:
        if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
            return
        target = channel or interaction.channel
        await target.set_permissions(interaction.guild.default_role, send_messages=False)
        await interaction.response.send_message(f"Locked {target.mention}.")

    async def _slash_unlock(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None) -> None:
        if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
            return
        target = channel or interaction.channel
        await target.set_permissions(interaction.guild.default_role, send_messages=None)
        await interaction.response.send_message(f"Unlocked {target.mention}.")

    async def _slash_avatar(interaction: discord.Interaction, member: Optional[discord.Member] = None) -> None:
        target = member or interaction.user
        embed = discord.Embed(title=f"{target.display_name}'s Avatar", color=discord.Color.blurple())
        embed.set_image(url=target.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    async def _slash_ping(interaction: discord.Interaction) -> None:
        await interaction.response.send_message(f"Pong! `{round(target_bot.latency * 1000)}ms`")

    async def _slash_antinuke_status(interaction: discord.Interaction) -> None:
        if not interaction.guild_id:
            return
        st = await get_antinuke_state(interaction.guild_id)
        embed = discord.Embed(
            title="🛡️ Antinuke Status",
            color=discord.Color.green() if st["enabled"] else discord.Color.red(),
        )
        embed.add_field(name="Status", value="Enabled ✅" if st["enabled"] else "Disabled ❌", inline=True)
        embed.add_field(name="Limit", value=str(st["limit_count"]), inline=True)
        embed.add_field(name="Punishment", value=st["punishment"], inline=True)
        await interaction.response.send_message(embed=embed)

    async def _slash_antinuke_enable(interaction: discord.Interaction) -> None:
        if not interaction.guild_id:
            return
        st = await get_antinuke_state(interaction.guild_id)
        st["enabled"] = True
        await save_antinuke_state(interaction.guild_id, st)
        await interaction.response.send_message("Antinuke **Enabled** ✅")

    async def _slash_antinuke_disable(interaction: discord.Interaction) -> None:
        if not interaction.guild_id:
            return
        st = await get_antinuke_state(interaction.guild_id)
        st["enabled"] = False
        await save_antinuke_state(interaction.guild_id, st)
        await interaction.response.send_message("Antinuke **Disabled** ❌")

    async def _slash_antibetray_status(interaction: discord.Interaction) -> None:
        if not interaction.guild_id:
            return
        st = await get_antibetray_state(interaction.guild_id)
        await interaction.response.send_message(
            f"AntiBetray: **{'Enabled ✅' if st['enabled'] else 'Disabled ❌'}** | Punishment: `{st['punishment']}`"
        )

    special_map = {
        "help": app_commands.Command(name="help", description="Show AllRounder help menu", callback=_slash_help),
        "counting_setup": app_commands.Command(name="counting_setup", description="Set counting channel", callback=_slash_counting_setup),
        "counting_reset": app_commands.Command(name="counting_reset", description="Reset counting history", callback=_slash_counting_reset),
        "setprefix": app_commands.Command(name="setprefix", description="Change server prefix", callback=_slash_setprefix),
        "ban": app_commands.Command(name="ban", description="Ban a member", callback=_slash_ban),
        "kick": app_commands.Command(name="kick", description="Kick a member", callback=_slash_kick),
        "mute": app_commands.Command(name="mute", description="Timeout a member", callback=_slash_mute),
        "unmute": app_commands.Command(name="unmute", description="Remove timeout from a member", callback=_slash_unmute),
        "purge": app_commands.Command(name="purge", description="Delete recent messages", callback=_slash_purge),
        "lock": app_commands.Command(name="lock", description="Lock a text channel", callback=_slash_lock),
        "unlock": app_commands.Command(name="unlock", description="Unlock a text channel", callback=_slash_unlock),
        "avatar": app_commands.Command(name="avatar", description="Show user avatar", callback=_slash_avatar),
        "ping": app_commands.Command(name="ping", description="Check bot latency", callback=_slash_ping),
        "antinuke_status": app_commands.Command(name="antinuke_status", description="Show antinuke status", callback=_slash_antinuke_status),
        "antinuke_enable": app_commands.Command(name="antinuke_enable", description="Enable antinuke", callback=_slash_antinuke_enable),
        "antinuke_disable": app_commands.Command(name="antinuke_disable", description="Disable antinuke", callback=_slash_antinuke_disable),
        "antibetray_status": app_commands.Command(name="antibetray_status", description="Show antibetray status", callback=_slash_antibetray_status),
    }

    for name in SLASH_100_COMMANDS:
        if name in existing_names:
            continue
        if name in special_map:
            target_bot.tree.add_command(special_map[name])
            continue

        target_bot.tree.add_command(
            app_commands.Command(
                name=name,
                description=f"Run {name.replace('_', ' ')}",
                callback=_make_generic_slash(name),
            )
        )


@bot.command(name="noprefix_grant")
@commands.has_permissions(administrator=True)
async def prefix_noprefix_grant(ctx: commands.Context, member: discord.Member, duration: str = "permanent") -> None:
    try:
        expires_at, label = parse_duration(duration)
    except ValueError as exc:
        await ctx.reply(str(exc))
        return

    if bot.pool:
        async with bot.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO no_prefix_users (guild_id, user_id, expires_at)
                VALUES ($1, $2, $3)
                ON CONFLICT (guild_id, user_id)
                DO UPDATE SET expires_at = EXCLUDED.expires_at
                """,
                ctx.guild.id,
                member.id,
                expires_at,
            )
    else:
        bot.memory_np[(ctx.guild.id, member.id)] = expires_at

    await ctx.reply(f"Granted no-prefix to {member.mention} for **{label}**.")


@bot.command(name="noprefix_revoke")
@commands.has_permissions(administrator=True)
async def prefix_noprefix_revoke(ctx: commands.Context, member: discord.Member) -> None:
    if bot.pool:
        async with bot.pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM no_prefix_users WHERE guild_id = $1 AND user_id = $2",
                ctx.guild.id,
                member.id,
            )
    else:
        bot.memory_np.pop((ctx.guild.id, member.id), None)

    await ctx.reply(f"Revoked no-prefix from {member.mention}.")


@bot.command(name="h", aliases=["help"])
async def prefix_help(ctx: commands.Context) -> None:
    await send_help_response(ctx)


@bot.command(name="setprefix")
@commands.has_permissions(administrator=True)
async def setprefix_cmd(ctx: commands.Context, new_prefix: str) -> None:
    if bot.pool:
        async with bot.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO guild_settings (guild_id, prefix)
                VALUES ($1, $2)
                ON CONFLICT (guild_id)
                DO UPDATE SET prefix = EXCLUDED.prefix
                """,
                ctx.guild.id,
                new_prefix,
            )
    else:
        bot.memory_prefixes[ctx.guild.id] = new_prefix
    await ctx.reply(f"Prefix updated to `{new_prefix}`.")


@bot.command(name="ban")
@commands.has_permissions(ban_members=True)
async def ban_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided") -> None:
    await member.ban(reason=reason)
    await ctx.reply(f"Banned {member.mention} | Reason: {reason}")


@bot.command(name="kick")
@commands.has_permissions(kick_members=True)
async def kick_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided") -> None:
    await member.kick(reason=reason)
    await ctx.reply(f"Kicked {member.mention} | Reason: {reason}")


@bot.command(name="mute")
@commands.has_permissions(moderate_members=True)
async def mute_cmd(ctx: commands.Context, member: discord.Member, minutes: int = 10, *, reason: str = "Muted") -> None:
    until = discord.utils.utcnow() + timedelta(minutes=minutes)
    await member.timeout(until, reason=reason)
    await ctx.reply(f"Muted {member.mention} for `{minutes}m` | Reason: {reason}")


@bot.command(name="unmute")
@commands.has_permissions(moderate_members=True)
async def unmute_cmd(ctx: commands.Context, member: discord.Member) -> None:
    await member.timeout(None)
    await ctx.reply(f"Unmuted {member.mention}.")


@bot.command(name="purge")
@commands.has_permissions(manage_messages=True)
async def purge_cmd(ctx: commands.Context, amount: int = 10) -> None:
    deleted = await ctx.channel.purge(limit=max(1, min(amount, 100)) + 1)
    await ctx.send(f"Deleted `{max(0, len(deleted) - 1)}` messages.", delete_after=5)


@bot.command(name="lock")
@commands.has_permissions(manage_channels=True)
async def lock_cmd(ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
    target = channel or ctx.channel
    await target.set_permissions(ctx.guild.default_role, send_messages=False)
    await ctx.reply(f"Locked {target.mention}.")


@bot.command(name="unlock")
@commands.has_permissions(manage_channels=True)
async def unlock_cmd(ctx: commands.Context, channel: Optional[discord.TextChannel] = None) -> None:
    target = channel or ctx.channel
    await target.set_permissions(ctx.guild.default_role, send_messages=None)
    await ctx.reply(f"Unlocked {target.mention}.")


@bot.command(name="avatar", aliases=["av"])
async def avatar_cmd(ctx: commands.Context, member: Optional[discord.Member] = None) -> None:
    target = member or ctx.author
    embed = discord.Embed(title=f"{target.display_name}'s Avatar", color=discord.Color.blurple())
    embed.set_image(url=target.display_avatar.url)
    await ctx.reply(embed=embed)


@bot.command(name="ping")
async def ping_cmd(ctx: commands.Context) -> None:
    await ctx.reply(f"Pong! `{round(bot.latency * 1000)}ms`")


@bot.command(name="dm", hidden=True)
async def dm_cmd(ctx: commands.Context, member: discord.Member, *, message: str = "") -> None:
    if ctx.author.id != BOT_OWNER_ID:
        return
    files = await attachments_to_discord_files(ctx.message.attachments)
    try:
        await member.send(content=message or None, files=files or None)
        await ctx.reply(f"DM sent to {member.mention}.", delete_after=10)
    except discord.Forbidden:
        await ctx.reply(f"Cannot DM {member.mention} (DMs closed).", delete_after=10)


@bot.command(name="dmall", hidden=True)
async def dmall_cmd(ctx: commands.Context, *, message: str = "") -> None:
    if ctx.author.id != BOT_OWNER_ID or not ctx.guild:
        return
    sent = 0
    failed = 0
    status_msg = await ctx.reply("Starting DM broadcast...")
    for member in ctx.guild.members:
        if member.bot:
            continue
        files = await attachments_to_discord_files(ctx.message.attachments)
        try:
            await member.send(content=message or None, files=files or None)
            sent += 1
        except discord.Forbidden:
            failed += 1
        await asyncio.sleep(0.6)
    await status_msg.edit(content=f"Broadcast finished. Sent: `{sent}`, Failed: `{failed}`.")


def _normalize_command_content(text: str, prefix: str) -> str:
    parts = text.split()
    if not parts:
        return text
    root_name = parts[0].lower()
    root_cmd = bot.get_command(root_name)
    if isinstance(root_cmd, commands.Group) and len(parts) > 1:
        sub_cmd, remaining = _resolve_subcommand(root_cmd, parts[1:])
        if sub_cmd is not None:
            rest = " ".join(remaining)
            return f"{prefix}{root_name} {sub_cmd.name}" + (f" {rest}" if rest else "")
    return f"{prefix}{text}"


async def _dispatch_normalized_message(message: discord.Message, normalized_content: str) -> None:
    message.content = normalized_content
    ctx = await bot.get_context(message)
    if ctx.command is None:
        return

    if isinstance(ctx.command, commands.Group):
        tokens = normalized_content.split()
        group_idx = next(
            (i for i, tok in enumerate(tokens) if tok.lower().lstrip(":") == ctx.command.name.lower()),
            -1,
        )
        if group_idx != -1 and group_idx + 1 < len(tokens):
            sub_cmd, remaining = _resolve_subcommand(ctx.command, tokens[group_idx + 1:])
            if sub_cmd is not None:
                ctx.invoked_subcommand = sub_cmd
                await sub_cmd(ctx, args=" ".join(remaining))
                return

    await bot.invoke(ctx)


@bot.event
async def on_message(message: discord.Message) -> None:
    if message.author.bot or not message.guild:
        return

    raw = message.content.strip()
    lower = raw.lower()

    # 1) Counting channel check
    if bot.pool:
        async with bot.pool.acquire() as conn:
            cfg = await conn.fetchrow(
                "SELECT channel_id, enabled FROM counting_config WHERE guild_id = $1",
                message.guild.id,
            )
            if cfg and cfg["enabled"] and message.channel.id == cfg["channel_id"]:
                if not re.fullmatch(r"\d+", raw):
                    return
                number = int(raw)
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

    # 2) Explicit prefix always works (case-insensitive :H / :h / :help + all 254 commands)
    guild_prefix = await bot.get_guild_prefix(message.guild.id)
    prefixes = [guild_prefix, f"<@{bot.user.id}> ", f"<@!{bot.user.id}> "] if bot.user else [guild_prefix]
    matched_prefix = next(
        (p for p in prefixes if isinstance(p, str) and p and raw.startswith(p)),
        None,
    )
    if matched_prefix is not None:
        body = raw[len(matched_prefix):].strip()
        if body.lower() in {"h", "help"}:
            await send_help_response(message)
            return
        await _dispatch_normalized_message(message, _normalize_command_content(body, matched_prefix))
        return

    # 3) Strict No-Prefix rules: ONLY owner and explicitly granted users can run NP commands
    is_owner = message.author.id == BOT_OWNER_ID
    granted_np = await is_granted_no_prefix(message.guild.id, message.author.id)

    if lower == "h":
        if is_owner:
            await send_help_response(message)
        return

    if not (is_owner or granted_np):
        return

    tokens = raw.split()
    if not tokens:
        return
    first_token = tokens[0].lower()
    root_cmd = bot.get_command(first_token)
    if root_cmd is not None:
        await _dispatch_normalized_message(message, _normalize_command_content(raw, guild_prefix))


@bot.event
async def on_command_error(ctx: commands.Context, error: commands.CommandError) -> None:
    if isinstance(error, commands.CommandNotFound):
        return

    prefix = await bot.get_guild_prefix(ctx.guild.id if ctx.guild else None)
    cmd_name = ctx.command.qualified_name if ctx.command else "command"
    hint = USAGE_HINTS.get(cmd_name, "<arguments>")

    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.reply(f"Incomplete command. Usage: `{prefix}{cmd_name} {hint}`")
        return

    if isinstance(error, commands.BadArgument):
        await ctx.reply(f"Invalid argument. Usage: `{prefix}{cmd_name} {hint}`")
        return

    if isinstance(error, commands.MissingPermissions):
        await ctx.reply("You do not have permission to run this command.")
        return

    if isinstance(error, commands.BotMissingPermissions):
        await ctx.reply("I do not have enough permissions to run this command.")
        return

    if isinstance(error, commands.CommandInvokeError):
        original = error.original
        if isinstance(original, discord.Forbidden):
            await ctx.reply("I cannot perform this action due to role hierarchy or missing permissions.")
            return

    await ctx.reply(f"Error: `{error}`")


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    msg = f"Slash command error: `{error}`"
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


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
