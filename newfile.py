import discord
from discord.ext import commands
import json
import os
import asyncio
import datetime
import logging
import re
import copy

try:
    import psycopg
except ImportError:
    psycopg = None

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

# Intents configuration
intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True

# Bot setup with dual prefix ':' and '/'
bot = commands.Bot(command_prefix=[':', '/'], intents=intents, help_command=None)

# ----------------- Database Setup -----------------
# Railway: add a PostgreSQL service in the SAME Railway project and expose
# its DATABASE_URL variable to this bot service.
DATA_FILE = os.getenv("DATA_FILE", "bot_data.json")
DATABASE_URL = os.getenv("DATABASE_URL")
DEFAULT_DATA = {
    "owners": [int(x) for x in os.getenv("BOT_OWNER_IDS", "").split(",") if x.strip().isdigit()],
    "autorole_bot": {}, "autorole_user": {}, "antinuke": {},
    "autoresponder": {}, "autoreact": {}, "wl": {}, "extraowner": {},
    "snipes": {}, "warns": {}, "strikes": {}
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
    # Normalize owner IDs to integers while ignoring malformed legacy entries.
    merged["owners"] = [int(x) for x in merged["owners"] if str(x).isdigit()]
    return merged


def _connect_database():
    if not DATABASE_URL:
        if os.getenv("RAILWAY_ENVIRONMENT"):
            raise RuntimeError("DATABASE_URL is missing. Add a PostgreSQL service and reference its DATABASE_URL.")
        return None
    if psycopg is None:
        raise RuntimeError("DATABASE_URL is set but psycopg is missing. Install requirements.txt")
    # Short-lived connections avoid keeping a stale connection after Railway DB restarts.
    with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS bot_state (id SMALLINT PRIMARY KEY CHECK (id = 1), data JSONB NOT NULL)")
            cur.execute("SELECT data FROM bot_state WHERE id = 1")
            row = cur.fetchone()
            if row is None:
                initial = _read_json_data()
                cur.execute("INSERT INTO bot_state (id, data) VALUES (1, %s) ON CONFLICT (id) DO NOTHING", (psycopg.types.json.Jsonb(initial),))
                logging.info("Imported initial bot_data.json into Railway PostgreSQL")
    return True


def _read_json_data():
    if not os.path.exists(DATA_FILE):
        return _merge_defaults({})
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return _merge_defaults(json.load(f))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read {DATA_FILE}: {exc}") from exc


def load_data():
    if DATABASE_URL:
        with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT data FROM bot_state WHERE id = 1")
                row = cur.fetchone()
        if row:
            return _merge_defaults(row[0])
        return _read_json_data()
    return _read_json_data()


def save_data(data):
    data = _merge_defaults(data)
    if DATABASE_URL:
        with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO bot_state (id, data) VALUES (1, %s) "
                    "ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data",
                    (psycopg.types.json.Jsonb(data),)
                )
    else:
        temp_file = DATA_FILE + ".tmp"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_file, DATA_FILE)


_connect_database()
db = load_data()

def is_owner_or_os(ctx_or_interaction):
    author = getattr(ctx_or_interaction, "author", None) or getattr(ctx_or_interaction, "user", None)
    guild = ctx_or_interaction.guild
    if not author:
        return False
    if author.id in db.get("owners", []):
        return True
    if guild and author.id == guild.owner_id:
        return True
    guild_id = str(guild.id) if guild else ""
    if guild_id in db["extraowner"] and author.id == db["extraowner"][guild_id]:
        return True
    return False


def can_moderate_target(ctx, member):
    """Enforce both invoker and bot hierarchy before moderation actions."""
    if member.id == ctx.guild.owner_id:
        return False, "The server owner cannot be moderated by the bot."
    if ctx.author.id != ctx.guild.owner_id and not is_owner_or_os(ctx) and member.top_role >= ctx.author.top_role:
        return False, "You cannot moderate a member with an equal or higher role."
    if not ctx.guild.me or member.top_role >= ctx.guild.me.top_role:
        return False, "My highest role must be above the target member's highest role."
    return True, None

# Sync Slash Commands when bot is ready
@bot.event
async def on_ready():
    logging.info("Logged in as %s (ID: %s)", bot.user, bot.user.id if bot.user else "unknown")
    await bot.change_presence(
        activity=discord.Activity(type=discord.ActivityType.watching, name=f"{len(bot.guilds)} servers | :help"),
        status=discord.Status.online,
    )

# ----------------- Prefix-less Command for Owner & Auto-Responder -----------------
@bot.event
async def on_message(message):
    if message.author.bot:
        return

    # Owner Prefix-less execution
    if message.author.id in db.get("owners", []):
        content = message.content.strip()
        if content and not content.startswith(':'):
            first_word = content.split(maxsplit=1)[0].lower()
            cmd = bot.get_command(first_word)
            if cmd:
                message.content = f":{content}"

    # Auto-Responder & Auto-React
    if message.guild:
        g_id = str(message.guild.id)
        content_lower = message.content.lower()
        if g_id in db["autoresponder"]:
            for trigger, response in db["autoresponder"][g_id].items():
                if trigger.lower() in content_lower:
                    await message.channel.send(response, allowed_mentions=discord.AllowedMentions.none())
                    break
        if g_id in db["autoreact"]:
            for trigger, emoji in db["autoreact"][g_id].items():
                if trigger.lower() in content_lower:
                    try:
                        await message.add_reaction(emoji)
                    except (discord.Forbidden, discord.HTTPException):
                        logging.debug("Auto-react failed in channel %s", message.channel.id)

    await bot.process_commands(message)

# ----------------- Snipe Event (Advanced Tracker) -----------------
@bot.event
async def on_message_delete(message):
    if message.guild and not message.author.bot:
        g_id = str(message.guild.id)
        if g_id not in db["snipes"]:
            db["snipes"][g_id] = []
        
        db["snipes"][g_id].insert(0, {
            "author": str(message.author),
            "author_id": message.author.id,
            "content": (message.content or "No text content")[:2000],
            "channel": message.channel.name,
            "time": discord.utils.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
        })
        db["snipes"][g_id] = db["snipes"][g_id][:5]
        save_data(db)

# ----------------- Auto-Role Events -----------------
@bot.event
async def on_member_join(member):
    g_id = str(member.guild.id)
    role_id = db["autorole_bot"].get(g_id) if member.bot else db["autorole_user"].get(g_id)
    if not role_id:
        return
    role = member.guild.get_role(role_id)
    me = member.guild.me
    if role is None or me is None or not me.guild_permissions.manage_roles or role >= me.top_role:
        logging.warning("Auto-role skipped in guild %s: role missing or hierarchy/permission invalid", member.guild.id)
        return
    try:
        await member.add_roles(role, reason="Configured automatic role")
    except (discord.Forbidden, discord.HTTPException) as exc:
        logging.warning("Auto-role failed in guild %s for member %s: %s", member.guild.id, member.id, exc)

# ----------------- Pagination View for Snipe -----------------
class SnipePagination(discord.ui.View):
    def __init__(self, snipes, owner_id):
        super().__init__(timeout=60)
        self.snipes = snipes
        self.owner_id = owner_id
        self.current_page = 0

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Only the person who opened this panel can use it.", ephemeral=True)
            return False
        return True

    def create_embed(self):
        item = self.snipes[self.current_page]
        embed = discord.Embed(title="🔍 Recently Deleted Messages (Snipe)", color=discord.Color.red())
        embed.add_field(name="Author", value=item['author'], inline=False)
        embed.add_field(name="Channel", value=f"#{item['channel']}"[:1024], inline=False)
        embed.add_field(name="Message", value=discord.utils.escape_mentions(item['content'][:1024] or "No text content"), inline=False)
        embed.set_footer(text=f"Page {self.current_page + 1}/{len(self.snipes)} | Deleted at: {item['time']}")
        return embed

    @discord.ui.button(label="◀ Prev", style=discord.ButtonStyle.primary)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message("You are on the first page.", ephemeral=True)

    @discord.ui.button(label="Next ▶", style=discord.ButtonStyle.primary)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.current_page < len(self.snipes) - 1:
            self.current_page += 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message("You are on the last page.", ephemeral=True)

# ----------------- Olympus Style Interactive Whitelist Panel View -----------------
class WhitelistSelectView(discord.ui.View):
    def __init__(self, target_member, guild_id):
        super().__init__(timeout=120)
        self.target_member = target_member
        self.guild_id = str(guild_id)
        
        if self.guild_id not in db["wl"]:
            db["wl"][self.guild_id] = {}
        if str(self.target_member.id) not in db["wl"][self.guild_id] or not isinstance(db["wl"][self.guild_id][str(self.target_member.id)], dict):
            db["wl"][self.guild_id][str(self.target_member.id)] = {
                "Ban": False, "Kick": False, "Channel Create": False, 
                "Channel Delete": False, "Channel Update": False,
                "Role Create": False, "Role Delete": False, "Role Update": False
            }
        for key in ("Ban", "Kick", "Channel Create", "Channel Delete", "Channel Update", "Role Create", "Role Delete", "Role Update"):
            db["wl"][self.guild_id][str(self.target_member.id)].setdefault(key, False)
        save_data(db)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not is_owner_or_os(interaction) and interaction.user.id != self.target_member.id:
            await interaction.response.send_message("Only an authorized owner can change this whitelist.", ephemeral=True)
            return False
        if not is_owner_or_os(interaction):
            await interaction.response.send_message("Only the server owner or Extra Owner can change this whitelist.", ephemeral=True)
            return False
        return True

    def create_embed(self, ctx_author):
        user_perms = db["wl"][self.guild_id][str(self.target_member.id)]
        embed = discord.Embed(title=f"🛡️ Anti-Nuke Whitelist Panel", color=discord.Color.red())
        
        status_text = ""
        for event, allowed in user_perms.items():
            icon = "✅" if allowed else "❌"
            status_text += f"{icon} **:{event}**\n"
            
        embed.description = status_text
        embed.set_footer(text=f"Author: {ctx_author} | Target: {self.target_member}")
        return embed

    @discord.ui.select(
        placeholder="Choose an event to toggle...",
        options=[
            discord.SelectOption(label="Ban", description="Toggle Ban whitelist", emoji="🔨"),
            discord.SelectOption(label="Kick", description="Toggle Kick whitelist", emoji="👢"),
            discord.SelectOption(label="Channel Create", description="Toggle Channel Create whitelist", emoji="📁"),
            discord.SelectOption(label="Channel Delete", description="Toggle Channel Delete whitelist", emoji="🗑️"),
            discord.SelectOption(label="Channel Update", description="Toggle Channel Update whitelist", emoji="🛠️"),
            discord.SelectOption(label="Role Create", description="Toggle Role Create whitelist", emoji="👑"),
            discord.SelectOption(label="Role Delete", description="Toggle Role Delete whitelist", emoji="❌"),
            discord.SelectOption(label="Role Update", description="Toggle Role Update whitelist", emoji="⚙️"),
        ]
    )
    async def select_callback(self, interaction: discord.Interaction, select: discord.ui.Select):
        event = select.values[0]
        current_status = db["wl"][self.guild_id][str(self.target_member.id)][event]
        db["wl"][self.guild_id][str(self.target_member.id)][event] = not current_status
        save_data(db)
        
        await interaction.response.edit_message(embed=self.create_embed(interaction.user), view=self)

# ----------------- Anti-Nuke Detection -----------------
# Detection is intentionally alert-only: it never bans users or edits roles/channels automatically.
from collections import defaultdict, deque

_antinuke_events = defaultdict(deque)

async def _record_security_action(guild: discord.Guild, action_key: str, audit_action: discord.AuditLogAction, target_id: int | None = None):
    config = db.get("antinuke", {}).get(str(guild.id), {})
    if not config.get("enabled"):
        return
    if not guild.me or not guild.me.guild_permissions.view_audit_log:
        return
    await asyncio.sleep(1.2)  # allow Discord's audit log to populate
    try:
        async for entry in guild.audit_logs(limit=8, action=audit_action):
            if (discord.utils.utcnow() - entry.created_at).total_seconds() > 12:
                continue
            if target_id is not None and getattr(entry.target, "id", None) != target_id:
                continue
            executor = entry.user
            if executor is None or (bot.user and executor.id == bot.user.id):
                return
            g_id, executor_id = str(guild.id), str(executor.id)
            allowed = db.get("wl", {}).get(g_id, {}).get(executor_id, {})
            if allowed.get(action_key, False) or executor.id == guild.owner_id or executor.id in db.get("owners", []):
                return
            now = discord.utils.utcnow().timestamp()
            key = (guild.id, executor.id, action_key)
            events = _antinuke_events[key]
            window = int(config.get("window_seconds", 10))
            while events and now - events[0] > window:
                events.popleft()
            events.append(now)
            threshold = int(config.get("threshold", 3))
            if len(events) >= threshold:
                events.clear()
                channel = guild.get_channel(config.get("log_channel"))
                if channel is None:
                    logging.warning("Anti-Nuke log channel is missing in guild %s; run :antinuke enable to recreate it", guild.id)
                    return
                if channel:
                    embed = discord.Embed(title="🚨 Anti-Nuke Activity Detected", color=discord.Color.red(), timestamp=discord.utils.utcnow())
                    embed.add_field(name="Executor", value=f"{executor.mention} (`{executor.id}`)", inline=False)
                    embed.add_field(name="Action", value=action_key, inline=True)
                    embed.add_field(name="Rate", value=f"{threshold}+ actions in {window}s", inline=True)
                    embed.set_footer(text="Detection only — review audit logs and take action manually.")
                    await channel.send(embed=embed)
            return
    except (discord.Forbidden, discord.HTTPException) as exc:
        logging.warning("Anti-Nuke audit-log lookup failed in guild %s: %s", guild.id, exc)

@bot.event
async def on_guild_channel_create(channel):
    await _record_security_action(channel.guild, "Channel Create", discord.AuditLogAction.channel_create, channel.id)

@bot.event
async def on_guild_channel_delete(channel):
    await _record_security_action(channel.guild, "Channel Delete", discord.AuditLogAction.channel_delete, channel.id)

@bot.event
async def on_guild_role_create(role):
    await _record_security_action(role.guild, "Role Create", discord.AuditLogAction.role_create, role.id)

@bot.event
async def on_guild_role_delete(role):
    await _record_security_action(role.guild, "Role Delete", discord.AuditLogAction.role_delete, role.id)

@bot.event
async def on_guild_role_update(before, after):
    await _record_security_action(after.guild, "Role Update", discord.AuditLogAction.role_update, after.id)

@bot.event
async def on_guild_channel_update(before, after):
    await _record_security_action(after.guild, "Channel Update", discord.AuditLogAction.channel_update, after.id)

@bot.event
async def on_member_ban(guild, user):
    await _record_security_action(guild, "Ban", discord.AuditLogAction.ban, user.id)

@bot.event
async def on_member_remove(member):
    # A member leaving and a kick both fire this event; audit-log correlation distinguishes a kick.
    await _record_security_action(member.guild, "Kick", discord.AuditLogAction.kick, member.id)

# ----------------- Commands Definitions -----------------

@bot.command()
@commands.guild_only()
async def autobotroleadd(ctx, role: discord.Role):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.administrator):
        return await ctx.send("❌ You don't have permission.")
    if role.is_default() or role.managed:
        return await ctx.send("❌ Choose a normal assignable role, not @everyone or an integration-managed role.")
    if role >= ctx.guild.me.top_role:
        return await ctx.send("❌ Place my highest role above the auto-role first.")
    db["autorole_bot"][str(ctx.guild.id)] = role.id
    save_data(db)
    await ctx.send(f"✅ Bot Auto-Role set to: **{role.name}**")

@bot.command()
@commands.guild_only()
async def autoroleadd(ctx, role: discord.Role):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.administrator):
        return await ctx.send("❌ You don't have permission.")
    if role.is_default() or role.managed:
        return await ctx.send("❌ Choose a normal assignable role, not @everyone or an integration-managed role.")
    if role >= ctx.guild.me.top_role:
        return await ctx.send("❌ Place my highest role above the auto-role first.")
    db["autorole_user"][str(ctx.guild.id)] = role.id
    save_data(db)
    await ctx.send(f"✅ Member Auto-Role set to: **{role.name}**")

@bot.command()
@commands.guild_only()
async def antinuke(ctx, option: str):
    """Configure anti-nuke detection and audit-log alerts."""
    if not is_owner_or_os(ctx):
        return await ctx.send("❌ Only the server owner, configured bot owner, or Extra Owner can manage Anti-Nuke.")
    g_id = str(ctx.guild.id)
    option = option.lower()
    if option == "enable":
        if not ctx.guild.me.guild_permissions.view_audit_log:
            return await ctx.send("❌ Give me the **View Audit Log** permission before enabling Anti-Nuke.")
        existing = db["antinuke"].get(g_id, {})
        channel = ctx.guild.get_channel(existing.get("log_channel")) if existing else None
        if channel is None:
            channel = await ctx.guild.create_text_channel("antinuke-logs", reason="Anti-Nuke security log setup")
        db["antinuke"][g_id] = {"enabled": True, "log_channel": channel.id, "threshold": 3, "window_seconds": 10}
        save_data(db)
        await ctx.send(f"🛡️ Anti-Nuke detection enabled. Security alerts: {channel.mention}. Threshold: 3 actions in 10 seconds.")
    elif option == "disable":
        if g_id not in db["antinuke"]:
            return await ctx.send("ℹ️ Anti-Nuke detection is already disabled.")
        db["antinuke"].pop(g_id, None)
        save_data(db)
        await ctx.send("⚠️ Anti-Nuke detection disabled.")
    elif option == "config":
        config = db["antinuke"].get(g_id)
        if not config or not config.get("enabled"):
            return await ctx.send("ℹ️ Anti-Nuke detection is disabled.")
        channel = ctx.guild.get_channel(config.get("log_channel"))
        await ctx.send(f"🛡️ **Anti-Nuke Detection:** Enabled\n**Log channel:** {channel.mention if channel else 'Missing — run :antinuke enable'}\n**Threshold:** {config.get('threshold', 3)} actions / {config.get('window_seconds', 10)} seconds\n**Mode:** Detect and alert; no automatic bans or destructive changes.")
    else:
        await ctx.send("Usage: `:antinuke enable`, `:antinuke disable`, or `:antinuke config`.")

@bot.command()
async def dmall(ctx, *, message: str):
    await ctx.send("❌ Bulk DM is disabled to prevent unsolicited mass messaging. Use an announcement channel instead.")

@bot.command()
async def dm(ctx, member: discord.Member, *, message: str):
    if ctx.author.id not in db["owners"]:
        return await ctx.send("❌ Only Bot Owner can use this command.")
    if len(message) > 1800:
        return await ctx.send("❌ Message is too long (maximum 1,800 characters).")
    try:
        await member.send(f"📩 **Message from Owner:** {discord.utils.escape_mentions(message)}")
        await ctx.send(f"✅ Message sent to **{member.name}**")
    except discord.Forbidden:
        await ctx.send(f"❌ DMs are closed for **{member.name}**.")
    except discord.HTTPException:
        logging.exception("Owner DM failed for user %s", member.id)
        await ctx.send("❌ Discord could not deliver that DM. Try again later.")

@bot.command(aliases=['h'])
async def help(ctx):
    embed = discord.Embed(
        title="🤖 All-Rounder Bot — Help",
        description="Prefix commands: `:` or `/`  •  Example: `:ping`",
        color=discord.Color.blurple(),
    )
    embed.add_field(name="🛡️ Security", value="`:antinuke enable/disable/config`\n`:wl @member` • `:unwl @member`", inline=False)
    embed.add_field(name="👮 Moderation", value="`:ban` • `:unban` • `:kick` • `:mute` • `:unmute` • `:nick`\n`:warn` • `:warnremove` • `:strike` • `:strikeremove` • `:purge`", inline=False)
    embed.add_field(name="🎭 Roles & Staff", value="`:autoroleadd` • `:autobotroleadd` • `:roleadd` • `:roleremove`\n`:extraowner set/view/remove`", inline=False)
    embed.add_field(name="⚙️ Automation & Tools", value="`:autoresponder add/delete/list` • `:autoreact add/delete/list`\n`:emojiadd` • `:emojidelete` • `:snipe` • `:say` • `:ping`", inline=False)
    embed.add_field(name="📨 Owner tools", value="`:dm @member message`\n`dmall` is disabled to prevent unsolicited bulk DMs.", inline=False)
    embed.set_footer(text="Use command arguments after the command name. Owner-only settings are restricted.")
    await ctx.send(embed=embed)

@bot.command()
@commands.guild_only()
async def roleadd(ctx, member: discord.Member, role: discord.Role):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_roles):
        return await ctx.send("❌ You need Manage Roles permission.")
    if role.is_default() or role.managed:
        return await ctx.send("❌ That role cannot be assigned manually.")
    if role >= ctx.guild.me.top_role or member.top_role >= ctx.guild.me.top_role:
        return await ctx.send("❌ I cannot manage that role/member because of role hierarchy.")
    if ctx.author.id != ctx.guild.owner_id and not is_owner_or_os(ctx):
        if member.id == ctx.author.id or member.top_role >= ctx.author.top_role:
            return await ctx.send("❌ You cannot manage yourself or a member with an equal/higher role.")
        if role >= ctx.author.top_role:
            return await ctx.send("❌ You cannot manage a role equal to or above your highest role.")
    await member.add_roles(role)
    await ctx.send(f"✅ Role **{role.name}** added to **{member.name}**")

@bot.command()
@commands.guild_only()
async def roleremove(ctx, member: discord.Member, role: discord.Role):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_roles):
        return await ctx.send("❌ You need Manage Roles permission.")
    if role.is_default() or role.managed:
        return await ctx.send("❌ That role cannot be assigned manually.")
    if role >= ctx.guild.me.top_role or member.top_role >= ctx.guild.me.top_role:
        return await ctx.send("❌ I cannot manage that role/member because of role hierarchy.")
    if ctx.author.id != ctx.guild.owner_id and not is_owner_or_os(ctx):
        if member.id == ctx.author.id or member.top_role >= ctx.author.top_role:
            return await ctx.send("❌ You cannot manage yourself or a member with an equal/higher role.")
        if role >= ctx.author.top_role:
            return await ctx.send("❌ You cannot manage a role equal to or above your highest role.")
    await member.remove_roles(role)
    await ctx.send(f"✅ Role **{role.name}** removed from **{member.name}**")

@bot.command()
@commands.guild_only()
async def ban(ctx, member: discord.Member, *, reason="No reason provided"):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.ban_members):
        return await ctx.send("❌ You need Ban Members permission.")
    allowed, error = can_moderate_target(ctx, member)
    if not allowed:
        return await ctx.send(f"❌ {error}")
    await member.ban(reason=reason)
    await ctx.send(f"🔨 **{discord.utils.escape_markdown(member.name)}** has been banned.")

@bot.command()
@commands.guild_only()
async def unban(ctx, user_id: int):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.ban_members):
        return await ctx.send("❌ You need Ban Members permission.")
    try:
        user = await bot.fetch_user(user_id)
        await ctx.guild.unban(user)
    except discord.NotFound:
        return await ctx.send("❌ That user is not banned in this server.")
    await ctx.send(f"✅ **{discord.utils.escape_markdown(user.name)}** has been unbanned.")

@bot.command()
@commands.guild_only()
async def kick(ctx, member: discord.Member, *, reason="No reason provided"):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.kick_members):
        return await ctx.send("❌ You need Kick Members permission.")
    allowed, error = can_moderate_target(ctx, member)
    if not allowed:
        return await ctx.send(f"❌ {error}")
    await member.kick(reason=reason)
    await ctx.send(f"👢 **{discord.utils.escape_markdown(member.name)}** has been kicked.")

@bot.command()
@commands.guild_only()
async def mute(ctx, member: discord.Member, time_in_minutes: int, *, reason="No reason provided"):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.moderate_members):
        return await ctx.send("❌ You need Timeout Members permission.")
    if not 1 <= time_in_minutes <= 40320:
        return await ctx.send("❌ Mute duration must be between 1 and 40,320 minutes (28 days).")
    allowed, error = can_moderate_target(ctx, member)
    if not allowed:
        return await ctx.send(f"❌ {error}")
    duration = discord.utils.utcnow() + datetime.timedelta(minutes=time_in_minutes)
    await member.timeout(duration, reason=reason)
    await ctx.send(f"🔇 **{discord.utils.escape_markdown(member.name)}** timed out for {time_in_minutes} minutes.")

@bot.command()
@commands.guild_only()
async def unmute(ctx, member: discord.Member):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.moderate_members):
        return await ctx.send("❌ You need Timeout Members permission.")
    allowed, error = can_moderate_target(ctx, member)
    if not allowed:
        return await ctx.send(f"❌ {error}")
    await member.timeout(None, reason=f"Timeout removed by {ctx.author}")
    await ctx.send(f"🔊 **{discord.utils.escape_markdown(member.name)}** has been unmuted.")

@bot.command()
@commands.guild_only()
async def nick(ctx, member: discord.Member, *, nickname: str):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_nicknames):
        return await ctx.send("❌ You need Manage Nicknames permission.")
    allowed, error = can_moderate_target(ctx, member)
    if not allowed:
        return await ctx.send(f"❌ {error}")
    if len(nickname) > 32:
        return await ctx.send("❌ Nickname must be 32 characters or fewer.")
    await member.edit(nick=nickname, reason=f"Nickname changed by {ctx.author}")
    await ctx.send(f"✅ Nickname changed for **{discord.utils.escape_markdown(member.name)}**.")

@bot.command()
@commands.guild_only()
async def warn(ctx, member: discord.Member, *, reason="No reason provided"):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_messages):
        return await ctx.send("❌ You need Manage Messages permission.")
    allowed, error = can_moderate_target(ctx, member)
    if not allowed:
        return await ctx.send(f"❌ {error}")
    g_id, u_id = str(ctx.guild.id), str(member.id)
    db["warns"].setdefault(g_id, {}).setdefault(u_id, []).append({"reason": reason, "by": ctx.author.id, "at": discord.utils.utcnow().isoformat()})
    save_data(db)
    try:
        await member.send(f"⚠️ You have been warned in **{ctx.guild.name}**. Reason: {reason}")
    except discord.Forbidden:
        pass
    await ctx.send(f"⚠️ Warned **{member.name}**. Total warnings: {len(db['warns'][g_id][u_id])}.")

@bot.command()
@commands.guild_only()
async def warnremove(ctx, member: discord.Member):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.administrator):
        return await ctx.send("❌ You don't have permission.")
    g_id, u_id = str(ctx.guild.id), str(member.id)
    warnings = db["warns"].get(g_id, {}).get(u_id, [])
    if warnings:
        warnings.pop()
        if not warnings:
            db["warns"].get(g_id, {}).pop(u_id, None)
        save_data(db)
    await ctx.send(f"✅ Removed one warning for **{member.name}**. Remaining: {len(warnings)}.")

@bot.command()
@commands.guild_only()
async def strike(ctx, member: discord.Member, *, reason="No reason provided"):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_messages):
        return await ctx.send("❌ You need Manage Messages permission.")
    allowed, error = can_moderate_target(ctx, member)
    if not allowed:
        return await ctx.send(f"❌ {error}")
    g_id, u_id = str(ctx.guild.id), str(member.id)
    db["strikes"].setdefault(g_id, {}).setdefault(u_id, []).append({"reason": reason, "by": ctx.author.id, "at": discord.utils.utcnow().isoformat()})
    save_data(db)
    try:
        await member.send(f"🚨 You received a strike in **{ctx.guild.name}**. Reason: {reason}")
    except discord.Forbidden:
        pass
    await ctx.send(f"🚨 Strike given to **{member.name}**. Total strikes: {len(db['strikes'][g_id][u_id])}.")

@bot.command()
@commands.guild_only()
async def strikeremove(ctx, member: discord.Member):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.administrator):
        return await ctx.send("❌ You don't have permission.")
    g_id, u_id = str(ctx.guild.id), str(member.id)
    strikes = db["strikes"].get(g_id, {}).get(u_id, [])
    if strikes:
        strikes.pop()
        if not strikes:
            db["strikes"].get(g_id, {}).pop(u_id, None)
        save_data(db)
    await ctx.send(f"✅ Removed one strike for **{member.name}**. Remaining: {len(strikes)}.")

@bot.command()
@commands.guild_only()
@commands.cooldown(3, 10, commands.BucketType.guild)
@commands.has_guild_permissions(manage_guild=True)
async def autoresponder(ctx, action: str, trigger: str = None, *, response: str = None):
    g_id = str(ctx.guild.id)
    if g_id not in db["autoresponder"]:
        db["autoresponder"][g_id] = {}
    action = action.lower()
    if action == "add" and trigger and response:
        if not trigger.strip() or len(trigger) > 80 or len(response) > 1500:
            return await ctx.send("❌ Trigger must be ≤80 characters and response ≤1,500 characters.")
        db["autoresponder"][g_id][trigger] = response
        save_data(db)
        await ctx.send(f"✅ Auto-Responder added for `{trigger}`")
    elif action == "delete" and trigger:
        if trigger in db["autoresponder"][g_id]:
            del db["autoresponder"][g_id][trigger]
            save_data(db)
            await ctx.send(f"🗑️ Deleted Auto-Responder for `{trigger}`")
    elif action == "list":
        triggers = list(db["autoresponder"][g_id].keys())
        await ctx.send(f"📋 **Auto-Responders:** {', '.join(triggers) if triggers else 'None'}")

@bot.command()
@commands.guild_only()
@commands.cooldown(3, 10, commands.BucketType.guild)
@commands.has_guild_permissions(manage_guild=True)
async def autoreact(ctx, action: str, trigger: str = None, emoji: str = None):
    g_id = str(ctx.guild.id)
    if g_id not in db["autoreact"]:
        db["autoreact"][g_id] = {}
    action = action.lower()
    if action == "add" and trigger and emoji:
        if not trigger.strip() or len(trigger) > 80 or len(emoji) > 100:
            return await ctx.send("❌ Trigger must be ≤80 characters and emoji input ≤100 characters.")
        db["autoreact"][g_id][trigger] = emoji
        save_data(db)
        await ctx.send(f"✅ Auto-React added for `{trigger}`")
    elif action == "delete" and trigger:
        if trigger in db["autoreact"][g_id]:
            del db["autoreact"][g_id][trigger]
            save_data(db)
            await ctx.send(f"🗑️ Deleted Auto-React for `{trigger}`")
    elif action == "list":
        triggers = list(db["autoreact"][g_id].keys())
        await ctx.send(f"📋 **Auto-Reacts:** {', '.join(triggers) if triggers else 'None'}")

@bot.command()
@commands.guild_only()
async def emojiadd(ctx, url: str, name: str):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_emojis_and_stickers):
        return await ctx.send("❌ You need Manage Emojis and Stickers permission.")
    from urllib.parse import urlparse
    import aiohttp
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return await ctx.send("❌ Use a valid HTTPS image URL.")
    if not re.fullmatch(r"[A-Za-z0-9_]{2,32}", name):
        return await ctx.send("❌ Emoji name must be 2–32 letters, numbers, or underscores.")
    timeout = aiohttp.ClientTimeout(total=12)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, allow_redirects=False) as resp:
                if resp.status != 200 or not resp.headers.get("Content-Type", "").startswith("image/"):
                    return await ctx.send("❌ URL must return an image directly over HTTPS.")
                if int(resp.headers.get("Content-Length", "0") or 0) > 256 * 1024:
                    return await ctx.send("❌ Image must be 256 KB or smaller.")
                data = await resp.content.read(256 * 1024 + 1)
                if len(data) > 256 * 1024:
                    return await ctx.send("❌ Image must be 256 KB or smaller.")
        emoji = await ctx.guild.create_custom_emoji(name=name, image=data, reason=f"Added by {ctx.author}")
        await ctx.send(f"✅ Added emoji: {emoji}")
    except (aiohttp.ClientError, asyncio.TimeoutError, discord.Forbidden, discord.HTTPException) as exc:
        logging.warning("Emoji upload failed: %s", exc)
        await ctx.send("❌ Could not download or upload that image. Check the URL and bot permissions.")

@bot.command()
@commands.guild_only()
async def emojidelete(ctx, emoji: discord.Emoji):
    if not (is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_emojis_and_stickers):
        return await ctx.send("❌ You need Manage Emojis and Stickers permission.")
    if emoji.guild.id != ctx.guild.id:
        return await ctx.send("❌ That emoji does not belong to this server.")
    await emoji.delete(reason=f"Deleted by {ctx.author}")
    await ctx.send("🗑️ Emoji deleted.")

@bot.command()
@commands.guild_only()
async def purge(ctx, amount: str):
    if is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_messages:
        try:
            count = int(amount)
        except ValueError:
            return await ctx.send("❌ Amount must be a number between 1 and 1,000.")
        if not 1 <= count <= 1000:
            return await ctx.send("❌ Choose an amount between 1 and 1,000.")
        deleted = await ctx.channel.purge(limit=count + 1)
        await ctx.send(f"🧹 Deleted {max(0, len(deleted) - 1)} messages.", delete_after=3)

# Olympus Style Interactive Whitelist Command
@bot.command()
@commands.guild_only()
async def wl(ctx, member: discord.Member):
    if not is_owner_or_os(ctx):
        return await ctx.send("❌ Only Owner or Extra Owner can manage Whitelist.")
    
    view = WhitelistSelectView(member, ctx.guild.id)
    await ctx.send(embed=view.create_embed(ctx.author), view=view)

@bot.command()
@commands.guild_only()
async def unwl(ctx, member: discord.Member):
    if not is_owner_or_os(ctx):
        return await ctx.send("❌ Only Owner or Extra Owner can Un-Whitelist.")
    g_id = str(ctx.guild.id)
    if g_id in db["wl"] and str(member.id) in db["wl"][g_id]:
        del db["wl"][g_id][str(member.id)]
        save_data(db)
    embed = discord.Embed(color=discord.Color.green())
    embed.description = f"✔️ **Success**\n{member.mention} is Unwhitelisted From All Events"
    embed.set_footer(text=f"Author: {ctx.author} | Target: {member}")
    await ctx.send(embed=embed)

@bot.command()
@commands.guild_only()
async def extraowner(ctx, action: str, member: discord.Member = None):
    if ctx.author.id != ctx.guild.owner_id and ctx.author.id not in db["owners"]:
        return await ctx.send("❌ Only Server Owner can manage Extra Owner.")
    g_id = str(ctx.guild.id)
    if action == "set" and member:
        if member.bot or member.id == ctx.guild.owner_id:
            return await ctx.send("❌ Choose a human member other than the server owner.")
        db["extraowner"][g_id] = member.id
        save_data(db)
        await ctx.send(f"👑 **{member.name}** is now set as Extra Owner.")
    elif action == "view":
        eo_id = db["extraowner"].get(g_id)
        if eo_id:
            try:
                user = await bot.fetch_user(eo_id)
                await ctx.send(f"👑 Extra Owner is: **{discord.utils.escape_markdown(user.name)}**")
            except discord.NotFound:
                await ctx.send(f"ℹ️ Saved Extra Owner ID: `{eo_id}` (account unavailable).")
        else:
            await ctx.send("ℹ️ No Extra Owner set.")
    elif action == "remove":
        if g_id in db["extraowner"]:
            del db["extraowner"][g_id]
            save_data(db)
            await ctx.send("🗑️ Extra Owner removed.")

@bot.command()
@commands.guild_only()
async def say(ctx, *, message: str):
    if is_owner_or_os(ctx) or ctx.author.guild_permissions.manage_messages:
        await ctx.message.delete()
        await ctx.send(discord.utils.escape_mentions(message), allowed_mentions=discord.AllowedMentions.none())

# Advanced Snipe Command with Pagination Buttons
@bot.command()
@commands.guild_only()
async def snipe(ctx):
    g_id = str(ctx.guild.id)
    if g_id in db["snipes"] and db["snipes"][g_id]:
        view = SnipePagination(list(db["snipes"][g_id]), ctx.author.id)
        await ctx.send(embed=view.create_embed(), view=view)
    else:
        await ctx.send("❌ No recently deleted messages found.")

@bot.command()
async def ping(ctx):
    await ctx.send(f"🏓 **Pong!** Latency: `{round(bot.latency * 1000)}ms`")

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return
    if isinstance(error, commands.MissingRequiredArgument):
        return await ctx.send(f"❌ Missing argument: `{error.param.name}`. Use `:help` for command usage.")
    if isinstance(error, commands.BadArgument):
        return await ctx.send("❌ Invalid argument. Check the user, role, ID, or number and try again.")
    if isinstance(error, commands.MissingPermissions):
        return await ctx.send("❌ You don't have the required Discord permission.")
    if isinstance(error, commands.BotMissingPermissions):
        return await ctx.send("❌ I am missing a required permission. Check my role and channel permissions.")
    if isinstance(error, commands.NoPrivateMessage):
        return await ctx.send("❌ This command can only be used in a server.")
    if isinstance(error, commands.CommandOnCooldown):
        return await ctx.send(f"⏳ Try again in {error.retry_after:.1f} seconds.")
    logging.exception("Command failed", exc_info=error)
    await ctx.send("❌ Something went wrong while running that command. Check the bot logs.")

# ----------------- Run Bot -------------------
TOKEN = os.getenv("DISCORD_TOKEN")
if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing. Add it in Railway Variables.")
bot.run(TOKEN) 
