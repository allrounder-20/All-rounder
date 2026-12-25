import asyncio
import copy
import datetime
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


intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True
intents.reactions = True

DATA_FILE = os.getenv("DATA_FILE", "bot_data.json")
DATABASE_URL = os.getenv("DATABASE_URL")

DEFAULT_DATA = {
    "owners": [int(x) for x in os.getenv("BOT_OWNER_IDS", "").split(",") if x.strip().isdigit()],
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
}


def _merge_defaults(data):
    if not isinstance(data, dict):
        data = {}
    merged = copy.deepcopy(DEFAULT_DATA)
    merged.update(data)
    for key, value in DEFAULT_DATA.items():
        if isinstance(value, dict) and not isinstance(merged.get(key), dict):
            merged[key] = {}
    if not isinstance(merged.get("owners"), list):
        merged["owners"] = copy.deepcopy(DEFAULT_DATA["owners"])
    merged["owners"] = [int(x) for x in merged["owners"] if str(x).isdigit()]
    return merged


def _connect_database() -> bool:
    if not DATABASE_URL:
        if os.getenv("RAILWAY_ENVIRONMENT"):
            raise RuntimeError("DATABASE_URL is missing. Add a PostgreSQL service and link DATABASE_URL.")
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


def has_noprefix(user_id: int) -> bool:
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
    if author.id in db.get("owners", []):
        return True
    if guild and author.id == guild.owner_id:
        return True
    if guild and db.get("extraowner", {}).get(str(guild.id)) == author.id:
        return True
    return False


def can_moderate_target(guild: discord.Guild, actor: discord.Member, member: discord.Member) -> tuple[bool, str]:
    if member.id == guild.owner_id:
        return False, "The server owner cannot be moderated."
    if actor.id != guild.owner_id and actor.id not in db.get("owners", []) and member.top_role >= actor.top_role:
        return False, "Target member has an equal or higher role than you."
    if not guild.me or member.top_role >= guild.me.top_role:
        return False, "My highest role must be above the target member's role."
    return True, ""


# Registered command names (lowercase canonical)
KNOWN_COMMANDS = {
    "help", "ping", "antinuke", "wl", "unwl", "extraowner", "autobotrole", "autorole",
    "noprefix", "serverprofile", "counting", "warn", "warnremove", "strike", "strikeremove",
    "nick", "purge", "slowmode", "dm", "dm_all", "emoji", "emoji_add", "emojidelete",
    "autoresponder", "say", "snipe", "userinfo", "serverinfo", "sticky", "reactionrole", "backup",
}


async def dynamic_prefix(bot, message: discord.Message):
    if not message.content:
        return commands.when_mentioned_or(":")(bot, message)
    # Mention prefix always allowed
    for mention in (f"<@{bot.user.id}>", f"<@!{bot.user.id}>") if bot.user else ():
        if message.content.startswith(mention):
            return [mention + " ", mention]

    # Strict lowercase for ':' prefix
    if message.content.startswith(":"):
        rest = message.content[1:].lstrip()
        first_token = rest.split()[0] if rest.split() else ""
        if first_token == first_token.lower() and first_token in KNOWN_COMMANDS:
            return [":"]
        return []

    # No-prefix: case-insensitive only for users with granted noprefix
    if message.author and not message.author.bot and has_noprefix(message.author.id):
        first_token = message.content.lstrip().split()[0].lower() if message.content.lstrip().split() else ""
        if first_token in KNOWN_COMMANDS or (first_token == "dm" and len(message.content.lstrip().split()) >= 2 and message.content.lstrip().split()[1].lower() == "all"):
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


async def send_dm_user(target: discord.User, content: str, sender_name: str) -> tuple[bool, str]:
    try:
        await target.send(f"**DM from {sender_name}:**\n{content[:1900]}")
        return True, f"{TICK} DM sent to **{target.name}**."
    except (discord.Forbidden, discord.HTTPException):
        return False, f"{CROSS} Could not DM **{target.name}** (DMs disabled or blocked)."


async def send_dm_all(guild: discord.Guild, content: str, sender_name: str) -> tuple[int, int]:
    sent = 0
    failed = 0
    members = [m for m in guild.members if not m.bot]
    for member in members:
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
    if wl_user.get(action_key) or executor.id == guild.owner_id or executor.id in db.get("owners", []):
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
    if message.author.bot or not message.guild:
        return
    gid = str(message.guild.id)

    # 1. Counting channel enforcement
    cnt_cfg = db.get("counting", {}).get(gid)
    if cnt_cfg and cnt_cfg.get("channel_id") == message.channel.id:
        raw = message.content.strip()
        if raw.isdigit():
            num = int(raw)
            expected = int(cnt_cfg.get("count", 0)) + 1
            if num == expected and message.author.id != cnt_cfg.get("last_user_id"):
                cnt_cfg["count"] = expected
                cnt_cfg["last_user_id"] = message.author.id
                save_data(db)
                try:
                    await message.add_reaction(TICK)
                except discord.HTTPException:
                    await message.add_reaction("✅")
            else:
                try:
                    await message.add_reaction(CROSS)
                except discord.HTTPException:
                    pass
                cnt_cfg["count"] = 0
                cnt_cfg["last_user_id"] = None
                save_data(db)
                await message.channel.send(f"{CROSS} Wrong count by **{message.author.name}**. Reset to **0**.")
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

    # 4. Dispatch prefix / no-prefix commands
    await bot.process_commands(message)


# ---------------- Prefix & No-Prefix Commands ----------------

@bot.command(name="help")
async def help_cmd(ctx: commands.Context):
    embed = discord.Embed(title="Command Center", color=discord.Color.blurple())
    embed.add_field(name="Security", value="`:antinuke enable|disable` `:wl @user` `:unwl @user` `:extraowner set|view|remove`", inline=False)
    embed.add_field(name="Access & Roles", value="`:autobotrole @role` `:autorole @role` `:noprefix @user <duration>`", inline=False)
    embed.add_field(name="Moderation & DM", value="`:warn @user` `:strike @user` `:nick @user <name>` `:purge <1-1000>` `:dm @user <msg>` `:dm_all <msg>`", inline=False)
    embed.add_field(name="Emoji & Chat", value="`:emoji_add <source>` `:emojidelete <emoji>` `:autoresponder` `:say <msg>` `:snipe` `:ping`", inline=False)
    embed.add_field(name="Slash Groups", value="`/counting` `/serverprofile` `/sticky` `/reactionrole` `/backup` `/dm` `/dm_all` `/emoji_add`", inline=False)
    await ctx.send(embed=embed)


@bot.command(name="ping")
async def ping_cmd(ctx: commands.Context):
    await ctx.send(f"{TICK} Latency: `{round(bot.latency * 1000)}ms`")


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
    if ctx.author.id != ctx.guild.owner_id and ctx.author.id not in db.get("owners", []):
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


@bot.command(name="nick")
@commands.guild_only()
async def nick_cmd(ctx: commands.Context, member: discord.Member, *, nickname: str):
    if not ctx.author.guild_permissions.manage_nicknames and not is_owner_or_os(ctx):
        return await ctx.send(f"{CROSS} Manage Nicknames permission required.")
    await member.edit(nick=nickname[:32], reason=f"Changed by {ctx.author.name}")
    await ctx.send(f"{TICK} Nickname updated for **{member.name}**.")


@bot.command(name="dm")
@commands.guild_only()
async def dm_cmd(ctx: commands.Context, member: discord.Member, *, message: str):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.administrator:
        return await ctx.send(f"{CROSS} Administrator permission required.")
    ok, msg = await send_dm_user(member, message, ctx.author.name)
    await ctx.send(msg)


@bot.command(name="dm_all")
@commands.guild_only()
async def dm_all_cmd(ctx: commands.Context, *, message: str):
    if not is_owner_or_os(ctx) and not ctx.author.guild_permissions.administrator:
        return await ctx.send(f"{CROSS} Administrator permission required.")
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


@bot.command(name="emoji_add")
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


# ---------------- Slash Commands ----------------

counting_group = app_commands.Group(name="counting", description="Manage the counting channel")


@counting_group.command(name="set", description="Set the channel for counting")
async def counting_set_slash(interaction: discord.Interaction, channel: discord.TextChannel):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.", ephemeral=True)
    await set_counting_channel(interaction.guild, channel)
    await interaction.response.send_message(f"{TICK} Counting channel set to {channel.mention}.")


@counting_group.command(name="status", description="Check current counting status")
async def counting_status_slash(interaction: discord.Interaction):
    cfg = db.get("counting", {}).get(str(interaction.guild.id)) if interaction.guild else None
    if not cfg:
        return await interaction.response.send_message(f"{CROSS} Counting channel is not set.", ephemeral=True)
    await interaction.response.send_message(f"{TICK} Channel: <#{cfg['channel_id']}> | Count: **{cfg['count']}**")


bot.tree.add_command(counting_group)

sticky_group = app_commands.Group(name="sticky", description="Manage sticky messages")


@sticky_group.command(name="set", description="Set a sticky message in this channel")
async def sticky_set_slash(interaction: discord.Interaction, text: str):
    if not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message(f"{CROSS} Text channel only.", ephemeral=True)
    sent = await interaction.channel.send(f"📌 {text[:1500]}")
    db["sticky"][str(interaction.channel.id)] = {"content": text[:1500], "last_msg_id": sent.id}
    save_data(db)
    await interaction.response.send_message(f"{TICK} Sticky message set.", ephemeral=True)


@sticky_group.command(name="clear", description="Clear sticky message")
async def sticky_clear_slash(interaction: discord.Interaction):
    if interaction.channel:
        db["sticky"].pop(str(interaction.channel.id), None)
        save_data(db)
    await interaction.response.send_message(f"{TICK} Sticky message cleared.", ephemeral=True)


bot.tree.add_command(sticky_group)

rr_group = app_commands.Group(name="reactionrole", description="Bind emoji reactions to roles")


@rr_group.command(name="add", description="Bind a message ID and emoji to a role")
async def rr_add_slash(interaction: discord.Interaction, message_id: str, emoji: str, role: discord.Role):
    if not interaction.channel or not message_id.isdigit():
        return await interaction.response.send_message(f"{CROSS} Invalid input.", ephemeral=True)
    msg = await interaction.channel.fetch_message(int(message_id))
    await msg.add_reaction(emoji)
    db["reaction_roles"].setdefault(message_id, {})[emoji] = role.id
    save_data(db)
    await interaction.response.send_message(f"{TICK} Bound {emoji} to **{role.name}**.", ephemeral=True)


bot.tree.add_command(rr_group)

backup_group = app_commands.Group(name="backup", description="Server snapshot backups")


@backup_group.command(name="create", description="Save server roles and channels snapshot")
async def backup_create_slash(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.", ephemeral=True)
    g = interaction.guild
    db["backups"][str(g.id)] = {
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "roles": [r.name for r in g.roles if not r.is_default()][:50],
        "channels": [c.name for c in g.channels][:100],
    }
    save_data(db)
    await interaction.response.send_message(f"{TICK} Backup saved ({len(g.roles) - 1} roles, {len(g.channels)} channels).", ephemeral=True)


@backup_group.command(name="view", description="View saved backup")
async def backup_view_slash(interaction: discord.Interaction):
    b = db.get("backups", {}).get(str(interaction.guild.id)) if interaction.guild else None
    if not b:
        return await interaction.response.send_message(f"{CROSS} No backup saved.", ephemeral=True)
    await interaction.response.send_message(f"{TICK} Saved at `{b['created_at']}` | Roles: {len(b['roles'])} | Channels: {len(b['channels'])}", ephemeral=True)


bot.tree.add_command(backup_group)


@bot.tree.command(name="help", description="Show available commands")
async def help_slash(interaction: discord.Interaction):
    embed = discord.Embed(title="Command Center", color=discord.Color.blurple())
    embed.add_field(name="Security", value="`/antinuke` `/wl` `/unwl` `/extraowner`", inline=False)
    embed.add_field(name="Access & Roles", value="`/autobotrole` `/autorole` `/noprefix`", inline=False)
    embed.add_field(name="Moderation & DM", value="`/warn` `/strike` `/nick` `/purge` `/dm` `/dm_all`", inline=False)
    embed.add_field(name="Emoji & Tools", value="`/emoji_add` `/counting` `/serverprofile` `/sticky` `/reactionrole` `/backup`", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="ping", description="Check bot latency")
async def ping_slash(interaction: discord.Interaction):
    await interaction.response.send_message(f"{TICK} Latency: `{round(bot.latency * 1000)}ms`", ephemeral=True)


@bot.tree.command(name="dm", description="Send a direct message to a user")
async def dm_slash(interaction: discord.Interaction, user: discord.User, message: str):
    if not is_owner_or_os(interaction) and not interaction.user.guild_permissions.administrator:
        return await interaction.response.send_message(f"{CROSS} Administrator permission required.", ephemeral=True)
    _, msg = await send_dm_user(user, message, interaction.user.name)
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="dm_all", description="Send a direct message to non-bot server members")
async def dm_all_slash(interaction: discord.Interaction, message: str):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.", ephemeral=True)
    if not is_owner_or_os(interaction) and not interaction.user.guild_permissions.administrator:
        return await interaction.response.send_message(f"{CROSS} Administrator permission required.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    sent, failed = await send_dm_all(interaction.guild, message, interaction.user.name)
    await interaction.followup.send(f"{TICK} DM broadcast complete. Sent: **{sent}**, Failed: **{failed}**.", ephemeral=True)


@bot.tree.command(name="emoji_add", description="Add a custom emoji from emoji, URL, or attachment")
async def emoji_add_slash(interaction: discord.Interaction, source: str, name: Optional[str] = None, attachment: Optional[discord.Attachment] = None):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    _, msg = await add_custom_emoji_to_guild(interaction.guild, source, custom_name=name, attachment=attachment)
    await interaction.followup.send(msg, ephemeral=True)


@bot.tree.command(name="noprefix", description="Grant no-prefix access")
async def noprefix_slash(interaction: discord.Interaction, user: discord.User, duration: str):
    if not is_owner_or_os(interaction):
        return await interaction.response.send_message(f"{CROSS} Owner permission required.", ephemeral=True)
    msg = await grant_noprefix(interaction.user.id, user, duration)
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="serverprofile", description="Save or view server profile bio")
async def serverprofile_slash(interaction: discord.Interaction, bio: Optional[str] = None):
    if not interaction.guild:
        return await interaction.response.send_message(f"{CROSS} Server only.", ephemeral=True)
    gid = str(interaction.guild.id)
    if bio is not None:
        db["server_profiles"][gid] = {"name": interaction.guild.name, "bio": bio[:300]}
        save_data(db)
        return await interaction.response.send_message(f"{TICK} Saved server profile.", ephemeral=True)
    prof = db.get("server_profiles", {}).get(gid)
    await interaction.response.send_message(prof["bio"] if prof else f"{CROSS} Not set.", ephemeral=True)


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
