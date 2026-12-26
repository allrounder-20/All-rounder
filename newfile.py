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

ALL_DISCORD_PERMISSIONS: List[Tuple[str, str]] = [
    ("create_instant_invite", "Create Invite"),
    ("kick_members", "Kick Members"),
    ("ban_members", "Ban Members"),
    ("administrator", "Administrator"),
    ("manage_channels", "Manage Channels"),
    ("manage_guild", "Manage Server"),
    ("add_reactions", "Add Reactions"),
    ("view_audit_log", "View Audit Log"),
    ("priority_speaker", "Priority Speaker"),
    ("stream", "Video"),
    ("read_messages", "View Channels"),
    ("send_messages", "Send Messages"),
    ("send_tts_messages", "Send TTS Messages"),
    ("manage_messages", "Manage Messages"),
    ("embed_links", "Embed Links"),
    ("attach_files", "Attach Files"),
    ("read_message_history", "Read Message History"),
    ("mention_everyone", "Mention @everyone, @here, and All Roles"),
    ("external_emojis", "Use External Emojis"),
    ("view_guild_insights", "View Server Insights"),
    ("connect", "Connect"),
    ("speak", "Speak"),
    ("mute_members", "Mute Members"),
    ("deafen_members", "Deafen Members"),
    ("move_members", "Move Members"),
    ("use_voice_activation", "Use Voice Activity"),
    ("change_nickname", "Change Nickname"),
    ("manage_nicknames", "Manage Nicknames"),
    ("manage_roles", "Manage Roles"),
    ("manage_webhooks", "Manage Webhooks"),
    ("manage_emojis_and_stickers", "Manage Expressions"),
    ("use_application_commands", "Use Application Commands"),
    ("request_to_speak", "Request to Speak"),
    ("manage_events", "Manage Events"),
    ("manage_threads", "Manage Threads and Posts"),
    ("create_public_threads", "Create Public Threads"),
    ("create_private_threads", "Create Private Threads"),
    ("external_stickers", "Use External Stickers"),
    ("send_messages_in_threads", "Send Messages in Threads"),
    ("use_embedded_activities", "Use Activities"),
    ("moderate_members", "Timeout Members"),
    ("view_creator_monetization_analytics", "View Creator Monetization Analytics"),
    ("use_soundboard", "Use Soundboard"),
    ("create_expressions", "Create Expressions"),
    ("create_events", "Create Events"),
    ("external_sounds", "Use External Sounds"),
    ("send_voice_messages", "Send Voice Messages"),
    ("send_polls", "Create Polls"),
    ("use_external_apps", "Use External Apps"),
]
ALL_PERM_KEYS: Set[str] = {k for k, _ in ALL_DISCORD_PERMISSIONS}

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
    "whitelist", "wl",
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
    "whitelist": "= <@user/ID>",
    "wl": "= <@user/ID>",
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
        "log_channel_id": None,
        "whitelist_perms": {},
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
        "verified_role_id": None,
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
        self.recent_joins: Dict[int, List[datetime]] = {}
        self.action_counts: Dict[Tuple[int, int, str], List[datetime]] = {}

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
                            log_channel_id BIGINT NULL,
                            whitelist_perms JSONB NOT NULL DEFAULT '{}'::jsonb,
                            extra_owners BIGINT[] NOT NULL DEFAULT '{}'
                        );
                        ALTER TABLE antinuke_config ADD COLUMN IF NOT EXISTS log_channel_id BIGINT NULL;
                        ALTER TABLE antinuke_config ADD COLUMN IF NOT EXISTS whitelist_perms JSONB NOT NULL DEFAULT '{}'::jsonb;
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
                            verified_role_id BIGINT NULL,
                            honeypot_channel_id BIGINT NULL,
                            locked_channels BIGINT[] NOT NULL DEFAULT '{}'
                        );
                        ALTER TABLE security_extras_config ADD COLUMN IF NOT EXISTS verified_role_id BIGINT NULL;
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


# --- Locked Log Channel Helper ---
async def ensure_locked_log_channel(
    guild: discord.Guild,
    name: str,
    current_id: Optional[int],
    reason: str,
) -> Optional[discord.TextChannel]:
    if current_id:
        existing = guild.get_channel(current_id)
        if isinstance(existing, discord.TextChannel):
            return existing

    overwrites: Dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False, send_messages=False),
    }
    if guild.me:
        overwrites[guild.me] = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            embed_links=True,
            manage_channels=True,
        )
    for role in guild.roles:
        if role.permissions.administrator:
            overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)

    try:
        ch = await guild.create_text_channel(name=name, overwrites=overwrites, reason=reason)
        return ch
    except Exception as exc:
        print(f"[LOG CHANNEL CREATE ERROR {name}] {exc}")
        return None


# --- Real Security State Helpers ---
async def get_antinuke_state(guild_id: int) -> Dict[str, Any]:
    if bot.pool:
        try:
            async with bot.pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT enabled, limit_count, punishment, log_channel_id, whitelist_perms, extra_owners
                    FROM antinuke_config WHERE guild_id = $1
                    """,
                    guild_id,
                )
                if row:
                    raw_wl = row["whitelist_perms"] or {}
                    if isinstance(raw_wl, str):
                        import json
                        raw_wl = json.loads(raw_wl)
                    wl_perms: Dict[int, Set[str]] = {
                        int(uid): set(perms or []) for uid, perms in raw_wl.items()
                    }
                    st = {
                        "enabled": row["enabled"],
                        "limit_count": row["limit_count"],
                        "punishment": row["punishment"],
                        "log_channel_id": row["log_channel_id"],
                        "whitelist_perms": wl_perms,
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
            import json
            serialized = {str(uid): sorted(list(perms)) for uid, perms in st["whitelist_perms"].items()}
            async with bot.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO antinuke_config (
                        guild_id, enabled, limit_count, punishment, log_channel_id, whitelist_perms, extra_owners
                    )
                    VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        enabled = EXCLUDED.enabled,
                        limit_count = EXCLUDED.limit_count,
                        punishment = EXCLUDED.punishment,
                        log_channel_id = EXCLUDED.log_channel_id,
                        whitelist_perms = EXCLUDED.whitelist_perms,
                        extra_owners = EXCLUDED.extra_owners
                    """,
                    guild_id,
                    st["enabled"],
                    st["limit_count"],
                    st["punishment"],
                    st["log_channel_id"],
                    json.dumps(serialized),
                    list(st["extra_owners"]),
                )
        except Exception as exc:
            print(f"[ANTINUKE SAVE ERROR] {exc}")


async def send_antinuke_log(guild: discord.Guild, title: str, description: str, color: discord.Color) -> None:
    st = await get_antinuke_state(guild.id)
    ch = await ensure_locked_log_channel(guild, "antinuke-logs", st.get("log_channel_id"), "Antinuke locked log channel")
    if ch and st.get("log_channel_id") != ch.id:
        st["log_channel_id"] = ch.id
        await save_antinuke_state(guild.id, st)
    if ch:
        embed = discord.Embed(title=title, description=description, color=color, timestamp=discord.utils.utcnow())
        try:
            await ch.send(embed=embed)
        except Exception as exc:
            print(f"[ANTINUKE LOG SEND ERROR] {exc}")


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
                    SELECT verification_enabled, verification_channel_id, verified_role_id, honeypot_channel_id, locked_channels
                    FROM security_extras_config WHERE guild_id = $1
                    """,
                    guild_id,
                )
                if row:
                    st = {
                        "verification_enabled": row["verification_enabled"],
                        "verification_channel_id": row["verification_channel_id"],
                        "verified_role_id": row["verified_role_id"],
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
                        guild_id, verification_enabled, verification_channel_id, verified_role_id, honeypot_channel_id, locked_channels
                    )
                    VALUES ($1, $2, $3, $4, $5, $6)
                    ON CONFLICT (guild_id) DO UPDATE SET
                        verification_enabled = EXCLUDED.verification_enabled,
                        verification_channel_id = EXCLUDED.verification_channel_id,
                        verified_role_id = EXCLUDED.verified_role_id,
                        honeypot_channel_id = EXCLUDED.honeypot_channel_id,
                        locked_channels = EXCLUDED.locked_channels
                    """,
                    guild_id,
                    st["verification_enabled"],
                    st["verification_channel_id"],
                    st["verified_role_id"],
                    st["honeypot_channel_id"],
                    list(st["locked_channels"]),
                )
        except Exception as exc:
            print(f"[SEC EXTRAS SAVE ERROR] {exc}")


def _extract_first_id(text: str) -> Optional[int]:
    m = re.search(r"\d{5,25}", text)
    return int(m.group(0)) if m else None


# --- Permission-wise Whitelist UI (All Discord Permissions) ---
class PermissionWhitelistView(discord.ui.View):
    def __init__(self, guild_id: int, target_user_id: int, author_id: int) -> None:
        super().__init__(timeout=180)
        self.guild_id = guild_id
        self.target_user_id = target_user_id
        self.author_id = author_id
        self.selected_perms: Set[str] = set()

        pages = [ALL_DISCORD_PERMISSIONS[i:i + 25] for i in range(0, len(ALL_DISCORD_PERMISSIONS), 25)]
        for idx, chunk in enumerate(pages[:2], start=1):
            select = discord.ui.Select(
                placeholder=f"Select Discord Permissions (Page {idx}/{min(2, len(pages))})",
                min_values=0,
                max_values=len(chunk),
                options=[
                    discord.SelectOption(label=label[:100], value=key)
                    for key, label in chunk
                ],
                row=idx - 1,
            )
            select.callback = self._make_select_cb(select)
            self.add_item(select)

    def _make_select_cb(self, select: discord.ui.Select) -> Callable:
        async def _cb(interaction: discord.Interaction) -> None:
            if interaction.user.id != self.author_id:
                await interaction.response.send_message("Only the command author can select permissions.", ephemeral=True)
                return
            chunk_keys = {opt.value for opt in select.options}
            self.selected_perms -= chunk_keys
            self.selected_perms.update(select.values)
            await interaction.response.send_message(
                f"Selected `{len(self.selected_perms)}` permissions for `<@{self.target_user_id}>`. Click **Save**.",
                ephemeral=True,
            )
        return _cb

    @discord.ui.button(label="Select ALL Permissions", style=discord.ButtonStyle.secondary, row=2)
    async def select_all(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Only the command author can do this.", ephemeral=True)
            return
        self.selected_perms = set(ALL_PERM_KEYS)
        await interaction.response.send_message(
            f"All `{len(self.selected_perms)}` Discord permissions selected for `<@{self.target_user_id}>`.",
            ephemeral=True,
        )

    @discord.ui.button(label="Save Whitelist", style=discord.ButtonStyle.success, row=2)
    async def save_btn(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Only the command author can save this.", ephemeral=True)
            return
        st = await get_antinuke_state(self.guild_id)
        st["whitelist_perms"][self.target_user_id] = set(self.selected_perms)
        await save_antinuke_state(self.guild_id, st)
        await interaction.response.edit_message(
            content=(
                f"Saved whitelist for `<@{self.target_user_id}>` with "
                f"**`{len(self.selected_perms)}`** Discord permissions ✅"
            ),
            view=None,
        )


async def start_permission_whitelist_prompt(ctx: commands.Context, raw_args: str) -> None:
    uid = _extract_first_id(raw_args)
    if not uid:
        await ctx.reply("Usage: `whitelist = <@user/ID>` or `:antinuke whitelist <@user/ID>`")
        return
    view = PermissionWhitelistView(ctx.guild.id, uid, ctx.author.id)
    await ctx.reply(
        f"Whitelist target: `<@{uid}>`\nChoose which **Discord permissions** this user is whitelisted for, then click **Save Whitelist**:",
        view=view,
    )


async def enforce_antinuke_action(guild: discord.Guild, audit_action: discord.AuditLogAction, perm_key: str, target_desc: str) -> None:
    st = await get_antinuke_state(guild.id)
    if not st.get("enabled"):
        return
    if not guild.me or not guild.me.guild_permissions.view_audit_log:
        return

    entry = None
    try:
        async for e in guild.audit_logs(limit=1, action=audit_action):
            entry = e
            break
    except Exception:
        return

    if not entry or not entry.user:
        return
    actor = entry.user
    if actor.bot or actor.id == guild.owner_id or actor.id == BOT_OWNER_ID or actor.id in st["extra_owners"]:
        return

    allowed_perms = st["whitelist_perms"].get(actor.id, set())
    if "administrator" in allowed_perms or perm_key in allowed_perms:
        return

    key = (guild.id, actor.id, perm_key)
    now = datetime.now(timezone.utc)
    hist = [t for t in bot.action_counts.get(key, []) if (now - t).total_seconds() <= 60]
    hist.append(now)
    bot.action_counts[key] = hist

    if len(hist) < int(st.get("limit_count", 3)):
        return

    punishment = st.get("punishment", "ban")
    punished_text = "none"
    member = guild.get_member(actor.id)
    try:
        if punishment == "ban":
            await guild.ban(actor, reason=f"Antinuke: unauthorized {perm_key} ({target_desc})")
            punished_text = "BANNED 🔨"
        elif punishment == "kick" and member:
            await member.kick(reason=f"Antinuke: unauthorized {perm_key} ({target_desc})")
            punished_text = "KICKED 👢"
        elif punishment == "quarantine" and member:
            await member.timeout(discord.utils.utcnow() + timedelta(days=7), reason=f"Antinuke: {perm_key}")
            punished_text = "QUARANTINED ⏳"
    except Exception as exc:
        punished_text = f"FAILED ({exc})"

    await send_antinuke_log(
        guild,
        "🚨 Antinuke Triggered",
        (
            f"**Actor:** {actor.mention} (`{actor.id}`)\n"
            f"**Permission:** `{perm_key}`\n"
            f"**Target:** {target_desc}\n"
            f"**Action:** {punished_text}"
        ),
        discord.Color.red(),
    )


def attach_real_security_handlers(target_bot: commands.Bot) -> None:
    # 1) ANTINUKE
    antinuke_group = target_bot.get_command("antinuke")
    if isinstance(antinuke_group, commands.Group):
        async def _an_status(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            log_ch = f"<#{st['log_channel_id']}>" if st.get("log_channel_id") else "Not set"
            embed = discord.Embed(
                title="🛡️ Antinuke Status",
                color=discord.Color.green() if st["enabled"] else discord.Color.red(),
            )
            embed.add_field(name="Status", value="Enabled ✅" if st["enabled"] else "Disabled ❌", inline=True)
            embed.add_field(name="Limit", value=str(st["limit_count"]), inline=True)
            embed.add_field(name="Punishment", value=st["punishment"], inline=True)
            embed.add_field(name="Log Channel", value=log_ch, inline=True)
            embed.add_field(name="Whitelisted Users", value=str(len(st["whitelist_perms"])), inline=True)
            embed.add_field(name="Extra Owners", value=str(len(st["extra_owners"])), inline=True)
            await ctx.reply(embed=embed)

        async def _an_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antinuke_state(ctx.guild.id)
            st["enabled"] = True
            log_ch = await ensure_locked_log_channel(
                ctx.guild, "antinuke-logs", st.get("log_channel_id"), "Antinuke locked log channel"
            )
            if log_ch:
                st["log_channel_id"] = log_ch.id
            await save_antinuke_state(ctx.guild.id, st)
            await send_antinuke_log(
                ctx.guild,
                "🛡️ Antinuke Enabled",
                f"Enabled by {ctx.author.mention}. Locked log channel: {log_ch.mention if log_ch else 'N/A'}",
                discord.Color.green(),
            )
            await ctx.reply(f"Antinuke **Enabled** ✅ | Locked Logs: {log_ch.mention if log_ch else 'N/A'}")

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
            await start_permission_whitelist_prompt(ctx, args)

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
            if not st["whitelist_perms"]:
                await ctx.reply("No whitelisted users.")
                return
            lines = [f"`{uid}`: `{len(perms)}` perms" for uid, perms in st["whitelist_perms"].items()]
            await ctx.reply("**Antinuke Whitelist:**\n" + "\n".join(lines[:25]))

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
            embed.add_field(name="Locked Log Channel", value=ch, inline=True)
            await ctx.reply(embed=embed)

        async def _ab_setup_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibetray_state(ctx.guild.id)
            ch_id = _extract_first_id(args)
            log_ch = await ensure_locked_log_channel(ctx.guild, "antibetray-logs", ch_id or st.get("log_channel_id"), "AntiBetray locked log channel")
            st["configured"] = True
            st["enabled"] = True
            st["log_channel_id"] = log_ch.id if log_ch else ch_id
            await save_antibetray_state(ctx.guild.id, st)
            await ctx.reply(f"AntiBetray **Enabled** ✅ | Locked Logs: {log_ch.mention if log_ch else 'N/A'}")

        async def _ab_disable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibetray_state(ctx.guild.id)
            st["enabled"] = False
            await save_antibetray_state(ctx.guild.id, st)
            await ctx.reply("AntiBetray **Disabled** ❌")

        async def _ab_config(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antibetray_state(ctx.guild.id)
            tokens = args.strip().lower().split()
            if tokens and tokens[0] in {"ban", "kick", "none"}:
                st["punishment"] = tokens[0]
            ch_id = _extract_first_id(args)
            if ch_id:
                st["log_channel_id"] = ch_id
            st["configured"] = True
            await save_antibetray_state(ctx.guild.id, st)
            await ctx.reply(f"AntiBetray updated: punishment=`{st['punishment']}`")

        for name, cb in {
            "status": _ab_status,
            "settings": _ab_status,
            "setup": _ab_setup_enable,
            "enable": _ab_setup_enable,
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
            log_ch = f"<#{st['log_channel_id']}>" if st.get("log_channel_id") else "Not set"
            embed = discord.Embed(
                title="🚨 AntiRaid Status",
                color=discord.Color.green() if st["enabled"] else discord.Color.red(),
            )
            embed.add_field(name="Status", value="Enabled ✅" if st["enabled"] else "Disabled ❌", inline=True)
            embed.add_field(name="Raid Mode", value="ON" if st["raid_mode"] else "OFF", inline=True)
            embed.add_field(name="Lockdown", value="ON" if st["lockdown"] else "OFF", inline=True)
            embed.add_field(name="Threshold", value=f"{st['threshold']} / {st['duration_sec']}s", inline=True)
            embed.add_field(name="Locked Logs", value=log_ch, inline=True)
            embed.add_field(name="Action", value=st["action"], inline=True)
            await ctx.reply(embed=embed)

        async def _ar_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_antiraid_state(ctx.guild.id)
            st["enabled"] = True
            log_ch = await ensure_locked_log_channel(ctx.guild, "antiraid-logs", st.get("log_channel_id"), "AntiRaid locked log channel")
            if log_ch:
                st["log_channel_id"] = log_ch.id
            await save_antiraid_state(ctx.guild.id, st)
            await ctx.reply(f"AntiRaid **Enabled** ✅ | Locked Logs: {log_ch.mention if log_ch else 'N/A'}")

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

        async def _am_setup_enable(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_automod_state(ctx.guild.id)
            st["configured"] = True
            st["enabled"] = True
            await save_automod_state(ctx.guild.id, st)
            await ctx.reply("AutoMod configured & **Enabled** ✅")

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
            "setup": _am_setup_enable,
            "enable": _am_setup_enable,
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
                await save_security_extras_state(ctx.guild.id, st)
                await ctx.reply("Verification **Disabled** ❌")
                return

            ver_ch_id = _extract_first_id(args) or ctx.channel.id
            role = discord.utils.get(ctx.guild.roles, name="Verified")
            if not role:
                try:
                    role = await ctx.guild.create_role(name="Verified", reason="Verification gating role")
                except Exception:
                    role = None

            for ch in ctx.guild.channels:
                if ch.id == ver_ch_id:
                    await ch.set_permissions(ctx.guild.default_role, view_channel=True, send_messages=False)
                else:
                    try:
                        await ch.set_permissions(ctx.guild.default_role, view_channel=False)
                        if role:
                            await ch.set_permissions(role, view_channel=True)
                    except Exception:
                        pass

            st["verification_enabled"] = True
            st["verification_channel_id"] = ver_ch_id
            st["verified_role_id"] = role.id if role else None
            await save_security_extras_state(ctx.guild.id, st)
            await ctx.reply(
                f"Verification **Enabled** ✅ | Channel: <#{ver_ch_id}> | Role: {role.mention if role else 'N/A'}"
            )
        ver_cmd.callback = _ver_cb

    hp_cmd = target_bot.get_command("honeypot")
    if hp_cmd:
        async def _hp_cb(ctx: commands.Context, *, args: str = "") -> None:
            st = await get_security_extras_state(ctx.guild.id)
            ch_id = _extract_first_id(args) or ctx.channel.id
            st["honeypot_channel_id"] = ch_id
            await save_security_extras_state(ctx.guild.id, st)
            await ctx.reply(f"Honeypot channel set to <#{ch_id}> 🍯 (Soft-ban active on message)")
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
        if not interaction.guild or not interaction.guild_id:
            return
        st = await get_antinuke_state(interaction.guild_id)
        st["enabled"] = True
        log_ch = await ensure_locked_log_channel(interaction.guild, "antinuke-logs", st.get("log_channel_id"), "Antinuke locked log channel")
        if log_ch:
            st["log_channel_id"] = log_ch.id
        await save_antinuke_state(interaction.guild_id, st)
        await interaction.response.send_message(f"Antinuke **Enabled** ✅ | Logs: {log_ch.mention if log_ch else 'N/A'}")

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


@bot.command(name="whitelist", aliases=["wl"])
@commands.has_permissions(administrator=True)
async def whitelist_cmd(ctx: commands.Context, *, args: str = "") -> None:
    await start_permission_whitelist_prompt(ctx, args)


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
    cleaned = re.sub(r"\s*=\s*", " ", text.strip())
    parts = cleaned.split()
    if not parts:
        return cleaned
    root_name = parts[0].lower()
    if root_name == "wl":
        parts[0] = "whitelist"
        root_name = "whitelist"
    root_cmd = bot.get_command(root_name)
    if isinstance(root_cmd, commands.Group) and len(parts) > 1:
        sub_cmd, remaining = _resolve_subcommand(root_cmd, parts[1:])
        if sub_cmd is not None:
            rest = " ".join(remaining)
            return f"{prefix}{root_name} {sub_cmd.name}" + (f" {rest}" if rest else "")
    return f"{prefix}{' '.join(parts)}"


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
async def on_guild_channel_create(channel: discord.abc.GuildChannel) -> None:
    if isinstance(channel, discord.GuildChannel) and channel.guild:
        await enforce_antinuke_action(channel.guild, discord.AuditLogAction.channel_create, "manage_channels", f"#{channel.name}")


@bot.event
async def on_guild_channel_delete(channel: discord.abc.GuildChannel) -> None:
    if isinstance(channel, discord.GuildChannel) and channel.guild:
        await enforce_antinuke_action(channel.guild, discord.AuditLogAction.channel_delete, "manage_channels", f"#{channel.name}")


@bot.event
async def on_guild_role_create(role: discord.Role) -> None:
    await enforce_antinuke_action(role.guild, discord.AuditLogAction.role_create, "manage_roles", f"@{role.name}")


@bot.event
async def on_guild_role_delete(role: discord.Role) -> None:
    await enforce_antinuke_action(role.guild, discord.AuditLogAction.role_delete, "manage_roles", f"@{role.name}")


@bot.event
async def on_member_ban(guild: discord.Guild, user: discord.User) -> None:
    if user.id != bot.user.id if bot.user else True:
        await enforce_antinuke_action(guild, discord.AuditLogAction.ban, "ban_members", f"{user} (`{user.id}`)")


@bot.event
async def on_member_join(member: discord.Member) -> None:
    guild = member.guild
    # AntiBot check
    ab_st = await get_antibot_state(guild.id)
    if member.bot and ab_st.get("enabled") and member.id not in ab_st.get("whitelist", set()):
        try:
            if ab_st.get("action") == "ban":
                await member.ban(reason="AntiBot protection")
            else:
                await member.kick(reason="AntiBot protection")
        except Exception:
            pass
        return

    # AntiRaid check
    ar_st = await get_antiraid_state(guild.id)
    if ar_st.get("enabled") and member.id not in ar_st.get("whitelist", set()):
        now = datetime.now(timezone.utc)
        joins = [t for t in bot.recent_joins.get(guild.id, []) if (now - t).total_seconds() <= ar_st.get("duration_sec", 60)]
        joins.append(now)
        bot.recent_joins[guild.id] = joins
        account_age_days = (now - member.created_at).days
        if ar_st.get("raid_mode") or len(joins) >= ar_st.get("threshold", 10) or account_age_days < ar_st.get("min_age_days", 3):
            try:
                if ar_st.get("action") == "ban":
                    await member.ban(reason="AntiRaid triggered")
                else:
                    await member.kick(reason="AntiRaid triggered")
            except Exception:
                pass


@bot.event
async def on_message(message: discord.Message) -> None:
    if message.author.bot or not message.guild:
        return

    raw = message.content.strip()
    lower = raw.lower()

    # 0) Honeypot check (Soft-Ban: ban + immediate unban)
    sec_st = await get_security_extras_state(message.guild.id)
    hp_id = sec_st.get("honeypot_channel_id")
    if hp_id and message.channel.id == hp_id and message.author.id != BOT_OWNER_ID and message.author.id != message.guild.owner_id:
        try:
            await message.delete()
        except Exception:
            pass
        try:
            await message.guild.ban(message.author, reason="Honeypot soft-ban")
            await message.guild.unban(message.author, reason="Honeypot soft-ban complete")
        except Exception:
            pass
        await send_antinuke_log(
            message.guild,
            "🍯 Honeypot Soft-Ban",
            f"**User:** {message.author.mention} (`{message.author.id}`)\n**Channel:** <#{hp_id}>\n**Action:** Soft-banned (ban + unban)",
            discord.Color.orange(),
        )
        return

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

    # 2) AutoMod live check
    am_st = await get_automod_state(message.guild.id)
    if am_st.get("enabled") and message.author.id != message.guild.owner_id and message.author.id != BOT_OWNER_ID:
        member_role_ids = {r.id for r in getattr(message.author, "roles", [])}
        if (
            message.author.id not in am_st.get("whitelist", set())
            and message.channel.id not in am_st.get("ignored_channels", set())
            and not (member_role_ids & am_st.get("ignored_roles", set()))
        ):
            if "discord.gg/" in lower or "http://" in lower or "https://" in lower:
                try:
                    await message.delete()
                except Exception:
                    pass
                if isinstance(message.author, discord.Member):
                    try:
                        p = am_st.get("punishment", "timeout")
                        if p == "ban":
                            await message.author.ban(reason="AutoMod link filter")
                        elif p == "kick":
                            await message.author.kick(reason="AutoMod link filter")
                        elif p == "timeout":
                            await message.author.timeout(discord.utils.utcnow() + timedelta(minutes=10), reason="AutoMod link filter")
                    except Exception:
                        pass
                return

    # 3) Explicit prefix always works (case-insensitive :H / :h / :help + all 254 commands)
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

    # 4) Strict No-Prefix rules: ONLY owner and explicitly granted users can run NP commands
    is_owner = message.author.id == BOT_OWNER_ID
    granted_np = await is_granted_no_prefix(message.guild.id, message.author.id)

    if lower == "h":
        if is_owner:
            await send_help_response(message)
        return

    if not (is_owner or granted_np):
        return

    tokens = re.sub(r"\s*=\s*", " ", raw).split()
    if not tokens:
        return
    first_token = "whitelist" if tokens[0].lower() == "wl" else tokens[0].lower()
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
