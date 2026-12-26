import asyncio
import json
import os
import random
import time
import logging
from datetime import timedelta
from collections import defaultdict, deque

import discord
from discord import app_commands
from discord.ext import commands

from dotenv import load_dotenv
import yt_dlp

try:
    import asyncpg
except ImportError:
    asyncpg = None

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")

OWNER_ID = 1499433080409161769
DEFAULT_PREFIX = ":"

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("AllRounder")

INTENTS = discord.Intents.all()

SECURITY_MODULES = (
    "antinuke",
    "antibetray",
    "antiraid",
    "antibot",
    "panicmode",
    "automod",
    "lockdown",
    "verification",
    "honeypot",
)

ALL_PERMISSIONS = [
    "administrator",
    "manage_guild",
    "manage_roles",
    "manage_channels",
    "ban_members",
    "kick_members",
    "moderate_members",
    "manage_messages",
    "mention_everyone",
    "manage_webhooks",
    "manage_emojis_and_stickers",
    "view_audit_log",
]

YTDL_OPTS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch",
}

FFMPEG_BEFORE = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
FFMPEG_OPTIONS = "-vn"


def is_owner(user):
    return user.id == OWNER_ID


def is_admin(member):
    return (
        is_owner(member)
        or (
            isinstance(member, discord.Member)
            and member.guild_permissions.administrator
        )
    )


def parse_duration(seconds):
    seconds = max(0, int(seconds))
    return str(timedelta(seconds=seconds))


def safe_text(text, limit=1800):
    return str(text)[:limit]


class AllRounderBot(commands.Bot):

    def __init__(self):
        super().__init__(
            command_prefix=self.get_prefix,
            intents=INTENTS,
            help_command=None,
            owner_id=OWNER_ID,
        )

        self.pool = None

        self.prefixes = {}
        self.security = defaultdict(dict)
        self.whitelists = defaultdict(dict)

        self.queues = defaultdict(deque)
        self.players = {}

        self.snipes = {}
        self.raid_joins = defaultdict(deque)
        self.action_history = defaultdict(deque)

        self.counting = defaultdict(dict)
        self.ticket_counter = defaultdict(int)

        self.giveaway_tasks = {}
        self.giveaway_data = {}

        self.ytdl = yt_dlp.YoutubeDL(YTDL_OPTS)

    async def get_prefix(self, message):
        if not message.guild:
            return DEFAULT_PREFIX

        return self.prefixes.get(
            message.guild.id,
            DEFAULT_PREFIX,
        )

    def get_security(self, guild_id):
        defaults = {
            module: False
            for module in SECURITY_MODULES
        }

        defaults.update({
            "log_channel_id": None,
            "honeypot_channel_id": None,
            "verified_role_id": None,
            "verify_channel_id": None,
            "raid_threshold": 6,
            "raid_window": 15,
            "antinuke_threshold": 3,
            "antinuke_window": 10,
            "lockdown_active": False,
        })

        state = self.security[guild_id]

        for key, value in defaults.items():
            state.setdefault(key, value)

        return state

    def get_counting(self, guild_id):
        return self.counting.setdefault(
            guild_id,
            {
                "channel_id": None,
                "current": 0,
                "last_user_id": None,
                "last_message_id": None,
                "prev_user_id": None,
                "prev_message_id": None,
            },
        )

    async def setup_hook(self):

        if DATABASE_URL and asyncpg:

            try:
                self.pool = await asyncpg.create_pool(
                    DATABASE_URL,
                    min_size=1,
                    max_size=5,
                )

                async with self.pool.acquire() as conn:

                    await conn.execute("""
                        CREATE TABLE IF NOT EXISTS bot_data (
                            guild_id BIGINT PRIMARY KEY,
                            data JSONB NOT NULL
                        )
                    """)

                    await conn.execute("""
                        CREATE TABLE IF NOT EXISTS giveaways (
                            message_id BIGINT PRIMARY KEY,
                            channel_id BIGINT NOT NULL,
                            guild_id BIGINT NOT NULL,
                            prize TEXT NOT NULL,
                            ends_at DOUBLE PRECISION NOT NULL,
                            ended BOOLEAN NOT NULL DEFAULT FALSE
                        )
                    """)

                    rows = await conn.fetch(
                        "SELECT guild_id, data FROM bot_data"
                    )

                    for row in rows:

                        data = row["data"]

                        if isinstance(data, str):
                            data = json.loads(data)

                        self.security[row["guild_id"]] = data.get(
                            "security", {}
                        )

                        self.prefixes[row["guild_id"]] = data.get(
                            "prefix", DEFAULT_PREFIX
                        )

                        self.whitelists[row["guild_id"]] = {
                            int(uid): set(perms)
                            for uid, perms in data.get(
                                "whitelist", {}
                            ).items()
                        }

                        self.counting[row["guild_id"]] = data.get(
                            "counting", {}
                        )

                log.info("Database connected.")

            except Exception:
                log.exception("Database unavailable.")
                self.pool = None

        self.add_view(VerifyView())
        self.add_view(TicketPanelView())

        await self.tree.sync()

        asyncio.create_task(self.giveaway_watcher())

    async def save_guild(self, guild_id):

        if not self.pool:
            return

        data = {
            "security": self.get_security(guild_id),
            "prefix": self.prefixes.get(
                guild_id, DEFAULT_PREFIX
            ),
            "whitelist": {
                str(uid): list(perms)
                for uid, perms in self.whitelists.get(
                    guild_id, {}
                ).items()
            },
            "counting": self.get_counting(guild_id),
        }

        async with self.pool.acquire() as conn:

            await conn.execute(
                """
                INSERT INTO bot_data (guild_id, data)
                VALUES ($1, $2::jsonb)
                ON CONFLICT (guild_id)
                DO UPDATE SET data = EXCLUDED.data
                """,
                guild_id,
                json.dumps(data),
            )

    async def get_log_channel(self, guild):

        sec = self.get_security(guild.id)

        channel_id = sec.get("log_channel_id")

        channel = guild.get_channel(channel_id) if channel_id else None

        if isinstance(channel, discord.TextChannel):
            return channel

        channel = discord.utils.get(
            guild.text_channels,
            name="allrounder-sec-logs",
        )

        if channel:
            sec["log_channel_id"] = channel.id
            await self.save_guild(guild.id)
            return channel

        try:

            overwrites = {
                guild.default_role:
                    discord.PermissionOverwrite(
                        view_channel=False
                    ),
                guild.me:
                    discord.PermissionOverwrite(
                        view_channel=True,
                        send_messages=True,
                    ),
            }

            channel = await guild.create_text_channel(
                "allrounder-sec-logs",
                overwrites=overwrites,
            )

            sec["log_channel_id"] = channel.id

            await self.save_guild(guild.id)

            return channel

        except discord.Forbidden:
            return None

    async def security_log(self, guild, message):

        channel = await self.get_log_channel(guild)

        if channel:

            try:
                await channel.send(
                    safe_text(message)
                )

            except discord.HTTPException:
                pass

    async def set_module(self, guild, module, enabled):

        sec = self.get_security(guild.id)

        sec[module] = enabled

        await self.save_guild(guild.id)

        extra = ""

        if module == "lockdown":

            changed = await apply_lockdown(
                guild,
                enabled,
            )

            sec["lockdown_active"] = enabled

            extra = f" | Channels changed: {changed}"

        await self.security_log(
            guild,
            f"Security module `{module}` "
            f"{'ENABLED' if enabled else 'DISABLED'}"
            f"{extra}",
        )

        return (
            f"`{module}` is "
            f"{'ON' if enabled else 'OFF'}"
            f"{extra}"
        )

    async def giveaway_watcher(self):

        await self.wait_until_ready()

        while not self.is_closed():

            if self.pool:

                try:

                    async with self.pool.acquire() as conn:

                        rows = await conn.fetch(
                            """
                            SELECT *
                            FROM giveaways
                            WHERE ended = FALSE
                            AND ends_at <= $1
                            """,
                            time.time(),
                        )

                        for row in rows:

                            guild = self.get_guild(
                                row["guild_id"]
                            )

                            channel = (
                                guild.get_channel(row["channel_id"])
                                if guild else None
                            )

                            if isinstance(
                                channel,
                                discord.TextChannel,
                            ):

                                try:

                                    message = await channel.fetch_message(
                                        row["message_id"]
                                    )

                                    users = []

                                    if message.reactions:

                                        async for user in (
                                            message.reactions[0].users()
                                        ):

                                            if not user.bot:
                                                users.append(user)

                                    if users:

                                        winner = random.choice(users)

                                        await message.edit(
                                            content=(
                                                f"GIVEAWAY ENDED: "
                                                f"{row['prize']} | "
                                                f"Winner: {winner.mention}"
                                            )
                                        )

                                        await channel.send(
                                            f"Winner: {winner.mention}"
                                        )

                                    else:

                                        await message.edit(
                                            content=(
                                                f"GIVEAWAY ENDED: "
                                                f"{row['prize']} | "
                                                f"No entries"
                                            )
                                        )

                                except Exception:
                                    log.exception(
                                        "Giveaway ending failed"
                                    )

                            await conn.execute(
                                """
                                UPDATE giveaways
                                SET ended = TRUE
                                WHERE message_id = $1
                                """,
                                row["message_id"],
                            )

                except Exception:
                    log.exception("Giveaway watcher error")

            await asyncio.sleep(10)

    async def on_ready(self):

        await self.change_presence(
            status=discord.Status.online,
            activity=discord.Game(
                name=f"{DEFAULT_PREFIX}h | AllRounder"
            ),
        )

        log.info("Logged in as %s", self.user)


bot = AllRounderBot()


def whitelisted(guild_id, user_id, permission):

    if user_id == OWNER_ID:
        return True

    perms = bot.whitelists.get(
        guild_id, {}
    ).get(user_id, set())

    return (
        "administrator" in perms
        or permission in perms
    )


async def apply_lockdown(guild, enabled):

    changed = 0

    for channel in guild.text_channels:

        if channel.name == "allrounder-sec-logs":
            continue

        overwrite = channel.overwrites_for(
            guild.default_role
        )

        if enabled:

            if overwrite.send_messages is not False:

                overwrite.send_messages = False

                try:

                    await channel.set_permissions(
                        guild.default_role,
                        overwrite=overwrite,
                        reason="AllRounder Lockdown",
                    )

                    changed += 1

                except discord.Forbidden:
                    pass

        else:

            # Remove only the lockdown restriction.
            # Do not overwrite other channel permissions.
            if overwrite.send_messages is False:

                overwrite.send_messages = None

                try:

                    await channel.set_permissions(
                        guild.default_role,
                        overwrite=overwrite,
                        reason="AllRounder Lockdown disabled",
                    )

                    changed += 1

                except discord.Forbidden:
                    pass

    return changed


async def fetch_track(query):

    loop = asyncio.get_running_loop()

    def extract():

        info = bot.ytdl.extract_info(
            query,
            download=False,
        )

        if not info:
            return None

        if info.get("entries"):

            info = info["entries"][0]

        if not info:
            return None

        return {
            "title": info.get("title", "Unknown"),
            "url": info.get("url"),
            "webpage_url": info.get(
                "webpage_url", query
            ),
        }

    return await loop.run_in_executor(
        None,
        extract,
    )


async def play_next(guild, channel):

    vc = guild.voice_client

    if not isinstance(vc, discord.VoiceClient):
        return

    queue = bot.queues[guild.id]

    if not queue:
        return

    track = queue.popleft()

    def after(error):

        if error:
            log.error("Music player error: %s", error)

        asyncio.run_coroutine_threadsafe(
            play_next(guild, channel),
            bot.loop,
        )

    source = discord.FFmpegPCMAudio(
        track["url"],
        before_options=FFMPEG_BEFORE,
        options=FFMPEG_OPTIONS,
    )

    vc.play(
        source,
        after=after,
    )

    await channel.send(
        f"Now playing: **{track['title']}**"
    )


class VerifyView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Verify",
        style=discord.ButtonStyle.green,
        custom_id="allrounder_verify",
    )
    async def verify(
        self,
        interaction,
        button,
    ):

        guild = interaction.guild

        if not guild:
            return

        sec = bot.get_security(guild.id)

        role = guild.get_role(
            sec.get("verified_role_id")
        )

        if not role:

            role = discord.utils.get(
                guild.roles,
                name="Verified",
            )

        if not role:

            try:

                role = await guild.create_role(
                    name="Verified"
                )

                sec["verified_role_id"] = role.id

                await bot.save_guild(guild.id)

            except discord.Forbidden:

                await interaction.response.send_message(
                    "Cannot create Verified role.",
                    ephemeral=True,
                )

                return

        try:

            await interaction.user.add_roles(role)

            await interaction.response.send_message(
                "Verification successful.",
                ephemeral=True,
            )

        except discord.Forbidden:

            await interaction.response.send_message(
                "Cannot assign Verified role.",
                ephemeral=True,
            )


class TicketPanelView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Create Ticket",
        style=discord.ButtonStyle.green,
        custom_id="allrounder_ticket_create",
    )
    async def create_ticket(
        self,
        interaction,
        button,
    ):

        guild = interaction.guild

        if not guild:
            return

        bot.ticket_counter[guild.id] += 1

        number = bot.ticket_counter[guild.id]

        overwrites = {
            guild.default_role:
                discord.PermissionOverwrite(
                    view_channel=False
                ),
            interaction.user:
                discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                ),
            guild.me:
                discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    manage_channels=True,
                ),
        }

        try:

            channel = await guild.create_text_channel(
                f"ticket-{number:04d}",
                overwrites=overwrites,
            )

            await channel.send(
                f"{interaction.user.mention} Ticket opened."
            )

            await interaction.response.send_message(
                f"Ticket created: {channel.mention}",
                ephemeral=True,
            )

        except discord.Forbidden:

            await interaction.response.send_message(
                "Missing channel permissions.",
                ephemeral=True,
            )


@bot.command(name="h", aliases=["help"])
async def help_command(ctx):

    embed = discord.Embed(
        title="AllRounder Bot Help",
        description=(
            "**Security**\n"
            "`antinuke` `antibetray` `antiraid` "
            "`antibot` `panicmode` `automod` "
            "`lockdown` `verification` `honeypot`\n\n"
            "**Moderation**\n"
            "`ban` `kick` `unban` `timeout` "
            "`untimeout` `clear` `slowmode`\n\n"
            "**Music**\n"
            "`join` `leave` `play` `queue` "
            "`skip` `pause` `resume` `stop`\n\n"
            "**Utility**\n"
            "`ping` `userinfo` `serverinfo` `snipe`\n\n"
            "**Other**\n"
            "`whitelist` `giveaway` `ticketpanel` "
            "`verifypanel` `countchannel` "
            "`countreset` `countstatus`"
        ),
        color=discord.Color.blurple(),
    )

    await ctx.send(embed=embed)


@bot.command(name="ping")
async def ping(ctx):

    await ctx.send(
        f"Pong! `{round(bot.latency * 1000)}ms`"
    )


@bot.command(name="prefix")
@commands.has_permissions(administrator=True)
async def prefix_command(ctx, prefix):

    if not 1 <= len(prefix) <= 5:
        await ctx.send("Prefix must be 1-5 characters.")
        return

    bot.prefixes[ctx.guild.id] = prefix

    await bot.save_guild(ctx.guild.id)

    await ctx.send(f"Prefix changed to `{prefix}`")


@bot.command(name="userinfo", aliases=["ui"])
async def userinfo(ctx, member=None):

    target = member or ctx.author

    embed = discord.Embed(
        title=str(target),
        color=discord.Color.blurple(),
    )

    embed.add_field(
        name="User ID",
        value=target.id,
    )

    embed.add_field(
        name="Created",
        value=target.created_at.strftime(
            "%d %B %Y"
        ),
    )

    if isinstance(target, discord.Member):

        embed.add_field(
            name="Joined",
            value=target.joined_at.strftime(
                "%d %B %Y"
            ) if target.joined_at else "Unknown",
        )

    embed.set_thumbnail(
        url=target.display_avatar.url
    )

    await ctx.send(embed=embed)


@bot.command(name="serverinfo", aliases=["si"])
async def serverinfo(ctx):

    guild = ctx.guild

    embed = discord.Embed(
        title=guild.name,
        color=discord.Color.green(),
    )

    embed.add_field(
        name="Members",
        value=guild.member_count,
    )

    embed.add_field(
        name="Channels",
        value=len(guild.channels),
    )

    embed.add_field(
        name="Roles",
        value=len(guild.roles),
    )

    embed.add_field(
        name="Owner",
        value=str(guild.owner),
    )

    await ctx.send(embed=embed)


@bot.command(name="kick")
@commands.has_permissions(kick_members=True)
async def kick(ctx, member: discord.Member, *, reason="No reason"):

    if member.top_role >= ctx.author.top_role and not is_owner(ctx.author):
        await ctx.send("Cannot kick this member.")
        return

    await member.kick(reason=reason)

    await ctx.send(f"Kicked {member}.")


@bot.command(name="ban")
@commands.has_permissions(ban_members=True)
async def ban(ctx, member: discord.Member, *, reason="No reason"):

    if member.top_role >= ctx.author.top_role and not is_owner(ctx.author):
        await ctx.send("Cannot ban this member.")
        return

    await member.ban(reason=reason)

    await ctx.send(f"Banned {member}.")


@bot.command(name="unban")
@commands.has_permissions(ban_members=True)
async def unban(ctx, user_id: int):

    await ctx.guild.unban(
        discord.Object(id=user_id)
    )

    await ctx.send(f"Unbanned `{user_id}`")


@bot.command(name="timeout", aliases=["mute"])
@commands.has_permissions(moderate_members=True)
async def timeout(ctx, member: discord.Member, minutes=10):

    minutes = max(1, min(minutes, 40320))

    await member.timeout(
        discord.utils.utcnow()
        + timedelta(minutes=minutes)
    )

    await ctx.send(
        f"Timed out {member} for {minutes} minutes."
    )


@bot.command(name="untimeout", aliases=["unmute"])
@commands.has_permissions(moderate_members=True)
async def untimeout(ctx, member: discord.Member):

    await member.timeout(None)

    await ctx.send(f"Timeout removed from {member}.")


@bot.command(name="clear", aliases=["purge"])
@commands.has_permissions(manage_messages=True)
async def clear(ctx, amount=5):

    amount = max(1, min(amount, 100))

    deleted = await ctx.channel.purge(
        limit=amount + 1
    )

    await ctx.send(
        f"Deleted {len(deleted) - 1} messages.",
        delete_after=5,
    )


@bot.command(name="slowmode")
@commands.has_permissions(manage_channels=True)
async def slowmode(ctx, seconds=0):

    seconds = max(0, min(seconds, 21600))

    await ctx.channel.edit(
        slowmode_delay=seconds
    )

    await ctx.send(
        f"Slowmode: {seconds}s"
    )


@bot.command(name="whitelist", aliases=["wl"])
@commands.has_permissions(administrator=True)
async def whitelist(ctx, member: discord.Member, *, perms="all"):

    selected = (
        set(ALL_PERMISSIONS)
        if perms.lower() == "all"
        else set(perms.lower().split())
    )

    selected &= set(ALL_PERMISSIONS)

    bot.whitelists[ctx.guild.id][member.id] = selected

    await bot.save_guild(ctx.guild.id)

    await ctx.send(
        f"Whitelist updated for {member.mention}"
    )


@bot.command(name="antinuke")
@commands.has_permissions(administrator=True)
async def antinuke(ctx, mode="status"):

    if mode.lower() == "on":

        await ctx.send(
            await bot.set_module(
                ctx.guild,
                "antinuke",
                True,
            )
        )

    elif mode.lower() == "off":

        await ctx.send(
            await bot.set_module(
                ctx.guild,
                "antinuke",
                False,
            )
        )

    else:

        sec = bot.get_security(ctx.guild.id)

        await ctx.send(
            f"AntiNuke: {sec['antinuke']}"
        )


for module in SECURITY_MODULES:

    if module == "antinuke":
        continue

    async def toggle_command(
        ctx,
        mode="on",
        _module=module,
    ):

        enabled = mode.lower() != "off"

        await ctx.send(
            await bot.set_module(
                ctx.guild,
                _module,
                enabled,
            )
        )

    bot.command(name=module)(
        commands.has_permissions(administrator=True)(
            toggle_command
        )
    )


@bot.command(name="verifypanel")
@commands.has_permissions(administrator=True)
async def verifypanel(ctx):

    await ctx.send(
        embed=discord.Embed(
            title="Verification",
            description="Click below to verify.",
        ),
        view=VerifyView(),
    )


@bot.command(name="ticketpanel")
@commands.has_permissions(administrator=True)
async def ticketpanel(ctx):

    await ctx.send(
        embed=discord.Embed(
            title="Support Tickets",
            description="Click below to create a ticket.",
        ),
        view=TicketPanelView(),
    )


@bot.command(name="giveaway", aliases=["gstart"])
@commands.has_permissions(manage_guild=True)
async def giveaway(ctx, seconds: int, *, prize: str):

    seconds = max(5, min(seconds, 604800))

    ends_at = time.time() + seconds

    msg = await ctx.send(
        f"GIVEAWAY: **{prize}**\n"
        f"React with 🎉\n"
        f"Ends in `{seconds}` seconds."
    )

    await msg.add_reaction("🎉")

    if bot.pool:

        async with bot.pool.acquire() as conn:

            await conn.execute(
                """
                INSERT INTO giveaways
                VALUES ($1,$2,$3,$4,$5,FALSE)
                """,
                msg.id,
                ctx.channel.id,
                ctx.guild.id,
                prize,
                ends_at,
            )

    else:

        async def end_giveaway():

            await asyncio.sleep(seconds)

            refreshed = await ctx.channel.fetch_message(
                msg.id
            )

            users = []

            if refreshed.reactions:

                async for user in refreshed.reactions[0].users():

                    if not user.bot:
                        users.append(user)

            if users:

                winner = random.choice(users)

                await refreshed.edit(
                    content=f"GIVEAWAY ENDED: {prize} | Winner: {winner.mention}"
                )

                await ctx.send(
                    f"Winner: {winner.mention}"
                )

            else:

                await refreshed.edit(
                    content=f"GIVEAWAY ENDED: {prize} | No entries"
                )

        asyncio.create_task(end_giveaway())


@bot.command(name="countchannel")
@commands.has_permissions(manage_channels=True)
async def countchannel(ctx, channel: discord.TextChannel = None):

    channel = channel or ctx.channel

    bot.counting[ctx.guild.id] = {
        "channel_id": channel.id,
        "current": 0,
        "last_user_id": None,
        "last_message_id": None,
        "prev_user_id": None,
        "prev_message_id": None,
    }

    await bot.save_guild(ctx.guild.id)

    await ctx.send(
        f"Counting channel: {channel.mention}"
    )


@bot.command(name="countreset")
@commands.has_permissions(manage_channels=True)
async def countreset(ctx):

    state = bot.get_counting(ctx.guild.id)

    state["current"] = 0
    state["last_user_id"] = None
    state["last_message_id"] = None
    state["prev_user_id"] = None
    state["prev_message_id"] = None

    await bot.save_guild(ctx.guild.id)

    await ctx.send("Counting reset.")


@bot.command(name="countstatus")
async def countstatus(ctx):

    state = bot.get_counting(ctx.guild.id)

    await ctx.send(
        f"Current: `{state['current']}`"
    )


@bot.command(name="join")
async def join(ctx):

    if not ctx.author.voice:

        await ctx.send(
            "Join a voice channel first."
        )

        return

    channel = ctx.author.voice.channel

    if ctx.voice_client:

        await ctx.voice_client.move_to(channel)

    else:

        await channel.connect()

    await ctx.send(
        f"Joined {channel.name}"
    )


@bot.command(name="leave")
async def leave(ctx):

    bot.queues.pop(ctx.guild.id, None)

    if ctx.voice_client:

        await ctx.voice_client.disconnect()

        await ctx.send("Disconnected.")


@bot.command(name="play", aliases=["p"])
async def play(ctx, *, query):

    if not ctx.author.voice:

        await ctx.send(
            "Join a voice channel first."
        )

        return

    channel = ctx.author.voice.channel

    vc = ctx.voice_client or await channel.connect()

    if vc.channel != channel:

        await vc.move_to(channel)

    status = await ctx.send(
        f"Searching `{query}`..."
    )

    try:

        track = await fetch_track(query)

    except Exception:

        await status.edit(
            content="Music search failed."
        )

        return

    if not track or not track.get("url"):

        await status.edit(
            content="Track not found."
        )

        return

    bot.queues[ctx.guild.id].append(track)

    await status.edit(
        content=f"Queued: **{track['title']}**"
    )

    if not vc.is_playing() and not vc.is_paused():

        await play_next(ctx.guild, ctx.channel)


@bot.command(name="queue", aliases=["q"])
async def queue(ctx):

    tracks = list(bot.queues[ctx.guild.id])

    if not tracks:

        await ctx.send("Queue is empty.")
        return

    await ctx.send(
        "\n".join(
            f"{i+1}. {track['title']}"
            for i, track in enumerate(tracks[:15])
        )
    )


@bot.command(name="skip", aliases=["s"])
async def skip(ctx):

    vc = ctx.voice_client

    if vc and vc.is_playing():

        vc.stop()

        await ctx.send("Skipped.")


@bot.command(name="pause")
async def pause(ctx):

    if ctx.voice_client and ctx.voice_client.is_playing():

        ctx.voice_client.pause()

        await ctx.send("Paused.")


@bot.command(name="resume")
async def resume(ctx):

    if ctx.voice_client and ctx.voice_client.is_paused():

        ctx.voice_client.resume()

        await ctx.send("Resumed.")


@bot.command(name="stop")
async def stop(ctx):

    bot.queues.pop(ctx.guild.id, None)

    if ctx.voice_client:

        ctx.voice_client.stop()

        await ctx.send("Stopped.")


@bot.command(name="snipe")
async def snipe(ctx):

    data = bot.snipes.get(ctx.channel.id)

    if not data:

        await ctx.send("Nothing to snipe.")
        return

    embed = discord.Embed(
        description=data["content"],
        color=discord.Color.orange(),
    )

    embed.set_author(
        name=data["author"]
    )

    await ctx.send(embed=embed)


@bot.event
async def on_message_delete(message):

    if message.author.bot:
        return

    bot.snipes[message.channel.id] = {
        "content": message.content or "[Attachment/Embed]",
        "author": str(message.author),
    }

    if message.guild:

        state = bot.get_counting(message.guild.id)

        if (
            state.get("channel_id") == message.channel.id
            and state.get("last_message_id") == message.id
        ):

            state["current"] = max(
                0,
                state["current"] - 1,
            )

            state["last_user_id"] = state.get(
                "prev_user_id"
            )

            state["last_message_id"] = state.get(
                "prev_message_id"
            )

            state["prev_user_id"] = None
            state["prev_message_id"] = None

            await bot.save_guild(message.guild.id)


@bot.event
async def on_member_join(member):

    sec = bot.get_security(member.guild.id)

    if sec["antibot"] and member.bot:

        if not whitelisted(
            member.guild.id,
            member.id,
            "manage_guild",
        ):

            try:

                await member.ban(
                    reason="AntiBot enabled"
                )

            except discord.Forbidden:
                pass

            return

    if sec["antiraid"]:

        now = time.time()

        joins = bot.raid_joins[member.guild.id]

        while joins and now - joins[0] > sec["raid_window"]:

            joins.popleft()

        joins.append(now)

        if len(joins) >= sec["raid_threshold"]:

            sec["panicmode"] = True

            await apply_lockdown(
                member.guild,
                True,
            )

            await bot.save_guild(
                member.guild.id
            )

            await bot.security_log(
                member.guild,
                "AntiRaid activated PanicMode.",
            )


@bot.event
async def on_message(message):

    if message.author.bot or not message.guild:
        return

    sec = bot.get_security(message.guild.id)

    if sec["automod"]:

        if any(
            word in message.content.lower()
            for word in (
                "discord.gg/",
                "free nitro",
                "steam gift",
            )
        ):

            if not whitelisted(
                message.guild.id,
                message.author.id,
                "manage_messages",
            ):

                try:

                    await message.delete()

                    await bot.security_log(
                        message.guild,
                        f"AutoMod deleted spam from {message.author}",
                    )

                except discord.Forbidden:
                    pass

                return

    state = bot.get_counting(message.guild.id)

    if state["channel_id"] == message.channel.id:

        raw = message.content.strip()

        if not raw.isdigit():
            return

        number = int(raw)

        expected = state["current"] + 1

        if state["last_user_id"] == message.author.id:

            await message.delete()

            await message.channel.send(
                "You cannot count twice in a row.",
                delete_after=5,
            )

            return

        if number == expected:

            state["prev_user_id"] = state["last_user_id"]

            state["prev_message_id"] = state["last_message_id"]

            state["current"] = number

            state["last_user_id"] = message.author.id

            state["last_message_id"] = message.id

            await bot.save_guild(message.guild.id)

        else:

            await message.delete()

            await message.channel.send(
                f"Wrong number! Enter `{expected}`.",
                delete_after=5,
            )

        return

    await bot.process_commands(message)


@bot.tree.command(name="ping")
async def slash_ping(interaction):

    await interaction.response.send_message(
        f"Pong! `{round(bot.latency * 1000)}ms`"
    )


@bot.tree.command(name="giveaway")
@app_commands.checks.has_permissions(manage_guild=True)
async def slash_giveaway(interaction, seconds: int, prize: str):

    seconds = max(5, min(seconds, 604800))

    channel = interaction.channel

    msg = await channel.send(
        f"GIVEAWAY: **{prize}**\n"
        f"React with 🎉\n"
        f"Ends in `{seconds}s`"
    )

    await msg.add_reaction("🎉")

    await interaction.response.send_message(
        "Giveaway started.",
        ephemeral=True,
    )

    if bot.pool:

        async with bot.pool.acquire() as conn:

            await conn.execute(
                """
                INSERT INTO giveaways
                VALUES ($1,$2,$3,$4,$5,FALSE)
                """,
                msg.id,
                channel.id,
                interaction.guild.id,
                prize,
                time.time() + seconds,
            )


@bot.tree.command(name="ticketpanel")
@app_commands.checks.has_permissions(administrator=True)
async def slash_ticketpanel(interaction):

    await interaction.response.send_message(
        embed=discord.Embed(
            title="Support Tickets"
        ),
        view=TicketPanelView(),
    )


@bot.tree.command(name="security")
@app_commands.checks.has_permissions(administrator=True)
async def slash_security(interaction, module: str, enabled: bool):

    if module not in SECURITY_MODULES:

        await interaction.response.send_message(
            "Invalid module.",
            ephemeral=True,
        )

        return

    await interaction.response.send_message(
        await bot.set_module(
            interaction.guild,
            module,
            enabled,
        )
    )


@bot.tree.command(name="music_play")
async def slash_music_play(interaction, query: str):

    if not interaction.user.voice:

        await interaction.response.send_message(
            "Join voice first.",
            ephemeral=True,
        )

        return

    await interaction.response.defer()

    channel = interaction.user.voice.channel

    vc = interaction.guild.voice_client or await channel.connect()

    if vc.channel != channel:

        await vc.move_to(channel)

    track = await fetch_track(query)

    if not track:

        await interaction.followup.send(
            "Track not found."
        )

        return

    bot.queues[interaction.guild.id].append(track)

    await interaction.followup.send(
        f"Queued: **{track['title']}**"
    )

    if not vc.is_playing() and not vc.is_paused():

        await play_next(
            interaction.guild,
            interaction.channel,
        )


@bot.event
async def on_guild_channel_delete(channel):

    sec = bot.get_security(channel.guild.id)

    if not sec["antinuke"] and not sec["antibetray"]:
        return

    try:

        async for entry in channel.guild.audit_logs(
            limit=1,
            action=discord.AuditLogAction.channel_delete,
        ):

            actor = entry.user

            if not actor or actor.id == OWNER_ID:
                return

            if whitelisted(
                channel.guild.id,
                actor.id,
                "manage_channels",
            ):
                return

            await bot.security_log(
                channel.guild,
                f"SECURITY ALERT: Channel deleted by {actor}",
            )

            break

    except discord.Forbidden:
        pass


@bot.event
async def on_guild_role_delete(role):

    sec = bot.get_security(role.guild.id)

    if not sec["antinuke"] and not sec["antibetray"]:
        return

    await bot.security_log(
        role.guild,
        f"SECURITY ALERT: Role deleted: {role.name}",
    )


@bot.event
async def on_command_error(ctx, error):

    if isinstance(error, commands.CommandNotFound):
        return

    if isinstance(error, commands.MissingPermissions):

        await ctx.send(
            "You don't have permission to use this command."
        )

        return

    if isinstance(error, commands.MissingRequiredArgument):

        await ctx.send(
            "Missing command arguments."
        )

        return

    if isinstance(error, commands.BadArgument):

        await ctx.send(
            "Invalid arguments."
        )

        return

    log.exception(
        "Command error",
        exc_info=error,
    )

    await ctx.send(
        "An error occurred while running this command."
    )


async def main():

    if not TOKEN:

        raise RuntimeError(
            "DISCORD_TOKEN missing in environment."
        )

    async with bot:

        await bot.start(TOKEN)


if __name__ == "__main__":

    asyncio.run(main())
    
