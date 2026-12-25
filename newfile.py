import asyncio
import copy
import datetime
import io
import json
import logging
import os
import re
import time
import urllib.request
from collections import defaultdict, deque
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

try:
    import psycopg
except ImportError:
    psycopg = None

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

TICK = "✦✔"
CROSS = "✧✖"
DEFAULT_OWNER_ID = 1499433080409161769

TIME_UNITS = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
    "w": 604800,
    "mo": 2592000,
    "y": 31536000,
}

CUSTOM_EMOJI_RE = re.compile(r"^<(a?):([A-Za-z0-9_]{2,32}):(\d+)>$")


def parse_duration(raw: str) -> tuple[Optional[float], bool]:
    val = raw.strip().lower()
    if val in ("perm", "permanent", "forever", "inf"):
        return None, True
    match = re.fullmatch(r"(\d+)\s*(mo|s|m|h|d|w|y)", val)
    if not match:
        return None, False
    amount = int(match.group(1))
    unit = match.group(2)
    if amount <= 0:
        return None, False
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    return now + (amount * TIME_UNITS[unit]), False


def format_expiry(expires_at: Optional[float]) -> str:
    if expires_at is None:
        return "Permanent"
    return f"<t:{int(expires_at)}:R>"


def _build_owner_list() -> list[int]:
    owners = [DEFAULT_OWNER_ID]
    env_ids = os.getenv("BOT_OWNER_IDS", "")
    for raw in env_ids.split(","):
        token = raw.strip()
        if token.isdigit():
            uid = int(token)
            if uid not in owners:
                owners.append(uid)
    return owners


intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True
intents.reactions = True
intents.dm_messages = True

DATA_FILE = os.getenv("DATA_FILE", "bot_data.json")
DATABASE_URL = os.getenv("DATABASE_URL")

DEFAULT_DATA = {
    "owners": _build_owner_list(),
    "autorole_bot": {},
    "autorole_user": {},
    "antinuke": {},
    "autoresponder": {},
    "autoreact": {},
    "wl": {},
    "extraowner": {},
    "snipes": {},
    "warns": {},
    "strikes": {},
    "noprefix": {},
    "counting": {},
    "server_profiles": {},
    "sticky": {},
    "reaction_roles": {},
    "backups": {},
    "tickets": {},
}


def _merge_defaults(data):
    if not isinstance(data, dict):
        data = {}
    merged = copy.deepcopy(DEFAULT_DATA)
    merged.update(data)
    for key, value in DEFAULT_DATA.items():
        if isinstance(value, dict) and not isinstance(merged.get(key), dict):
            merged[key] = {}
    owners = [DEFAULT_OWNER_ID]
    raw_owners = merged.get("owners", [])
    if isinstance(raw_owners, list):
        for item in raw_owners:
            if str(item).isdigit():
                uid = int(item)
                if uid not in owners:
                    owners.append(uid)
    for uid in _build_owner_list():
        if uid not in owners:
            owners.append(uid)
    merged["owners"] = owners
    return merged


def _connect_database() -> bool:
    if not DATABASE_URL:
        if os.getenv("RAILWAY_ENVIRONMENT"):
            raise RuntimeError("DATABASE_URL is missing. Link a PostgreSQL service in Railway.")
        return False
    if psycopg is None:
        raise RuntimeError("DATABASE_URL is set but psycopg is missing. Install requirements.txt.")
    with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "CREATE TABLE IF NOT EXISTS bot_state (id SMALLINT PRIMARY KEY CHECK (id = 1), data JSONB NOT NULL)"
            )
            cur.execute("SELECT data FROM bot_state WHERE id = 1")
            row = cur.fetchone()
            if row is None:
                initial = _merge_defaults({})
                cur.execute(
                    "INSERT INTO bot_state (id, data) VALUES (1, %s) ON CONFLICT (id) DO NOTHING",
                    (psycopg.types.json.Jsonb(initial),),
                )
    return True


def _read_json_data():
    if not os.path.exists(DATA_FILE):
        return _merge_defaults({})
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return _merge_defaults(json.load(f))


def load_data():
    if DATABASE_URL:
        with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT data FROM bot_state WHERE id = 1")
                row = cur.fetchone()
                if row:
                    return _merge_defaults(row[0])
    return _read_json_data()


def save_data(data):
    payload = _merge_defaults(data)
    if DATABASE_URL:
        with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO bot_state (id, data) VALUES (1, %s) "
                    "ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data",
                    (psycopg.types.json.Jsonb(payload),),
                )
        return
    tmp_file = DATA_FILE + ".tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=4, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_file, DATA_FILE)


_connect_database()
db = load_data()


def is_bot_owner(user_id: Optional[int]) -> bool:
    return user_id is not None and user_id in db.get("owners", [])


def has_noprefix(user_id: int) -> bool:
    if is_bot_owner(user_id):
        return True
    entry = db.get("noprefix", {}).get(str(user_id))
    if not entry:
        return False
    exp = entry.get("expires_at")
    if exp is None:
        return True
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    if now >= exp:
        del db["noprefix"][str(user_id)]
        save_data(db)
        return False
    return True


def is_owner_or_os(ctx_or_inter) -> bool:
    author = getattr(ctx_or_inter, "author", None) or getattr(ctx_or_inter, "user", None)
    guild = getattr(ctx_or_inter, "guild", None)
    if not author:
        return False
    if is_bot_owner(author.id):
        return True
    if guild and author.id == guild.owner_id:
        return True
    if guild and db.get("extraowner", {}).get(str(guild.id)) == author.id:
        return True
    return False


def can_moderate_target(guild: discord.Guild, actor: discord.Member, member: discord.Member) -> tuple[bool, str]:
    if member.id == guild.owner_id:
        return False, "The server owner cannot be moderated."
    if actor.id != guild.owner_id and not is_bot_owner(actor.id) and member.top_role >= actor.top_role:
        return False, "Target member has an equal or higher role than you."
    if not guild.me or member.top_role >= guild.me.top_role:
        return False, "My highest role must be above the target member's role."
    return True, ""


COMMAND_ALIASES = {
    "h": "help",
    "help": "help",
    "ping": "ping",
    "antinuke": "antinuke",
    "wl": "wl",
    "unwl": "unwl",
    "extraowner": "extraowner",
    "noprefix": "noprefix",
    "autobotrole": "autobotrole",
    "autorole": "autorole",
    "reactionrole": "reactionrole",
    "autoresponder": "autoresponder",
    "warn": "warn",
    "warnremove": "warnremove",
    "strike": "strike",
    "strikeremove": "strikeremove",
    "nick": "nick",
    "purge": "purge",
    "slowmode": "slowmode",
    "dm": "dm",
    "dmall": "dm_all",
    "dm_all": "dm_all",
    "ban": "ban",
    "kick": "kick",
    "timeout": "timeout",
    "lock": "lock",
    "unlock": "unlock",
    "counting": "counting",
    "sticky": "sticky",
    "backup": "backup",
    "serverprofile": "serverprofile",
    "emoji": "emoji",
    "emojiadd": "emoji_add",
    "emoji_add": "emoji_add",
    "emojidelete": "emojidelete",
    "say": "say",
    "snipe": "snipe",
    "userinfo": "userinfo",
    "serverinfo": "serverinfo",
    "roleinfo": "roleinfo",
    "give": "give",
    "ticket": "ticket",
}


async def dynamic_prefix(bot, message: discord.Message):
    if not message.content:
        return []
    raw = message.content.lstrip()
    if not raw:
        return []

    if bot.user:
        for mention in (f"<@{bot.user.id}>", f"<@!{bot.user.id}>"):
            if raw.startswith(mention):
                return [mention + " ", mention]

    # Strict lowercase for ':' prefix
    if raw.startswith(":"):
        after = raw[1:].lstrip()
        first_token = after.split()[0] if after.split() else ""
        if first_token == first_token.lower() and first_token in COMMAND_ALIASES:
            return [":"]
        return []

    # Case-insensitive no-prefix (server + DM) for granted users & owners
    if message.author and not message.author.bot and has_noprefix(message.author.id):
        parts = raw.split()
        if parts:
            first_low = parts[0].lower()
            if first_low == "dm" and len(parts) >= 2 and parts[1].lower() == "all":
                return [""]
            if first_low == "emoji" and len(parts) >= 2 and parts[1].lower() == "add":
                return [""]
            if first_low in COMMAND_ALIASES:
                return [""]

    return []


class AllRounderBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix=dynamic_prefix,
            intents=intents,
            help_command=None,
            case_insensitive=True,
        )

    async def setup_hook(self):
        self.add_view(TicketPanelView())
        self.add_view(TicketControlView())
        guild_id = os.getenv("GUILD_ID")
        if guild_id and guild_id.strip().isdigit():
            guild = discord.Object(id=int(guild_id.strip()))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        await self.tree.sync()


bot = AllRounderBot()

# ---------------- Shared Helpers ----------------

_sticky_cooldown: dict[int, float] = {}
STICKY_COOLDOWN_SECONDS = 8.0

HELP_CATEGORIES = {
    "overview": (
        "Command Center Overview",
        "Select a category below or use the quick buttons to inspect every command.\n"
        "• **Prefix (`:`) & Slash (`/`)**: Strict lowercase\n"
        "• **No-Prefix (Granted / Owner)**: CAPITAL & small, Server & DM",
        [
            ("Security & Owner", "`antinuke`, `wl`, `unwl`, `extraowner`, `noprefix`"),
            ("Moderation & DM", "`warn`, `warnremove`, `strike`, `strikeremove`, `nick`, `purge`, `slowmode`, `dm` *(Owner)*, `dm_all` *(Owner)*, `ban`, `kick`, `timeout`"),
            ("Roles & Auto", "`give`, `autobotrole`, `autorole`, `reactionrole`, `autoresponder`"),
            ("Server, Backup & Tickets", "`ticket`, `serverprofile`, `backup`, `sticky`, `counting`, `lock`, `unlock`"),
            ("Emoji & Utility", "`emoji_add`, `emojidelete`, `say`, `snipe`, `userinfo`, `serverinfo`, `roleinfo`, `ping`, `help`"),
        ],
    ),
    "security": (
        "Security & Owner",
        "Protect the server, manage whitelists, extra owners, and no-prefix access.",
        [
            ("Anti-Nuke", "`:antinuke enable|disable` • `/security antinuke`"),
            ("Whitelist", "`:wl @user` • `:unwl @user` • `/security wl` • `/security unwl`"),
            ("Extra Owner", "`:extraowner set|view|remove [@user]` • `/security extraowner`"),
            ("No-Prefix", "`:noprefix @user <7d|1m|1y|permanent>` • `:noprefix remove @user` • `/access noprefix`"),
        ],
    ),
    "moderation": (
        "Moderation & DM",
        "Discipline members, clean channels, and send direct messages (DM is Bot Owner only).",
        [
            ("Warnings & Strikes", "`:warn @user [reason]` • `:warnremove @user` • `:strike @user [reason]` • `:strikeremove @user`"),
            ("Punishments", "`:ban @user [reason]` • `:kick @user [reason]` • `:timeout @user <duration> [reason]`"),
            ("Chat & Nick", "`:nick @user <name>` • `:purge <1-1000>` • `:slowmode <seconds>`"),
            ("Direct Messages (Bot Owner Only)", "`:dm @user <message>` • `:dm_all <message>` • `/dm user` • `/dm all`"),
        ],
    ),
    "roles": (
        "Roles & Automation",
        "Give/toggle roles, automated role assignment, reaction roles, and keyword responders.",
        [
            ("Role Assignment", "`:give <user> <role>` • `give <user> <role>` • `/roles give`"),
            ("Auto-Roles", "`:autobotrole @role` • `:autorole @role` • `/roles auto_bot` • `/roles auto_user`"),
            ("Reaction Roles", "`:reactionrole add <msg_id> <emoji> @role` • `/roles reaction_add`"),
            ("Auto-Responder", "`:autoresponder add|delete|list <trigger> [reply]` • `/roles responder_add`"),
        ],
    ),
    "server": (
        "Server, Backup & Counting",
        "Channel locks, snapshots, sticky reminders, and counting channels.",
        [
            ("Counting", "`:counting set #channel` • `:counting status` • `/server counting_set` • `/server counting_status`"),
            ("Sticky Messages", "`:sticky set <text>` • `:sticky clear` • `/server sticky_set` • `/server sticky_clear`"),
            ("Backups", "`:backup create` • `:backup view` • `/server backup_create` • `/server backup_view`"),
            ("Locks & Profile", "`:lock` • `:unlock` • `:serverprofile set|view [bio]` • `/server lock` • `/server unlock`"),
        ],
    ),
    "tickets": (
        "Ticket System",
        "Locked private ticket channels, reason modal, claim, transcript, and close confirmation.",
        [
            ("Setup & Panel", "`:ticket setup #logs @support` • `:ticket panel` • `/ticket setup` • `/ticket panel`"),
            ("Manage Tickets", "`:ticket add @user` • `:ticket remove @user` • `:ticket close` • `/ticket add` • `/ticket close`"),
        ],
    ),
    "emoji": (
        "Emoji & Utility",
        "Custom emoji creation, snipes, lookups, and latency checks.",
        [
            ("Emojis", "`:emoji_add <emoji|url|file> [name]` • `:emojidelete <emoji>` • `/emoji add` • `/emoji delete`"),
            ("Info & Snipe", "`:snipe` • `:userinfo [@user]` • `:serverinfo` • `:roleinfo @role` • `:say <msg>`"),
            ("System", "`:ping` • `:help` / `H` / `Help` • `/help` • `/ping`"),
        ],
    ),
}


def build_help_embed(category: str = "overview") -> discord.Embed:
    title, desc, fields = HELP_CATEGORIES.get(category, HELP_CATEGORIES["overview"])
    embed = discord.Embed(title=title, description=desc, color=discord.Color.blurple())
    for name, value in fields:
        embed.add_field(name=name, value=value, inline=False)
    embed.set_footer(text="All-Rounder Unified GUI • Slash, Prefix (:), and No-Prefix")
    return embed


class HelpSelect(discord.ui.Select):
    def __init__(self, owner_id: int):
        self.owner_id = owner_id
        options = [
            discord.SelectOption(label="Overview", value="overview", description="All categories at a glance"),
            discord.SelectOption(label="Security & Owner", value="security", description="Anti-Nuke, WL, Extra Owner, No-Prefix"),
            discord.SelectOption(label="Moderation & DM", value="moderation", description="Warn, Strike, Ban, Kick, Timeout, DM"),
            discord.SelectOption(label="Roles & Automation", value="roles", description="Give, Auto-Role, Reaction Roles, Responder"),
            discord.SelectOption(label="Server & Backup", value="server", description="Counting, Sticky, Backup, Lock"),
            discord.SelectOption(label="Tickets", value="tickets", description="Setup, Panel, Claim, Transcript, Close"),
            discord.SelectOption(label="Emoji & Utility", value="emoji", description="Emoji Add/Delete, Snipe, Info, Ping"),
        ]
        super().__init__(placeholder="Choose a command category...", options=options)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message(f"{CROSS} Only the requester can use this menu.", ephemeral=True)
        await interaction.response.edit_message(embed=build_help_embed(self.values[0]), view=self.view)


class HelpGUIView(discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=180)
        self.owner_id = owner_id
        self.add_item(HelpSelect(owner_id))

    @discord.ui.button(label="Home", style=discord.ButtonStyle.secondary, row=1)
    async def home_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message(f"{CROSS} Only the requester can use this button.", ephemeral=True)
        await interaction.response.edit_message(embed=build_help_embed("overview"), view=self)

    @discord.ui.button(label="Tickets", style=discord.ButtonStyle.success, row=1)
    async def tkt_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message(f"{CROSS} Only the requester can use this button.", ephemeral=True)
        await interaction.response.edit_message(embed=build_help_embed("tickets"), view=self)

    @discord.ui.button(label="Mod & DM", style=discord.ButtonStyle.primary, row=1)
    async def mod_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message(f"{CROSS} Only the requester can use this button.", ephemeral=True)
        await interaction.response.edit_message(embed=build_help_embed("moderation"), view=self)


# ---------------- Ticket System ----------------

def get_ticket_cfg(guild_id: int) -> dict:
    gid = str(guild_id)
    cfg = db["tickets"].setdefault(gid, {})
    cfg.setdefault("log_channel_id", None)
    cfg.setdefault("support_role_id", None)
    cfg.setdefault("category_id", None)
    cfg.setdefault("counter", 0)
    cfg.setdefault("active", {})
    return cfg


def is_ticket_staff(member: discord.Member, guild: discord.Guild) -> bool:
    if is_bot_owner(member.id) or member.id == guild.owner_id or member.guild_permissions.administrator:
        return True
    cfg = get_ticket_cfg(guild.id)
    role_id = cfg.get("support_role_id")
    return bool(role_id and any(r.id == role_id for r in member.roles))


async def _ensure_tickets_category(guild: discord.Guild, cfg: dict) -> Optional[discord.CategoryChannel]:
    cat_id = cfg.get("category_id")
    if cat_id:
        cat = guild.get_channel(cat_id)
        if isinstance(cat, discord.CategoryChannel):
            return cat
    if not guild.me or not guild.me.guild_permissions.manage_channels:
        return None
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(view_channel=True, manage_channels=True, manage_messages=True),
    }
    support_role = guild.get_role(cfg["support_role_id"]) if cfg.get("support_role_id") else None
    if support_role:
        overwrites[support_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
    cat = await guild.create_category("Tickets", overwrites=overwrites, reason="Ticket System Category")
    cfg["category_id"] = cat.id
    save_data(db)
    return cat


async def _build_transcript_file(channel: discord.TextChannel, ticket_info: dict) -> discord.File:
    lines = [
        f"Ticket: #{ticket_info.get('number', '?')} | Channel: #{channel.name}",
        f"Opener ID: {ticket_info.get('opener_id')} | Claimed By: {ticket_info.get('claimed_by') or 'Unclaimed'}",
        f"Subject: {ticket_info.get('subject', 'N/A')}",
        "=" * 60,
    ]
    async for msg in channel.history(limit=300, oldest_first=True):
        ts = msg.created_at.strftime("%Y-%m-%d %H:%M UTC")
        content = msg.content or ""
        if msg.attachments:
            atts = ", ".join(a.url for a in msg.attachments)
            content = f"{content} [Attachments: {atts}]".strip()
        lines.append(f"[{ts}] {msg.author.name} ({msg.author.id}): {content}")
    raw = "\n".join(lines).encode("utf-8")
    return discord.File(io.BytesIO(raw), filename=f"transcript-{channel.name}.txt")


async def _close_ticket_channel(
    guild: discord.Guild,
    channel: discord.TextChannel,
    closed_by: discord.Member,
    reason: str = "Closed",
) -> tuple[bool, str]:
    cfg = get_ticket_cfg(guild.id)
    active = cfg.get("active", {})
    info = active.get(str(channel.id))
    if not info:
        return False, f"{CROSS} This channel is not an active ticket."

    log_ch = guild.get_channel(cfg["log_channel_id"]) if cfg.get("log_channel_id") else None
    if isinstance(log_ch, discord.TextChannel):
        try:
            t_file = await _build_transcript_file(channel, info)
            embed = discord.Embed(title=f"Ticket #{info.get('number')} Closed", color=discord.Color.orange())
            embed.add_field(name="Opener", value=f"<@{info.get('opener_id')}>", inline=True)
            embed.add_field(name="Closed By", value=closed_by.mention, inline=True)
            embed.add_field(name="Claimed By", value=f"<@{info['claimed_by']}>" if info.get("claimed_by") else "None", inline=True)
            embed.add_field(name="Reason", value=reason[:500], inline=False)
            await log_ch.send(embed=embed, file=t_file)
        except (discord.Forbidden, discord.HTTPException):
            pass

    active.pop(str(channel.id), None)
    save_data(db)

    try:
        await channel.delete(reason=f"Ticket closed by {closed_by.name}: {reason}")
        return True, f"{TICK} Ticket closed."
    except (discord.Forbidden, discord.HTTPException) as exc:
        return False, f"{CROSS} Failed to delete ticket channel: {exc}"


class TicketReasonModal(discord.ui.Modal, title="Create a Support Ticket"):
    subject = discord.ui.TextInput(
        label="Subject / Issue",
        placeholder="e.g. Role issue, billing, report...",
        max_length=120,
        required=True,
    )
    details = discord.ui.TextInput(
        label="Details",
        style=discord.TextStyle.paragraph,
        placeholder="Describe your issue clearly...",
        max_length=800,
        required=False,
    )

    async def on_submit(self, interaction: discord.Interaction):
        guild = interaction.guild
        if not guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(f"{CROSS} Server only.", ephemeral=True)
        if not guild.me or not guild.me.guild_permissions.manage_channels:
            return await interaction.response.send_message(f"{CROSS} Missing Manage Channels permission.", ephemeral=True)

        cfg = get_ticket_cfg(guild.id)
        for info in cfg.get("active", {}).values():
            if info.get("opener_id") == interaction.user.id:
                existing_ch = guild.get_channel(int(info.get("channel_id", 0)))
                if isinstance(existing_ch, discord.TextChannel):
                    return await interaction.response.send_message(
                        f"{CROSS} You already have an open ticket: {existing_ch.mention}",
                        ephemeral=True,
                    )

        category = await _ensure_tickets_category(guild, cfg)
        cfg["counter"] = int(cfg.get("counter", 0)) + 1
        num = cfg["counter"]

        safe_name = re.sub(r"[^a-z0-9-]", "", interaction.user.name.lower())[:16] or "user"
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True, attach_files=True
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, manage_channels=True, manage_messages=True
            ),
        }
        support_role = guild.get_role(cfg["support_role_id"]) if cfg.get("support_role_id") else None
        if support_role:
            overwrites[support_role] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True
            )
        for owner_id in db.get("owners", []):
            owner_member = guild.get_member(owner_id)
            if owner_member:
                overwrites[owner_member] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True
                )

        channel = await guild.create_text_channel(
            name=f"ticket-{safe_name}-{num:04d}",
            category=category,
            overwrites=overwrites,
            reason=f"Ticket #{num} opened by {interaction.user.name}",
        )

        cfg["active"][str(channel.id)] = {
            "channel_id": channel.id,
            "number": num,
            "opener_id": interaction.user.id,
            "claimed_by": None,
            "subject": self.subject.value.strip(),
        }
        save_data(db)

        embed = discord.Embed(
            title=f"Ticket #{num:04d}",
            description=f"**Subject:** {self.subject.value.strip()}\n**Details:** {self.details.value.strip() or 'None provided'}",
            color=discord.Color.green(),
        )
        embed.add_field(name="Opened By", value=interaction.user.mention, inline=True)
        embed.add_field(name="Status", value="Open (Unclaimed)", inline=True)

        mention_text = interaction.user.mention + (f" {support_role.mention}" if support_role else "")
        await channel.send(content=mention_text, embed=embed, view=TicketControlView())
        await interaction.response.send_message(f"{TICK} Ticket created: {channel.mention}", ephemeral=True)


class TicketPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Create Ticket",
        style=discord.ButtonStyle.green,
        emoji="🎫",
        custom_id="ticket_panel_create_v1",
    )
    async def create_ticket_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(TicketReasonModal())


class TicketConfirmCloseView(discord.ui.View):
    def __init__(self, channel_id: int):
        super().__init__(timeout=30)
        self.channel_id = channel_id

    @discord.ui.button(label="Confirm Close", style=discord.ButtonStyle.danger)
    async def confirm_close(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild or not isinstance(interaction.user, discord.Member):
            return
        if not is_ticket_staff(interaction.user, guild):
            return await interaction.response.send_message(f"{CROSS} Only staff/admin/owner can close tickets.", ephemeral=True)
        ch = guild.get_channel(self.channel_id)
        if not isinstance(ch, discord.TextChannel):
            return
        await interaction.response.send_message(f"{TICK} Closing ticket and saving transcript...", ephemeral=True)
        await _close_ticket_channel(guild, ch, interaction.user, "Closed via button")

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_close(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content=f"{TICK} Close cancelled.", view=None)


class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Claim", style=discord.ButtonStyle.primary, custom_id="ticket_claim_v1")
    async def claim_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild or not isinstance(interaction.user, discord.Member) or not isinstance(interaction.channel, discord.TextChannel):
            return
        if not is_ticket_staff(interaction.user, guild):
            return await interaction.response.send_message(f"{CROSS} Only staff/admin/owner can claim tickets.", ephemeral=True)
        cfg = get_ticket_cfg(guild.id)
        info = cfg.get("active", {}).get(str(interaction.channel.id))
        if not info:
            return await interaction.response.send_message(f"{CROSS} Ticket metadata not found.", ephemeral=True)
        info["claimed_by"] = interaction.user.id
        save_data(db)
        await interaction.response.send_message(f"{TICK} Ticket claimed by {interaction.user.mention}.")

    @discord.ui.button(label="Transcript", style=discord.ButtonStyle.secondary, custom_id="ticket_transcript_v1")
    async def transcript_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild or not isinstance(interaction.user, discord.Member) or not isinstance(interaction.channel, discord.TextChannel):
            return
        if not is_ticket_staff(interaction.user, guild):
            return await interaction.response.send_message(f"{CROSS} Only staff/admin/owner can export transcripts.", ephemeral=True)
        cfg = get_ticket_cfg(guild.id)
        info = cfg.get("active", {}).get(str(interaction.channel.id))
        if not info:
            return await interaction.response.send_message(f"{CROSS} Ticket metadata not found.", ephemeral=True)
        log_ch = guild.get_channel(cfg["log_channel_id"]) if cfg.get("log_channel_id") else None
        if not isinstance(log_ch, discord.TextChannel):
            return await interaction.response.send_message(f"{CROSS} Set a ticket log channel first using `ticket setup #logs`.", ephemeral=True)
        t_file = await _build_transcript_file(interaction.channel, info)
        await log_ch.send(content=f"Transcript for {interaction.channel.mention} (by {interaction.user.mention})", file=t_file)
        await interaction.response.send_message(f"{TICK} Transcript sent to {log_ch.mention}.", ephemeral=True)

    @discord.ui.button(label="Close", style=discord.ButtonStyle.danger, custom_id="ticket_close_v1")
    async def close_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild or not isinstance(interaction.user, discord.Member) or not isinstance(interaction.channel, discord.TextChannel):
            return
        if not is_ticket_staff(interaction.user, guild):
            return await interaction.response.send_message(f"{CROSS} Only staff/admin/owner can close tickets.", ephemeral=True)
        await interaction.response.send_message(
            "Are you sure you want to close this ticket?",
            view=TicketConfirmCloseView(interaction.channel.id),
            ephemeral=True,
        )


async def set_counting_channel(guild: discord.Guild, channel: discord.TextChannel) -> None:
    gid = str(guild.id)
    existing = db["counting"].get(gid, {})
    db["counting"][gid] = {
        "channel_id": channel.id,
        "count": int(existing.get("count", 0)),
        "last_user_id": existing.get("last_user_id"),
    }
    save_data(db)


async def grant_noprefix(actor_id: int, user: discord.User, duration_raw: str) -> str:
    exp, is_perm = parse_duration(duration_raw)
    if not is_perm and exp is None:
        return f"{CROSS} Invalid duration. Use `7d`, `1m`, `1y`, or `permanent`."
    db["noprefix"][str(user.id)] = {"expires_at": exp, "by": actor_id}
    save_data(db)
    return f"{TICK} No-prefix granted to **{user.name}** ({format_expiry(exp)})."


def _download_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "AllRounderBot/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read()


async def add_custom_emoji_to_guild(
    guild: discord.Guild,
    source: str,
    custom_name: Optional[str] = None,
    attachment: Optional[discord.Attachment] = None,
) -> tuple[bool, str]:
    if not guild.me or not guild.me.guild_permissions.manage_emojis_and_stickers:
        return False, f"{CROSS} Missing **Manage Expressions / Emojis** permission."

    img_bytes: Optional[bytes] = None
    emoji_name: Optional[str] = None
    clean_src = source.strip()

    match = CUSTOM_EMOJI_RE.match(clean_src)
    if match:
        is_anim, raw_name, emoji_id = match.groups()
        ext = "gif" if is_anim else "png"
        url = f"https://cdn.discordapp.com/emojis/{emoji_id}.{ext}"
        emoji_name = re.sub(r"[^A-Za-z0-9_]", "_", custom_name or raw_name)[:32] or "emoji"
        img_bytes = await asyncio.to_thread(_download_bytes, url)
    elif attachment is not None:
        base = attachment.filename.rsplit(".", 1)[0]
        emoji_name = re.sub(r"[^A-Za-z0-9_]", "_", custom_name or base)[:32] or "emoji"
        img_bytes = await attachment.read()
    elif clean_src.startswith(("http://", "https://")):
        emoji_name = re.sub(r"[^A-Za-z0-9_]", "_", custom_name or "emoji")[:32] or "emoji"
        img_bytes = await asyncio.to_thread(_download_bytes, clean_src)
    else:
        return False, f"{CROSS} Provide a custom emoji (`<:name:id>`), image URL, or attachment."

    if len(emoji_name) < 2:
        emoji_name = f"{emoji_name}_e"

    try:
        created = await guild.create_custom_emoji(name=emoji_name, image=img_bytes, reason="Added via emoji_add")
        return True, f"{TICK} Added emoji {created} (`{created.name}`)."
    except discord.HTTPException as exc:
        return False, f"{CROSS} Failed to add emoji: {exc}"


async def resolve_member(guild: discord.Guild, user_id: int) -> Optional[discord.Member]:
    member = guild.get_member(user_id)
    if member:
        return member
    try:
        return await guild.fetch_member(user_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return None


async def toggle_member_role(
    guild: discord.Guild,
    actor: discord.Member,
    member: discord.Member,
    role: discord.Role,
) -> tuple[bool, str]:
    if not is_owner_or_os(actor) and not actor.guild_permissions.manage_roles:
        return False, f"{CROSS} Manage Roles permission required."
    if not guild.me or not guild.me.guild_permissions.manage_roles:
        return False, f"{CROSS} Missing **Manage Roles** permission."
    if role.managed or role >= guild.me.top_role:
        return False, f"{CROSS} Role is above my highest role or managed."
    if actor.id != guild.owner_id and not is_bot_owner(actor.id) and role >= actor.top_role:
        return False, f"{CROSS} Role is equal to or above your highest role."
    try:
        if role in member.roles:
            await member.remove_roles(role, reason=f"Removed via give by {actor.name}")
            return True, f"{TICK} Removed **{role.name}** from **{member.name}**."
        await member.add_roles(role, reason=f"Given via give by {actor.name}")
        return True, f"{TICK} Given **{role.name}** to **{member.name}**."
    except (discord.Forbidden, discord.HTTPException) as exc:
        return False, f"{CROSS} Failed to update role: {exc}"


async def send_dm_user(target: discord.User, content: str, sender_name: str) -> tuple[bool, str]:
    try:
        await target.send(f"**DM from {sender_name}:**\n{content[:1900]}")
        return True, f"{TICK} DM sent to **{target.name}**."
    except (discord.Forbidden, discord.HTTPException):
        return False, f"{CROSS} Could not DM **{target.name}** (DMs closed or blocked)."


async def send_dm_all(guild: discord.Guild, content: str, sender_name: str) -> tuple[int, int]:
    sent = 0
    failed = 0
    for member in [m for m in guild.members if not m.bot]:
        ok, _ = await send_dm_user(member, content, sender_name)
        if ok:
            sent += 1
        else:
            failed += 1
        await asyncio.sleep(0.8)
    return sent, failed


# ---------------- UI Views ----------------

class SnipePagination(discord.ui.View):
    def __init__(self, snipes: list, owner_id: int):
        super().__init__(timeout=60)
        self.snipes = snipes
        self.owner_id = owner_id
        self.current_page = 0

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(f"{CROSS} Only the command author can use these buttons.", ephemeral=True)
            return False
        return True

    def create_embed(self) -> discord.Embed:
        item = self.snipes[self.current_page]
        embed = discord.Embed(title="Recently Deleted Message", color=discord.Color.red())
        embed.add_field(name="Author", value=item.get("author", "Unknown"), inline=False)
        embed.add_field(name="Channel", value=f"#{item.get('channel', 'unknown')}", inline=False)
        embed.add_field(name="Message", value=discord.utils.escape_mentions(item.get("content", ""))[:1024], inline=False)
        embed.set_footer(text=f"Page {self.current_page + 1}/{len(self.snipes)} | {item.get('time', '')}")
        return embed

    @discord.ui.button(label="Prev", style=discord.ButtonStyle.primary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message(f"{CROSS} Already on the first page.", ephemeral=True)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.primary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.current_page < len(self.snipes) - 1:
            self.current_page += 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message(f"{CROSS} Already on the last page.", ephemeral=True)


class WhitelistSelectView(discord.ui.View):
    EVENTS = (
        "Ban", "Kick", "Channel Create", "Channel Delete",
        "Channel Update", "Role Create", "Role Delete", "Role Update",
    )

    def __init__(self, target_member: discord.Member, guild_id: int):
        super().__init__(timeout=120)
        self.target_member = target_member
        self.guild_id = str(guild_id)
        db["wl"].setdefault(self.guild_id, {})
        uid = str(target_member.id)
        if not isinstance(db["wl"][self.guild_id].get(uid), dict):
            db["wl"][self.guild_id][uid] = {k: False for k in self.EVENTS}
        for k in self.EVENTS:
            db["wl"][self.guild_id][uid].setdefault(k, False)
        save_data(db)

    def create_embed(self, author) -> discord.Embed:
        perms = db["wl"][self.guild_id][str(self.target_member.id)]
        lines = [f"{TICK if v else CROSS} **{k}**" for k, v in perms.items()]
        embed = discord.Embed(
            title=f"Whitelist - {self.target_member.name}",
            description="\n".join(lines),
            color=discord.Color.red(),
        )
        embed.set_footer(text=f"Requested by {author.name}")
        return embed

    @discord.ui.select(
        placeholder="Toggle Anti-Nuke whitelist event...",
        options=[discord.SelectOption(label=e, value=e) for e in EVENTS],
    )
    async def select_callback(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not is_owner_or_os(interaction):
            return await interaction.response.send_message(f"{CROSS} Owner permission required.", ephemeral=True)
        ev = select.values[0]
        uid = str(self.target_member.id)
        cur_val = db["wl"][self.guild_id][uid].get(ev, False)
        db["wl"][self.guild_id][uid][ev] = not cur_val
        save_data(db)
        await interaction.response.edit_message(embed=self.create_embed(interaction.user), view=self)


# ---------------- Anti-Nuke & Events ----------------

_antinuke_events = defaultdict(deque)


async def _record_security_action(guild: discord.Guild, action_key: str, audit_action: discord.AuditLogAction, target_id: Optional[int]):
    cfg = db.get("antinuke", {}).get(str(guild.id), {})
    if not cfg.get("enabled"):
        return
    if not guild.me or not guild.me.guild_permissions.view_audit_log:
        return
    await asyncio.sleep(1.2)
    executor = None
    try:
        async for entry in guild.audit_logs(limit=6, action=audit_action):
            if (discord.utils.utcnow() - entry.created_at).total_seconds() > 12:
                continue
            if target_id is not None and getattr(entry.target, "id", None) != target_id:
                continue
            executor = entry.user
            break
    except (discord.Forbidden, discord.HTTPException):
        return
    if not executor or (bot.user and executor.id == bot.user.id):
        return
    gid, eid = str(guild.id), str(executor.id)
    wl_user = db.get("wl", {}).get(gid, {}).get(eid, {})
    if wl_user.get(action_key) or executor.id == guild.owner_id or is_bot_owner(executor.id):
        return
    key = (guild.id, executor.id, action_key)
    q = _antinuke_events[key]
    now = discord.utils.utcnow().timestamp()
    q.append(now)
    while q and now - q[0] > 15:
        q.popleft()
    if len(q) >= 3:
        q.clear()
        log_ch = guild.get_channel(cfg.get("log_channel")) if cfg.get("log_channel") else None
        if isinstance(log_ch, discord.TextChannel):
            embed = discord.Embed(title="Anti-Nuke Alert", color=discord.Color.red(), timestamp=discord.utils.utcnow())
            embed.add_field(name="Executor", value=f"**{executor.name}**", inline=False)
            embed.add_field(name="Action", value=action_key, inline=True)
            await log_ch.send(embed=embed)


@bot.event
async def on_ready():
    logging.info("Logged in as %s (ID: %s)", bot.user, bot.user.id if bot.user else "unknown")
    await bot.change_presence(
        activity=discord.Activity(type=discord.ActivityType.watching, name=f"{len(bot.guilds)} servers | /help"),
        status=discord.Status.online,
    )


@bot.event
async def on_guild_channel_create(channel: discord.abc.GuildChannel):
    if not isinstance(channel, discord.GuildChannel):
        return
    gid = str(channel.guild.id)
    cfg = db.get("antinuke", {}).get(gid, {})
    if cfg.get("enabled"):
        overwrites = {channel.guild.default_role: discord.PermissionOverwrite(view_channel=False)}
        if channel.guild.me:
            overwrites[channel.guild.me] = discord.PermissionOverwrite(view_channel=True, manage_channels=True)
        try:
            await channel.edit(overwrites=overwrites, reason="Anti-Nuke private channel policy")
        except (discord.Forbidden, discord.HTTPException):
            pass
        log_ch = channel.guild.get_channel(cfg.get("log_channel")) if cfg.get("log_channel") else None
        if isinstance(log_ch, discord.TextChannel):
            actor_name = "Unknown"
            if channel.guild.me and channel.guild.me.guild_permissions.view_audit_log:
                try:
                    async for entry in channel.guild.audit_logs(limit=3, action=discord.AuditLogAction.channel_create):
                        if entry.target and entry.target.id == channel.id and entry.user:
                            actor_name = entry.user.name
                            break
                except (discord.Forbidden, discord.HTTPException):
                    pass
            await log_ch.send(f"{TICK} Private channel **#{channel.name}** created by **{actor_name}**.")
    await _record_security_action(channel.guild, "Channel Create", discord.AuditLogAction.channel_create, channel.id)


@bot.event
async def on_guild_channel_delete(channel: discord.abc.GuildChannel):
    await _record_security_action(channel.guild, "Channel Delete", discord.AuditLogAction.channel_delete, channel.id)


@bot.event
async def on_guild_role_create(role: discord.Role):
    await _record_security_action(role.guild, "Role Create", discord.AuditLogAction.role_create, role.id)


@bot.event
async def on_guild_role_delete(role: discord.Role):
    await _record_security_action(role.guild, "Role Delete", discord.AuditLogAction.role_delete, role.id)


@bot.event
async def on_member_ban(guild: discord.Guild, user: discord.User):
    await _record_security_action(guild, "Ban", discord.AuditLogAction.ban, user.id)


@bot.event
async def on_member_remove(member: discord.Member):
    await _record_security_action(member.guild, "Kick", discord.AuditLogAction.kick, member.id)


@bot.event
async def on_member_join(member: discord.Member):
    gid = str(member.guild.id)
    role_id = db["autorole_bot"].get(gid) if member.bot else db["autorole_user"].get(gid)
    if not role_id:
        return
    role = member.guild.get_role(role_id)
    if role and member.guild.me and member.guild.me.guild_permissions.manage_roles and role < member.guild.me.top_role:
        try:
            await member.add_roles(role, reason="Auto-Role")
        except (discord.Forbidden, discord.HTTPException):
            pass


@bot.event
async def on_message_delete(message: discord.Message):
    if not message.guild or message.author.bot:
        return
    gid = str(message.guild.id)
    db["snipes"].setdefault(gid, []).insert(0, {
        "author": message.author.name,
        "content": (message.content or "No text content")[:2000],
        "channel": getattr(message.channel, "name", "unknown"),
        "time": discord.utils.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
    })
    db["snipes"][gid] = db["snipes"][gid][:10]
    save_data(db)


async def _handle_reaction_role(payload: discord.RawReactionActionEvent, add: bool):
    if not payload.guild_id or (bot.user and payload.user_id == bot.user.id):
        return
    mapping = db.get("reaction_roles", {}).get(str(payload.message_id))
    if not mapping:
        return
    role_id = mapping.get(str(payload.emoji))
    if not role_id:
        return
    guild = bot.get_guild(payload.guild_id)
    if not guild:
        return
    member = await resolve_member(guild, payload.user_id)
    role = guild.get_role(role_id)
    if member and role:
        try:
            if add:
                await member.add_roles(role, reason="Reaction Role")
            else:
                await member.remove_roles(role, reason="Reaction Role")
        except (discord.Forbidden, discord.HTTPException):
            pass


@bot.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    await _handle_reaction_role(payload, True)


@bot.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent):
    await _handle_reaction_role(payload, False)


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    if message.guild:
        gid = str(message.guild.id)

        # 1. Counting channel enforcement (delete back-to-back user messages + bot warning)
        cnt_cfg = db.get("counting", {}).get(gid)
        if cnt_cfg and cnt_cfg.get("channel_id") == message.channel.id:
            raw = message.content.strip()
            if raw.isdigit():
                num = int(raw)
                expected = int(cnt_cfg.get("count", 0)) + 1
                last_uid = cnt_cfg.get("last_user_id")

                if message.author.id == last_uid:
                    try:
                        await message.delete()
                    except (discord.Forbidden, discord.HTTPException):
                        pass
                    await message.channel.send(
                        f"{CROSS} **{message.author.name}** cannot count twice in a row.",
                        delete_after=4,
                    )
                    return

                if num == expected:
                    cnt_cfg["count"] = expected
                    cnt_cfg["last_user_id"] = message.author.id
                    save_data(db)
                    try:
                        await message.add_reaction(TICK)
                    except discord.HTTPException:
                        await message.add_reaction("✅")
                else:
                    try:
                        await message.delete()
                    except (discord.Forbidden, discord.HTTPException):
                        pass
                    cnt_cfg["count"] = 0
                    cnt_cfg["last_user_id"] = None
                    save_data(db)
                    await message.channel.send(
                        f"{CROSS} Wrong count by **{message.author.name}** (expected **{expected}**). Reset to **0**.",
                        delete_after=5,
                    )
                return

        # 2. Auto-responder & auto-react
        content_lower = message.content.lower()
        for trigger, response in db.get("autoresponder", {}).get(gid, {}).items():
            if trigger.lower() in content_lower:
                await message.channel.send(response, allowed_mentions=discord.AllowedMentions.none())
                break
        for trigger, emoji in db.get("autoreact", {}).get(gid, {}).items():
            if trigger.lower() in content_lower:
                try:
                    await message.add_reaction(emoji)
                except discord.HTTPException:
                    pass

        # 3. Sticky message refresh with rate-limit cooldown
        sticky_cfg = db.get("sticky", {}).get(str(message.channel.id))
        if sticky_cfg and isinstance(message.channel, discord.TextChannel):
            now = time.monotonic()
            if now - _sticky_cooldown.get(message.channel.id, 0.0) >= STICKY_COOLDOWN_SECONDS:
                _sticky_cooldown[message.channel.id] = now
                old_id = sticky_cfg.get("last_msg_id")
                if old_id:
                    try:
                        old_msg = await message.channel.fetch_message(old_id)
                        await old_msg.delete()
                    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                        pass
                try:
                    sent = await message.channel.send(f"📌 {sticky_cfg['content']}")
                    sticky_cfg["last_msg_id"] = sent.id
                    save_data(db)
                except (discord.Forbidden, discord.HTTPException):
                    pass

    # 4. Dispatch prefix / no-prefix commands (Server + DM)
    await bot.process_commands(message)


# ---------------- Prefix & No-Prefix Commands ----------------

@bot.command(name="help", aliases=["h"])
async def help_cmd(ctx: commands.Context):
    await ctx.send(embed=build_help_embed("overview"), view=HelpGUIView(ctx.author.id))


@bot.command(name="ping")
async def ping_cmd(ctx: commands.Context):
    await ctx.send(f"{TICK} Latency: `{round(bot.latency * 1000)}ms`")


@bot.command(name="give")
@commands.guild_only()
async def give_cmd(ctx: commands.Context, member: discord.Member, role: discord.Role):
    _, msg = await toggle_member_role(ctx.guild, ctx.author, member, role)
    await ctx.send(msg)


@bot.command(name="ticket")
@commands.guild_only()
async def ticket_cmd(ctx: commands.Context, subcommand: str, target: Optional[discord.Member] = None, role: Optional[discord.Role] = None):
    sub = subcommand.lower()
    cfg = get_ticket_cfg(ctx.guild.id)

    if sub == "setup":
        if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.administrator:
            return await ctx.send(f"{CROSS} Administrator permission required.")
        log_ch = ctx.message.channel_mentions[0] if ctx.message.channel_mentions else None
        sup_role = role or (ctx.message.role_mentions[0] if ctx.message.role_mentions else None)
        if log_ch:
            cfg["log_channel_id"] = log_ch.id
        if sup_role:
            cfg["support_role_id"] = sup_role.id
        save_data(db)
        return await ctx.send(
            f"{TICK} Ticket config updated. Logs: {log_ch.mention if log_ch else 'Unchanged'} | "
            f"Support: {sup_role.mention if sup_role else 'Unchanged'}"
        )

    if sub == "panel":
        if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.administrator:
            return await ctx.send(f"{CROSS} Administrator permission required.")
        embed = discord.Embed(
            title="Support Tickets",
            description="Click **Create Ticket** below to open a private, locked ticket channel.",
            color=discord.Color.blurple(),
        )
        await ctx.send(embed=embed, view=TicketPanelView())
        return

    if sub == "close":
        if not isinstance(ctx.channel, discord.TextChannel) or not is_ticket_staff(ctx.author, ctx.guild):
            return await ctx.send(f"{CROSS} Staff/admin/owner only inside a ticket.")
        _, msg = await _close_ticket_channel(ctx.guild, ctx.channel, ctx.author, "Closed via command")
        return await ctx.send(msg)

    if sub == "add" and target and isinstance(ctx.channel, discord.TextChannel):
        if not is_ticket_staff(ctx.author, ctx.guild):
            return await ctx.send(f"{CROSS} Staff/admin/owner only.")
        await ctx.channel.set_permissions(target, view_channel=True, send_messages=True, read_message_history=True)
        return await ctx.send(f"{TICK} Added {target.mention} to ticket.")

    if sub == "remove" and target and isinstance(ctx.channel, discord.TextChannel):
        if not is_ticket_staff(ctx.author, ctx.guild):
            return await ctx.send(f"{CROSS} Staff/admin/owner only.")
        await ctx.channel.set_permissions(target, overwrite=None)
        return await ctx.send(f"{TICK} Removed {target.mention} from ticket.")

    await ctx.send(f"{CROSS} Usage: `ticket setup #logs @role`, `ticket panel`, `ticket add @user`, `ticket remove @user`, `ticket close`.")


@bot.command(name="antinuke")
@commands.guild_only()
async def antinuke_cmd(ctx: commands.Context, option: str):
    if not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Owner permission required.")
    gid = str(ctx.guild.id)
    opt = option.lower()
    if opt == "enable":
        log_ch = discord.utils.get(ctx.guild.text_channels, name="antinuke-logs")
        if not log_ch:
            overwrites = {ctx.guild.default_role: discord.PermissionOverwrite(view_channel=False)}
            log_ch = await ctx.guild.create_text_channel("antinuke-logs", overwrites=overwrites)
        db["antinuke"][gid] = {"enabled": True, "log_channel": log_ch.id}
        save_data(db)
        await ctx.send(f"{TICK} Anti-Nuke enabled. Logs: {log_ch.mention}")
    elif opt == "disable":
        db["antinuke"][gid] = {"enabled": False, "log_channel": None}
        save_data(db)
        await ctx.send(f"{TICK} Anti-Nuke disabled.")
    else:
        await ctx.send(f"{CROSS} Use `enable` or `disable`.")


@bot.command(name="wl")
@commands.guild_only()
async def wl_cmd(ctx: commands.Context, member: discord.Member):
    if not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Owner permission required.")
    view = WhitelistSelectView(member, ctx.guild.id)
    await ctx.send(embed=view.create_embed(ctx.author), view=view)


@bot.command(name="unwl")
@commands.guild_only()
async def unwl_cmd(ctx: commands.Context, member: discord.Member):
    if not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Owner permission required.")
    db.get("wl", {}).get(str(ctx.guild.id), {}).pop(str(member.id), None)
    save_data(db)
    await ctx.send(f"{TICK} Removed **{member.name}** from whitelist.")


@bot.command(name="extraowner")
@commands.guild_only()
async def extraowner_cmd(ctx: commands.Context, action: str, member: Optional[discord.Member] = None):
    if ctx.author.id != ctx.guild.owner_id and not is_bot_owner(ctx.author.id):
        return await ctx.send(f"{CROSS} Only the server owner can manage extra owners.")
    gid = str(ctx.guild.id)
    act = action.lower()
    if act == "set" and member:
        db["extraowner"][gid] = member.id
        save_data(db)
        await ctx.send(f"{TICK} Extra owner set to **{member.name}**.")
    elif act == "view":
        eo_id = db.get("extraowner", {}).get(gid)
        if not eo_id:
            return await ctx.send(f"{CROSS} No extra owner configured.")
        user = await bot.fetch_user(eo_id)
        await ctx.send(f"{TICK} Extra owner: **{user.name}**")
    elif act == "remove":
        db.get("extraowner", {}).pop(gid, None)
        save_data(db)
        await ctx.send(f"{TICK} Extra owner removed.")


@bot.command(name="autobotrole")
@commands.guild_only()
async def autobotrole_cmd(ctx: commands.Context, role: discord.Role):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.administrator:
        return await ctx.send(f"{CROSS} Administrator permission required.")
    db["autorole_bot"][str(ctx.guild.id)] = role.id
    save_data(db)
    await ctx.send(f"{TICK} Bot auto-role set to **{role.name}**.")


@bot.command(name="autorole")
@commands.guild_only()
async def autorole_cmd(ctx: commands.Context, role: discord.Role):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.administrator:
        return await ctx.send(f"{CROSS} Administrator permission required.")
    db["autorole_user"][str(ctx.guild.id)] = role.id
    save_data(db)
    await ctx.send(f"{TICK} Member auto-role set to **{role.name}**.")


@bot.command(name="noprefix")
async def noprefix_cmd(ctx: commands.Context, action_or_member: str, duration: Optional[str] = None):
    if not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Owner permission required.")
    if action_or_member.lower() == "remove" and ctx.message.mentions:
        target = ctx.message.mentions[0]
        db["noprefix"].pop(str(target.id), None)
        save_data(db)
        return await ctx.send(f"{TICK} Removed no-prefix from **{target.name}**.")
    if ctx.message.mentions and duration:
        msg = await grant_noprefix(ctx.author.id, ctx.message.mentions[0], duration)
        return await ctx.send(msg)
    await ctx.send(f"{CROSS} Usage: `noprefix @user <7d|1m|1y|permanent>` or `noprefix remove @user`.")


@bot.command(name="counting")
@commands.guild_only()
async def counting_cmd(ctx: commands.Context, subcommand: str, channel: Optional[discord.TextChannel] = None):
    sub = subcommand.lower()
    if sub == "set" and channel:
        await set_counting_channel(ctx.guild, channel)
        return await ctx.send(f"{TICK} Counting channel set to {channel.mention}.")
    if sub == "status":
        cfg = db.get("counting", {}).get(str(ctx.guild.id))
        if not cfg:
            return await ctx.send(f"{CROSS} Counting channel is not set.")
        return await ctx.send(f"{TICK} Channel: <#{cfg['channel_id']}> | Count: **{cfg['count']}**")
    await ctx.send(f"{CROSS} Usage: `counting set #channel` or `counting status`.")


@bot.command(name="warn")
@commands.guild_only()
async def warn_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided"):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.manage_messages:
        return await ctx.send(f"{CROSS} Manage Messages permission required.")
    ok, err = can_moderate_target(ctx.guild, ctx.author, member)
    if not ok:
        return await ctx.send(f"{CROSS} {err}")
    gid, uid = str(ctx.guild.id), str(member.id)
    db["warns"].setdefault(gid, {}).setdefault(uid, []).append({"reason": reason, "by": ctx.author.name})
    save_data(db)
    await ctx.send(f"{TICK} Warned **{member.name}**. Total warns: {len(db['warns'][gid][uid])}.")


@bot.command(name="warnremove")
@commands.guild_only()
async def warnremove_cmd(ctx: commands.Context, member: discord.Member):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.administrator:
        return await ctx.send(f"{CROSS} Administrator permission required.")
    warns = db.get("warns", {}).get(str(ctx.guild.id), {}).get(str(member.id), [])
    if warns:
        warns.pop()
        save_data(db)
    await ctx.send(f"{TICK} Remaining warns for **{member.name}**: {len(warns)}.")


@bot.command(name="strike")
@commands.guild_only()
async def strike_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided"):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.manage_messages:
        return await ctx.send(f"{CROSS} Manage Messages permission required.")
    ok, err = can_moderate_target(ctx.guild, ctx.author, member)
    if not ok:
        return await ctx.send(f"{CROSS} {err}")
    gid, uid = str(ctx.guild.id), str(member.id)
    db["strikes"].setdefault(gid, {}).setdefault(uid, []).append({"reason": reason, "by": ctx.author.name})
    save_data(db)
    await ctx.send(f"{TICK} Strike issued to **{member.name}**. Total strikes: {len(db['strikes'][gid][uid])}.")


@bot.command(name="strikeremove")
@commands.guild_only()
async def strikeremove_cmd(ctx: commands.Context, member: discord.Member):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.administrator:
        return await ctx.send(f"{CROSS} Administrator permission required.")
    strikes = db.get("strikes", {}).get(str(ctx.guild.id), {}).get(str(member.id), [])
    if strikes:
        strikes.pop()
        save_data(db)
    await ctx.send(f"{TICK} Remaining strikes for **{member.name}**: {len(strikes)}.")


@bot.command(name="ban")
@commands.guild_only()
async def ban_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided"):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.ban_members:
        return await ctx.send(f"{CROSS} Ban Members permission required.")
    ok, err = can_moderate_target(ctx.guild, ctx.author, member)
    if not ok:
        return await ctx.send(f"{CROSS} {err}")
    await member.ban(reason=f"{reason} (by {ctx.author.name})")
    await ctx.send(f"{TICK} Banned **{member.name}**.")


@bot.command(name="kick")
@commands.guild_only()
async def kick_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason provided"):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.kick_members:
        return await ctx.send(f"{CROSS} Kick Members permission required.")
    ok, err = can_moderate_target(ctx.guild, ctx.author, member)
    if not ok:
        return await ctx.send(f"{CROSS} {err}")
    await member.kick(reason=f"{reason} (by {ctx.author.name})")
    await ctx.send(f"{TICK} Kicked **{member.name}**.")


@bot.command(name="timeout")
@commands.guild_only()
async def timeout_cmd(ctx: commands.Context, member: discord.Member, duration: str, *, reason: str = "No reason provided"):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.moderate_members:
        return await ctx.send(f"{CROSS} Moderate Members permission required.")
    ok, err = can_moderate_target(ctx.guild, ctx.author, member)
    if not ok:
        return await ctx.send(f"{CROSS} {err}")
    exp, is_perm = parse_duration(duration)
    if is_perm or exp is None:
        return await ctx.send(f"{CROSS} Use a valid duration like `10m`, `1h`, `1d`.")
    until = datetime.datetime.fromtimestamp(exp, tz=datetime.timezone.utc)
    await member.timeout(until, reason=f"{reason} (by {ctx.author.name})")
    await ctx.send(f"{TICK} Timed out **{member.name}** until {format_expiry(exp)}.")


@bot.command(name="nick")
@commands.guild_only()
async def nick_cmd(ctx: commands.Context, member: discord.Member, *, nickname: str):
    if not ctx.author.guild_permissions.manage_nicknames and not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Manage Nicknames permission required.")
    await member.edit(nick=nickname[:32], reason=f"Changed by {ctx.author.name}")
    await ctx.send(f"{TICK} Nickname updated for **{member.name}**.")


@bot.command(name="dm")
async def dm_cmd(ctx: commands.Context, user: discord.User, *, message: str):
    if not is_bot_owner(ctx.author.id):
        return await ctx.send(f"{CROSS} Only the bot owner can use DM commands.")
    _, msg = await send_dm_user(user, message, ctx.author.name)
    await ctx.send(msg)


@bot.command(name="dm_all", aliases=["dmall"])
@commands.guild_only()
async def dm_all_cmd(ctx: commands.Context, *, message: str):
    if not is_bot_owner(ctx.author.id):
        return await ctx.send(f"{CROSS} Only the bot owner can use DM broadcast commands.")
    status = await ctx.send(f"{TICK} Sending DMs to server members...")
    sent, failed = await send_dm_all(ctx.guild, message, ctx.author.name)
    await status.edit(content=f"{TICK} DM broadcast complete. Sent: **{sent}**, Failed: **{failed}**.")


@bot.command(name="autoresponder")
@commands.guild_only()
async def autoresponder_cmd(ctx: commands.Context, action: str, trigger: Optional[str] = None, *, response: Optional[str] = None):
    if not ctx.author.guild_permissions.manage_guild and not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Manage Server permission required.")
    gid = str(ctx.guild.id)
    db["autoresponder"].setdefault(gid, {})
    act = action.lower()
    if act == "add" and trigger and response:
        db["autoresponder"][gid][trigger] = response
        save_data(db)
        await ctx.send(f"{TICK} Auto-responder added for `{trigger}`.")
    elif act == "delete" and trigger:
        db["autoresponder"][gid].pop(trigger, None)
        save_data(db)
        await ctx.send(f"{TICK} Auto-responder removed for `{trigger}`.")
    elif act == "list":
        keys = list(db["autoresponder"][gid].keys())
        await ctx.send(f"{TICK} Triggers: {', '.join(keys) if keys else 'None'}")


@bot.command(name="emoji_add", aliases=["emojiadd"])
@commands.guild_only()
async def emoji_add_cmd(ctx: commands.Context, source: str = "", *, name: Optional[str] = None):
    att = ctx.message.attachments[0] if ctx.message.attachments else None
    _, msg = await add_custom_emoji_to_guild(ctx.guild, source, custom_name=name, attachment=att)
    await ctx.send(msg)


@bot.command(name="emoji")
@commands.guild_only()
async def emoji_cmd(ctx: commands.Context, action: str, source: str = "", *, name: Optional[str] = None):
    if action.lower() != "add":
        return await ctx.send(f"{CROSS} Use `emoji add <source> [name]`.")
    att = ctx.message.attachments[0] if ctx.message.attachments else None
    _, msg = await add_custom_emoji_to_guild(ctx.guild, source, custom_name=name, attachment=att)
    await ctx.send(msg)


@bot.command(name="emojidelete")
@commands.guild_only()
async def emojidelete_cmd(ctx: commands.Context, emoji: discord.Emoji):
    if not ctx.author.guild_permissions.manage_emojis_and_stickers and not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Manage Emojis permission required.")
    if emoji.guild != ctx.guild:
        return await ctx.send(f"{CROSS} Emoji does not belong to this server.")
    await emoji.delete(reason=f"Deleted by {ctx.author.name}")
    await ctx.send(f"{TICK} Emoji deleted.")


@bot.command(name="purge")
@commands.guild_only()
async def purge_cmd(ctx: commands.Context, amount: int):
    if not ctx.author.guild_permissions.manage_messages and not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Manage Messages permission required.")
    if not 1 <= amount <= 1000:
        return await ctx.send(f"{CROSS} Choose a value between 1 and 1000.")
    deleted = await ctx.channel.purge(limit=amount + 1)
    await ctx.send(f"{TICK} Deleted {max(0, len(deleted) - 1)} messages.", delete_after=3)


@bot.command(name="lock")
@commands.guild_only()
async def lock_cmd(ctx: commands.Context):
    if not ctx.author.guild_permissions.manage_channels and not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Manage Channels permission required.")
    await ctx.channel.set_permissions(ctx.guild.default_role, send_messages=False)
    await ctx.send(f"{TICK} Channel locked.")


@bot.command(name="unlock")
@commands.guild_only()
async def unlock_cmd(ctx: commands.Context):
    if not ctx.author.guild_permissions.manage_channels and not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Manage Channels permission required.")
    await ctx.channel.set_permissions(ctx.guild.default_role, send_messages=None)
    await ctx.send(f"{TICK} Channel unlocked.")


@bot.command(name="say")
@commands.guild_only()
async def say_cmd(ctx: commands.Context, *, message: str):
    if not ctx.author.guild_permissions.manage_messages and not is_owner_or_os(ctx):
        return
    await ctx.message.delete()
    await ctx.send(discord.utils.escape_mentions(message), allowed_mentions=discord.AllowedMentions.none())


@bot.command(name="snipe")
@commands.guild_only()
async def snipe_cmd(ctx: commands.Context):
    snipes = db.get("snipes", {}).get(str(ctx.guild.id), [])
    if not snipes:
        return await ctx.send(f"{CROSS} No recently deleted messages.")
    view = SnipePagination(snipes, ctx.author.id)
    await ctx.send(embed=view.create_embed(), view=view)


@bot.command(name="serverprofile")
@commands.guild_only()
async def serverprofile_cmd(ctx: commands.Context, action: str = "view", *, bio: str = ""):
    gid = str(ctx.guild.id)
    if action.lower() == "set":
        if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.manage_guild:
            return await ctx.send(f"{CROSS} Manage Server permission required.")
        db["server_profiles"][gid] = {"name": ctx.guild.name, "bio": bio[:300] or "No bio set."}
        save_data(db)
        return await ctx.send(f"{TICK} Saved server profile for **{ctx.guild.name}**.")
    prof = db.get("server_profiles", {}).get(gid)
    if not prof:
        return await ctx.send(f"{CROSS} No custom server profile saved.")
    await ctx.send(f"{TICK} **{prof['name']}**: {prof['bio']}")


@bot.command(name="slowmode")
@commands.guild_only()
async def slowmode_cmd(ctx: commands.Context, seconds: int):
    if not ctx.author.guild_permissions.manage_channels:
        return await ctx.send(f"{CROSS} Manage Channels permission required.")
    seconds = max(0, min(seconds, 21600))
    await ctx.channel.edit(rate_limit_per_user=seconds)
    await ctx.send(f"{TICK} Slowmode set to **{seconds}s**.")


@bot.command(name="userinfo")
@commands.guild_only()
async def userinfo_cmd(ctx: commands.Context, member: Optional[discord.Member] = None):
    target = member or ctx.author
    embed = discord.Embed(title=target.name, color=discord.Color.blurple())
    embed.add_field(name="Top Role", value=target.top_role.mention)
    embed.set_thumbnail(url=target.display_avatar.url)
    await ctx.send(embed=embed)


@bot.command(name="serverinfo")
@commands.guild_only()
async def serverinfo_cmd(ctx: commands.Context):
    g = ctx.guild
    embed = discord.Embed(title=g.name, color=discord.Color.teal())
    embed.add_field(name="Members", value=str(g.member_count))
    embed.add_field(name="Channels", value=str(len(g.channels)))
    await ctx.send(embed=embed)


@bot.command(name="roleinfo")
@commands.guild_only()
async def roleinfo_cmd(ctx: commands.Context, role: discord.Role):
    embed = discord.Embed(title=role.name, color=role.color if role.color.value else discord.Color.blurple())
    embed.add_field(name="Members", value=str(len(role.members)), inline=True)
    embed.add_field(name="Mentionable", value=str(role.mentionable), inline=True)
    await ctx.send(embed=embed)


@bot.command(name="sticky")
@commands.guild_only()
async def sticky_cmd(ctx: commands.Context, action: str, *, text: str = ""):
    if not isinstance(ctx.channel, discord.TextChannel):
        return await ctx.send(f"{CROSS} Text channel only.")
    act = action.lower()
    if act == "set" and text:
        sent = await ctx.channel.send(f"📌 {text[:1500]}")
        db["sticky"][str(ctx.channel.id)] = {"content": text[:1500], "last_msg_id": sent.id}
        save_data(db)
        return await ctx.send(f"{TICK} Sticky message set.")
    if act == "clear":
        db["sticky"].pop(str(ctx.channel.id), None)
        save_data(db)
        return await ctx.send(f"{TICK} Sticky message cleared.")
    await ctx.send(f"{CROSS} Usage: `sticky set <text>` or `sticky clear`.")


@bot.command(name="reactionrole")
@commands.guild_only()
async def reactionrole_cmd(ctx: commands.Context, action: str, message_id: str, emoji: str, role: discord.Role):
    if action.lower() != "add" or not message_id.isdigit():
        return await ctx.send(f"{CROSS} Usage: `reactionrole add <message_id> <emoji> @role`.")
    msg = await ctx.channel.fetch_message(int(message_id))
    await msg.add_reaction(emoji)
    db["reaction_roles"].setdefault(message_id, {})[emoji] = role.id
    save_data(db)
    await ctx.send(f"{TICK} Bound {emoji} to **{role.name}**.")


@bot.command(name="backup")
@commands.guild_only()
async def backup_cmd(ctx: commands.Context, action: str = "view"):
    g = ctx.guild
    act = action.lower()
    if act == "create":
        db["backups"][str(g.id)] = {
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "roles": [r.name for r in g.roles if not r.is_default()][:50],
            "channels": [c.name for c in g.channels][:100],
        }
        save_data(db)
        return await ctx.send(f"{TICK} Backup saved ({len(g.roles) - 1} roles, {len(g.channels)} channels).")
    b = db.get("backups", {}).get(str(g.id))
    if not b:
        return await ctx.send(f"{CROSS} No backup saved.")
    await ctx.send(f"{TICK} Saved at `{b['created_at']}` | Roles: {len(b['roles'])} | Channels: {len(b['channels'])}")


# ---------------- Slash Command Groups (Public Responses) ----------------

@bot.tree.command(name="help", description="Open the interactive Command Center GUI")
async def help_slash(interaction: discord.Interaction):
    await interaction.response.send_message(
        embed=build_help_embed("overview"),
        view=HelpGUIView(interaction.user.id),
    )


@bot.tree.command(name="ping", description="Check bot latency")
async def ping_slash(interaction: discord.Interaction):
    await interaction.response.send_message(f"{TICK} Latency: `{round(bot.latency * 1000)}ms`")


ticket_group = app_commands.Group(name="ticket", description="Ticket panel, setup, members, and close")


@ticket_group.command(name="setup", description="Set ticket log channel and support role")
async def ticket_setup_slash(
    interaction: discord.Interaction,
    log_channel: Optional[discord.TextChannel] = None,
    support_role: Optional[discord.Role] = None,
):
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return await interaction.response.send_message(f"{CROSS} Server only.")
    if not is_owner_or_os(interaction) and not interaction.user.guild_permissions.administrator:
        return await interaction.response.send_message(f"{CROSS} Administrator permission required.")
    cfg = get_ticket_cfg(interaction.guild.id)
    if log_channel:
        cfg["log_channel_id"] = log_channel.id
    if support_role:
        cfg["support_role_id"] = support_role.id
    save_data(db)
    await interaction.response.send_message(
        f"{TICK} Ticket config updated. Logs: {log_channel.mention if log_channel else 'Unchanged'} | "
        f"Support: {support_role.mention if support_role else 'Unchanged'}"
    )


@ticket_group.command(name="panel", description="Send the Create Ticket panel")
async def ticket_panel_slash(interaction: discord.Interaction):
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return await interaction.response.send_message(f"{CROSS} Server only.")
    if not is_owner_or_os(interaction) and not interaction.user.guild_permissions.administrator:
        return await interaction.response.send_message(f"{CROSS} Administrator permission required.")
    embed = discord.Embed(
        title="Support Tickets",
        description="Click **Create Ticket** below to open a private, locked ticket channel.",
        color=discord.Color.blurple(),
    )
    await interaction.response.send_message(embed=embed, view=TicketPanelView())


@ticket_group.command(name="add", description="Add a member to the current ticket")
async def ticket_add_slash(interaction: discord.Interaction, member: discord.Member):
    if not interaction.guild or not isinstance(interaction.user, discord.Member) or not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message(f"{CROSS} Text channel only.")
    if not is_ticket_staff(interaction.user, interaction.guild):
        return await interaction.response.send_message(f"{CROSS} Staff/admin/owner only.")
    await interaction.channel.set_permissions(member, view_channel=True, send_messages=True, read_message_history=True)
    await interaction.response.send_message(f"{TICK} Added {member.mention} to ticket.")


@ticket_group.command(name="remove", description="Remove a member from the current ticket")
async def ticket_remove_slash(interaction: discord.Interaction, member: discord.Member):
    if not interaction.guild or not isinstance(interaction.user, discord.Member) or not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message(f"{CROSS} Text channel only.")
    if not is_ticket_staff(interaction.user, interaction.guild):
        return await interaction.response.send_message(f"{CROSS} Staff/admin/owner only.")
    await interaction.channel.set_permissions(member, overwrite=None)
    await interaction.response.send_message(f"{TICK} Removed {member.mention} from ticket.")


@ticket_group.command(name="close", description="Close the current ticket and log transcript")
async def ticket_close_slash(interaction: discord.Interaction, reason: str = "Closed"):
    if not interaction.guild or not isinstance(interaction.user, discord.Member) or not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message(f"{CROSS} Text channel only.")
    if not is_ticket_staff(interaction.user, interaction.guild):
        return await interaction.response.send_message(f"{CROSS} Staff/admin/owner only.")
    ok, msg = await _close_ticket_channel(interaction.guild, interaction.channel, interaction.user, reason)
    await interaction.response.send_message(msg)


bot.tree.add_command(ticket_group)

sec_group = app_commands.Group(name="security", description="Anti-Nuke, whitelist, and extra owner")


@sec_group.command(name="antinuke", description="Enable or disable Anti-Nuke")
async def sec_antinuke(interaction: discord.Interaction, option: str):
    if not interaction.guild or not is_owner_or_os(interaction):
        return await interaction.response.send_message(f"{CROSS} Owner permission required.")
    gid = str(interaction.guild.id)
    opt = option.lower()
    if opt == "enable":
        log_ch = discord.utils.get(interaction.guild.text_channels, name="antinuke-logs")
        if not log_ch:
            overwrites = {interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False)}
            log_ch = await interaction.guild.create_text_channel("antinuke-logs", overwrites=overwrites)
        db["antinuke"][gid] = {"enabled": True, "log_channel": log_ch.id}
        save_data(db)
        await interaction.response.send_message(f"{TICK} Anti-Nuke enabled. Logs: {log_ch.mention}")
    else:
        db["antinuke"][gid] = {"enabled": False, "log_channel": None}
        save_data(db)
        await interaction.response.send_message(f"{TICK} Anti-Nuke disabled.")


@sec_group.command(name="wl", description="Open whitelist editor for a member")
async def sec_wl(interaction: discord.Interaction, member: discord.Member):
    if not interaction.guild or not is_owner_or_os(interaction):
        return await interaction.response.send_message(f"{CROSS} Owner permission required.")
    view = WhitelistSelectView(member, interaction.guild.id)
    await interaction.response.send_message(embed=view.create_embed(interaction.user), view=view)


@sec_group.command(name="unwl", description="Remove a member from whitelist")
async def sec_unwl(interaction: discord.Interaction, member: discord.Member):
    if not interaction.guild or not is_owner_or_os(interaction):
        return await interaction.response.send_message(f"{CROSS} Owner permission required.")
    db.get("wl", {}).get(str(interaction.guild.id), {}).pop(str(member.id), None)
    save_data(db)
    await interaction.response.send_message(f"{TICK} Removed **{member.name}** from whitelist.")


@sec_group.command(name="extraowner", description="Set, view, or remove extra owner")
async def sec_extraowner(interaction: discord.Interaction, action: str, member: Optional[discord.Member] = None):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    if interaction.user.id != interaction.guild.owner_id and not is_bot_owner(interaction.user.id):
        return await interaction.response.send_message(f"{CROSS} Server owner or bot owner required.")
    gid = str(interaction.guild.id)
    act = action.lower()
    if act == "set" and member:
        db["extraowner"][gid] = member.id
        save_data(db)
        return await interaction.response.send_message(f"{TICK} Extra owner set to **{member.name}**.")
    if act == "remove":
        db.get("extraowner", {}).pop(gid, None)
        save_data(db)
        return await interaction.response.send_message(f"{TICK} Extra owner removed.")
    eo_id = db.get("extraowner", {}).get(gid)
    await interaction.response.send_message(f"{TICK} Extra owner ID: `{eo_id}`" if eo_id else f"{CROSS} Not set.")


bot.tree.add_command(sec_group)

access_group = app_commands.Group(name="access", description="No-prefix access management")


@access_group.command(name="noprefix", description="Grant or remove no-prefix access")
async def access_noprefix(interaction: discord.Interaction, user: discord.User, duration: str = "permanent", remove: bool = False):
    if not is_owner_or_os(interaction):
        return await interaction.response.send_message(f"{CROSS} Owner permission required.")
    if remove:
        db["noprefix"].pop(str(user.id), None)
        save_data(db)
        return await interaction.response.send_message(f"{TICK} Removed no-prefix from **{user.name}**.")
    msg = await grant_noprefix(interaction.user.id, user, duration)
    await interaction.response.send_message(msg)


bot.tree.add_command(access_group)

mod_group = app_commands.Group(name="mod", description="Moderation commands")


@mod_group.command(name="warn", description="Warn a member")
async def mod_warn(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    gid, uid = str(interaction.guild.id), str(member.id)
    db["warns"].setdefault(gid, {}).setdefault(uid, []).append({"reason": reason, "by": interaction.user.name})
    save_data(db)
    await interaction.response.send_message(f"{TICK} Warned **{member.name}** ({len(db['warns'][gid][uid])} warns).")


@mod_group.command(name="strike", description="Strike a member")
async def mod_strike(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    gid, uid = str(interaction.guild.id), str(member.id)
    db["strikes"].setdefault(gid, {}).setdefault(uid, []).append({"reason": reason, "by": interaction.user.name})
    save_data(db)
    await interaction.response.send_message(f"{TICK} Struck **{member.name}** ({len(db['strikes'][gid][uid])} strikes).")


@mod_group.command(name="ban", description="Ban a member")
async def mod_ban(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    await member.ban(reason=f"{reason} (by {interaction.user.name})")
    await interaction.response.send_message(f"{TICK} Banned **{member.name}**.")


@mod_group.command(name="kick", description="Kick a member")
async def mod_kick(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    await member.kick(reason=f"{reason} (by {interaction.user.name})")
    await interaction.response.send_message(f"{TICK} Kicked **{member.name}**.")


@mod_group.command(name="timeout", description="Timeout a member")
async def mod_timeout(interaction: discord.Interaction, member: discord.Member, duration: str, reason: str = "No reason provided"):
    exp, is_perm = parse_duration(duration)
    if is_perm or exp is None:
        return await interaction.response.send_message(f"{CROSS} Invalid duration.")
    until = datetime.datetime.fromtimestamp(exp, tz=datetime.timezone.utc)
    await member.timeout(until, reason=f"{reason} (by {interaction.user.name})")
    await interaction.response.send_message(f"{TICK} Timed out **{member.name}**.")


@mod_group.command(name="purge", description="Delete messages")
async def mod_purge(interaction: discord.Interaction, amount: int):
    if not isinstance(interaction.channel, discord.TextChannel) or not 1 <= amount <= 1000:
        return await interaction.response.send_message(f"{CROSS} Use 1-1000 in a text channel.")
    await interaction.response.defer()
    deleted = await interaction.channel.purge(limit=amount)
    await interaction.followup.send(f"{TICK} Deleted {len(deleted)} messages.")


bot.tree.add_command(mod_group)

dm_group = app_commands.Group(name="dm", description="Direct message commands (Bot Owner only)")


@dm_group.command(name="user", description="Send a DM to one user (Bot Owner only)")
async def dm_user_slash(interaction: discord.Interaction, user: discord.User, message: str):
    if not is_bot_owner(interaction.user.id):
        return await interaction.response.send_message(f"{CROSS} Only the bot owner can use DM commands.")
    _, msg = await send_dm_user(user, message, interaction.user.name)
    await interaction.response.send_message(msg)


@dm_group.command(name="all", description="Send a DM to non-bot server members (Bot Owner only)")
async def dm_all_slash(interaction: discord.Interaction, message: str):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    if not is_bot_owner(interaction.user.id):
        return await interaction.response.send_message(f"{CROSS} Only the bot owner can use DM broadcast commands.")
    await interaction.response.defer()
    sent, failed = await send_dm_all(interaction.guild, message, interaction.user.name)
    await interaction.followup.send(f"{TICK} Sent: **{sent}**, Failed: **{failed}**.")


bot.tree.add_command(dm_group)

roles_group = app_commands.Group(name="roles", description="Give/toggle roles, auto-roles, reaction roles, and responders")


@roles_group.command(name="give", description="Give or remove a role on a member")
async def roles_give(interaction: discord.Interaction, member: discord.Member, role: discord.Role):
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return await interaction.response.send_message(f"{CROSS} Server only.")
    _, msg = await toggle_member_role(interaction.guild, interaction.user, member, role)
    await interaction.response.send_message(msg)


@roles_group.command(name="auto_bot", description="Set bot auto-role")
async def roles_auto_bot(interaction: discord.Interaction, role: discord.Role):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    db["autorole_bot"][str(interaction.guild.id)] = role.id
    save_data(db)
    await interaction.response.send_message(f"{TICK} Bot auto-role set to **{role.name}**.")


@roles_group.command(name="auto_user", description="Set member auto-role")
async def roles_auto_user(interaction: discord.Interaction, role: discord.Role):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    db["autorole_user"][str(interaction.guild.id)] = role.id
    save_data(db)
    await interaction.response.send_message(f"{TICK} Member auto-role set to **{role.name}**.")


@roles_group.command(name="reaction_add", description="Bind emoji on a message to a role")
async def roles_reaction_add(interaction: discord.Interaction, message_id: str, emoji: str, role: discord.Role):
    if not interaction.channel or not message_id.isdigit():
        return await interaction.response.send_message(f"{CROSS} Invalid input.")
    msg = await interaction.channel.fetch_message(int(message_id))
    await msg.add_reaction(emoji)
    db["reaction_roles"].setdefault(message_id, {})[emoji] = role.id
    save_data(db)
    await interaction.response.send_message(f"{TICK} Bound {emoji} to **{role.name}**.")


@roles_group.command(name="responder_add", description="Add an auto-responder trigger")
async def roles_responder_add(interaction: discord.Interaction, trigger: str, response: str):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    db["autoresponder"].setdefault(str(interaction.guild.id), {})[trigger] = response
    save_data(db)
    await interaction.response.send_message(f"{TICK} Auto-responder added for `{trigger}`.")


bot.tree.add_command(roles_group)

server_group = app_commands.Group(name="server", description="Counting, sticky, backups, locks, and profile")


@server_group.command(name="counting_set", description="Set counting channel")
async def server_counting_set(interaction: discord.Interaction, channel: discord.TextChannel):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    await set_counting_channel(interaction.guild, channel)
    await interaction.response.send_message(f"{TICK} Counting channel set to {channel.mention}.")


@server_group.command(name="counting_status", description="Check counting status")
async def server_counting_status(interaction: discord.Interaction):
    cfg = db.get("counting", {}).get(str(interaction.guild.id)) if interaction.guild else None
    if not cfg:
        return await interaction.response.send_message(f"{CROSS} Not set.")
    await interaction.response.send_message(f"{TICK} <#{cfg['channel_id']}> | Count: **{cfg['count']}**")


@server_group.command(name="sticky_set", description="Set sticky message")
async def server_sticky_set(interaction: discord.Interaction, text: str):
    if not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message(f"{CROSS} Text channel only.")
    sent = await interaction.channel.send(f"📌 {text[:1500]}")
    db["sticky"][str(interaction.channel.id)] = {"content": text[:1500], "last_msg_id": sent.id}
    save_data(db)
    await interaction.response.send_message(f"{TICK} Sticky set.")


@server_group.command(name="sticky_clear", description="Clear sticky message")
async def server_sticky_clear(interaction: discord.Interaction):
    if interaction.channel:
        db["sticky"].pop(str(interaction.channel.id), None)
        save_data(db)
    await interaction.response.send_message(f"{TICK} Sticky cleared.")


@server_group.command(name="backup_create", description="Create server snapshot backup")
async def server_backup_create(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    g = interaction.guild
    db["backups"][str(g.id)] = {
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "roles": [r.name for r in g.roles if not r.is_default()][:50],
        "channels": [c.name for c in g.channels][:100],
    }
    save_data(db)
    await interaction.response.send_message(f"{TICK} Backup saved.")


@server_group.command(name="backup_view", description="View server backup summary")
async def server_backup_view(interaction: discord.Interaction):
    b = db.get("backups", {}).get(str(interaction.guild.id)) if interaction.guild else None
    if not b:
        return await interaction.response.send_message(f"{CROSS} No backup.")
    await interaction.response.send_message(f"{TICK} `{b['created_at']}` | Roles: {len(b['roles'])} | Channels: {len(b['channels'])}")


@server_group.command(name="lock", description="Lock current channel")
async def server_lock(interaction: discord.Interaction):
    if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message(f"{CROSS} Text channel only.")
    await interaction.channel.set_permissions(interaction.guild.default_role, send_messages=False)
    await interaction.response.send_message(f"{TICK} Channel locked.")


@server_group.command(name="unlock", description="Unlock current channel")
async def server_unlock(interaction: discord.Interaction):
    if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message(f"{CROSS} Text channel only.")
    await interaction.channel.set_permissions(interaction.guild.default_role, send_messages=None)
    await interaction.response.send_message(f"{TICK} Channel unlocked.")


@server_group.command(name="profile", description="Save or view server profile bio")
async def server_profile(interaction: discord.Interaction, bio: Optional[str] = None):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    gid = str(interaction.guild.id)
    if bio is not None:
        db["server_profiles"][gid] = {"name": interaction.guild.name, "bio": bio[:300]}
        save_data(db)
        return await interaction.response.send_message(f"{TICK} Profile saved.")
    prof = db.get("server_profiles", {}).get(gid)
    await interaction.response.send_message(prof["bio"] if prof else f"{CROSS} Not set.")


bot.tree.add_command(server_group)

emoji_group = app_commands.Group(name="emoji", description="Emoji management")


@emoji_group.command(name="add", description="Add custom emoji from emoji, URL, or attachment")
async def emoji_add_slash(interaction: discord.Interaction, source: str, name: Optional[str] = None, attachment: Optional[discord.Attachment] = None):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.")
    await interaction.response.defer()
    _, msg = await add_custom_emoji_to_guild(interaction.guild, source, custom_name=name, attachment=attachment)
    await interaction.followup.send(msg)


@emoji_group.command(name="delete", description="Delete a custom emoji")
async def emoji_delete_slash(interaction: discord.Interaction, emoji_id: str):
    if not interaction.guild or not emoji_id.isdigit():
        return await interaction.response.send_message(f"{CROSS} Invalid emoji ID.")
    emoji = discord.utils.get(interaction.guild.emojis, id=int(emoji_id))
    if not emoji:
        return await interaction.response.send_message(f"{CROSS} Emoji not found in this server.")
    await emoji.delete(reason=f"Deleted by {interaction.user.name}")
    await interaction.response.send_message(f"{TICK} Deleted `{emoji.name}`.")


bot.tree.add_command(emoji_group)


@bot.event
async def on_command_error(ctx: commands.Context, error):
    if isinstance(error, commands.CommandNotFound):
        return
    if isinstance(error, commands.MissingRequiredArgument):
        return await ctx.send(f"{CROSS} Missing argument: `{error.param.name}`.")
    if isinstance(error, commands.MissingPermissions):
        return await ctx.send(f"{CROSS} Missing permissions.")
    logging.exception("Command failed", exc_info=error)
    await ctx.send(f"{CROSS} Command error.")


TOKEN = os.getenv("DISCORD_TOKEN")
if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing. Add it in Railway Variables.")
bot.run(TOKEN)
