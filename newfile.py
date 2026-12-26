import asyncio
import json
import os
import random
import time
from typing import Any

import aiohttp
import asyncpg
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
import yt_dlp

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")
DEFAULT_PREFIX = ":"
OWNER_ID = 1499433080409161769

ALL_PERMISSIONS: list[str] = [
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

SECURITY_MODULES: tuple[str, ...] = (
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

YTDL_OPTS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "default_search": "ytsearch",
    "source_address": "0.0.0.0",
}

FFMPEG_BEFORE = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
FFMPEG_OPTS = "-vn"

intents = discord.Intents.all()


class AllRounderBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(
            command_prefix=self._get_prefix,
            intents=intents,
            help_command=None,
            owner_id=OWNER_ID,
        )
        self.pool: asyncpg.Pool | None = None
        self.guild_prefixes: dict[int, str] = {}
        self.security_state: dict[int, dict[str, Any]] = {}
        self.whitelists: dict[int, dict[int, set[str]]] = {}
        self.music_queues: dict[int, list[dict[str, str]]] = {}
        self.raid_joins: dict[int, list[float]] = {}
        self.snipes: dict[int, dict[str, Any]] = {}
        self.ytdl = yt_dlp.YoutubeDL(YTDL_OPTS)

    async def _get_prefix(self, message: discord.Message) -> list[str]:
        if not message.guild:
            return [DEFAULT_PREFIX, ""]
        p = self.guild_prefixes.get(message.guild.id, DEFAULT_PREFIX)
        return [p, ""]

    def get_security(self, guild_id: int) -> dict[str, Any]:
        return self.security_state.setdefault(
            guild_id,
            {mod: False for mod in SECURITY_MODULES} | {"log_channel_id": None, "honeypot_channel_id": None},
        )

    async def save_security(self, guild_id: int) -> None:
        state = self.get_security(guild_id)
        if self.pool:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO guild_security (guild_id, state_json)
                    VALUES ($1, $2)
                    ON CONFLICT (guild_id) DO UPDATE SET state_json = EXCLUDED.state_json
                    """,
                    guild_id,
                    json.dumps(state),
                )

    async def save_whitelist(self, guild_id: int, user_id: int, perms: set[str]) -> None:
        self.whitelists.setdefault(guild_id, {})[user_id] = set(perms)
        if self.pool:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO guild_whitelists (guild_id, user_id, perms_json)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (guild_id, user_id) DO UPDATE SET perms_json = EXCLUDED.perms_json
                    """,
                    guild_id,
                    user_id,
                    json.dumps(sorted(perms)),
                )

    async def get_or_create_log_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        sec = self.get_security(guild.id)
        ch_id = sec.get("log_channel_id")
        if ch_id:
            ch = guild.get_channel(ch_id)
            if isinstance(ch, discord.TextChannel):
                return ch
        existing = discord.utils.get(guild.text_channels, name="allrounder-sec-logs")
        if existing:
            sec["log_channel_id"] = existing.id
            await self.save_security(guild.id)
            return existing
        try:
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            }
            ch = await guild.create_text_channel("allrounder-sec-logs", overwrites=overwrites)
            sec["log_channel_id"] = ch.id
            await self.save_security(guild.id)
            return ch
        except discord.Forbidden:
            return None

    async def send_sec_log(self, guild: discord.Guild, text: str) -> None:
        ch = await self.get_or_create_log_channel(guild)
        if ch:
            try:
                await ch.send(text)
            except discord.HTTPException:
                pass

    async def setup_hook(self) -> None:
        if DATABASE_URL:
            try:
                self.pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
                async with self.pool.acquire() as conn:
                    await conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS guild_security (
                            guild_id BIGINT PRIMARY KEY,
                            state_json TEXT NOT NULL
                        );
                        CREATE TABLE IF NOT EXISTS guild_whitelists (
                            guild_id BIGINT NOT NULL,
                            user_id BIGINT NOT NULL,
                            perms_json TEXT NOT NULL,
                            PRIMARY KEY (guild_id, user_id)
                        );
                        CREATE TABLE IF NOT EXISTS giveaways (
                            message_id BIGINT PRIMARY KEY,
                            channel_id BIGINT NOT NULL,
                            guild_id BIGINT NOT NULL,
                            prize TEXT NOT NULL,
                            ends_at DOUBLE PRECISION NOT NULL,
                            ended BOOLEAN NOT NULL DEFAULT FALSE
                        );
                        """
                    )
                    sec_rows = await conn.fetch("SELECT guild_id, state_json FROM guild_security")
                    for r in sec_rows:
                        self.security_state[r["guild_id"]] = json.loads(r["state_json"])
                    wl_rows = await conn.fetch("SELECT guild_id, user_id, perms_json FROM guild_whitelists")
                    for r in wl_rows:
                        self.whitelists.setdefault(r["guild_id"], {})[r["user_id"]] = set(json.loads(r["perms_json"]))
            except Exception as exc:
                print(f"DB init fallback (memory): {exc}")
                self.pool = None

        self.loop.create_task(self._giveaway_watcher())
        await self.tree.sync()

    async def _giveaway_watcher(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            if self.pool:
                try:
                    now = time.time()
                    async with self.pool.acquire() as conn:
                        rows = await conn.fetch(
                            "SELECT message_id, channel_id, guild_id, prize FROM giveaways WHERE ended = FALSE AND ends_at <= $1",
                            now,
                        )
                        for row in rows:
                            guild = self.get_guild(row["guild_id"])
                            ch = guild.get_channel(row["channel_id"]) if guild else None
                            if isinstance(ch, discord.TextChannel):
                                try:
                                    msg = await ch.fetch_message(row["message_id"])
                                    users = [u async for u in msg.reactions[0].users() if not u.bot] if msg.reactions else []
                                    if users:
                                        winner = random.choice(users)
                                        await ch.send(f"🏆 Giveaway ended for **{row['prize']}**! Winner: {winner.mention}")
                                    else:
                                        await ch.send(f"Giveaway ended for **{row['prize']}** — no valid entries.")
                                except Exception:
                                    pass
                            await conn.execute("UPDATE giveaways SET ended = TRUE WHERE message_id = $1", row["message_id"])
                except Exception:
                    pass
            await asyncio.sleep(5)

    async def on_ready(self) -> None:
        await self.change_presence(
            status=discord.Status.dnd,
            activity=discord.Game(name=f"{DEFAULT_PREFIX}h | AllRounder"),
        )
        print(f"Logged in as {self.user} ({self.user.id if self.user else ''})")


bot = AllRounderBot()


def is_whitelisted(guild_id: int, user_id: int, perm: str) -> bool:
    if user_id == OWNER_ID:
        return True
    perms = bot.whitelists.get(guild_id, {}).get(user_id, set())
    return "administrator" in perms or perm in perms


class PermissionWhitelistView(discord.ui.View):
    def __init__(self, target_user: discord.Member, selected: set[str] | None = None) -> None:
        super().__init__(timeout=180)
        self.target_user = target_user
        self.selected: set[str] = set(selected or set())
        options = [
            discord.SelectOption(
                label=perm.replace("_", " ").title(),
                value=perm,
                default=perm in self.selected,
            )
            for perm in ALL_PERMISSIONS
        ]
        select = discord.ui.Select(
            placeholder="Select permissions to whitelist...",
            min_values=0,
            max_values=len(options),
            options=options,
        )
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        values = interaction.data.get("values", []) if interaction.data else []
        self.selected = set(values)
        await bot.save_whitelist(interaction.guild.id, self.target_user.id, self.selected)
        await interaction.response.send_message(
            f"Whitelist updated for {self.target_user.mention}: `{', '.join(sorted(self.selected)) or 'none'}`",
            ephemeral=True,
        )


def _parse_whitelist_args(raw: str) -> tuple[int | None, list[str]]:
    cleaned = raw.replace("=", " ").strip().split()
    if not cleaned:
        return None, []
    token = cleaned[0].strip("<@!>")
    uid = int(token) if token.isdigit() else None
    perms = [p.lower() for p in cleaned[1:]]
    return uid, perms


async def _set_module(ctx: commands.Context, module: str, enabled: bool) -> None:
    if not ctx.guild:
        return
    sec = bot.get_security(ctx.guild.id)
    sec[module] = enabled
    await bot.save_security(ctx.guild.id)
    await ctx.send(f"`{module}` -> **{'ON' if enabled else 'OFF'}**")
    await bot.send_sec_log(ctx.guild, f"Security `{module}` set to **{'ON' if enabled else 'OFF'}** by {ctx.author.mention}")


@bot.command(name="h", aliases=["help", "H", "HELP"])
async def help_cmd(ctx: commands.Context) -> None:
    embed = discord.Embed(
        title="AllRounder Command Center",
        description=(
            f"Prefix: `{DEFAULT_PREFIX}` | Slash `/` commands synced\n"
            "**Security:** `antinuke`, `antibetray`, `antiraid`, `antibot`, `panicmode`, `automod`, `lockdown`, `verification`, `honeypot`\n"
            "**Whitelist:** `whitelist` / `wl` / `antinuke whitelist`\n"
            "**Music:** `join`, `leave`, `play`, `queue`, `skip`, `stop`, `pause`, `resume`\n"
            "**Animals:** `animal` (`dog`, `cat`, `fox`, `bird`, `panda`, `koala`)\n"
            "**Giveaway & Mod:** `giveaway`, `snipe`, `clear`, `kick`, `ban`, `timeout`, `ping`, `userinfo`, `serverinfo`"
        ),
        color=discord.Color.red(),
    )
    if os.path.exists("assets/allrounder_help.png"):
        file = discord.File("assets/allrounder_help.png", filename="allrounder_help.png")
        embed.set_thumbnail(url="attachment://allrounder_help.png")
        await ctx.send(embed=embed, file=file)
    else:
        await ctx.send(embed=embed)


@bot.group(name="antinuke", invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def antinuke_group(ctx: commands.Context, mode: str = "status") -> None:
    if not ctx.guild:
        return
    if mode.lower() in ("on", "enable"):
        await _set_module(ctx, "antinuke", True)
    elif mode.lower() in ("off", "disable"):
        await _set_module(ctx, "antinuke", False)
    else:
        sec = bot.get_security(ctx.guild.id)
        summary = ", ".join(f"{k}:{'ON' if sec.get(k) else 'OFF'}" for k in SECURITY_MODULES)
        await ctx.send(f"Security status -> {summary}")


@antinuke_group.command(name="whitelist", aliases=["wl"])
@commands.has_permissions(administrator=True)
async def antinuke_whitelist(ctx: commands.Context, *, args: str = "") -> None:
    if not ctx.guild:
        return
    uid, perms = _parse_whitelist_args(args)
    member = ctx.guild.get_member(uid) if uid else None
    if not member:
        await ctx.send("Usage: `:whitelist @user [all|perm1 perm2...]`")
        return
    current = set(bot.whitelists.get(ctx.guild.id, {}).get(member.id, set()))
    if perms:
        if "all" in perms:
            current.update(ALL_PERMISSIONS)
        else:
            current.update(p for p in perms if p in ALL_PERMISSIONS)
        await bot.save_whitelist(ctx.guild.id, member.id, current)
    view = PermissionWhitelistView(member, current)
    await ctx.send(f"Whitelist permissions for {member.mention}:", view=view)


@bot.command(name="whitelist", aliases=["wl"])
@commands.has_permissions(administrator=True)
async def root_whitelist(ctx: commands.Context, *, args: str = "") -> None:
    await antinuke_whitelist(ctx, args=args)


for _mod in SECURITY_MODULES:
    @bot.command(name=_mod)
    @commands.has_permissions(administrator=True)
    async def _toggle_security(ctx: commands.Context, mode: str = "on", _m: str = _mod) -> None:
        await _set_module(ctx, _m, mode.lower() != "off")


async def _extract_track(query: str) -> dict[str, str] | None:
    loop = asyncio.get_running_loop()

    def _run() -> dict[str, Any] | None:
        info = bot.ytdl.extract_info(query, download=False)
        if not info:
            return None
        if "entries" in info and info["entries"]:
            info = info["entries"][0]
        url = info.get("url")
        if not url:
            return None
        return {
            "title": info.get("title", "Unknown"),
            "url": url,
            "webpage_url": info.get("webpage_url", query),
        }

    return await loop.run_in_executor(None, _run)


async def _play_next(guild: discord.Guild, channel: discord.abc.Messageable) -> None:
    vc = guild.voice_client
    if not isinstance(vc, discord.VoiceClient) or not vc.is_connected():
        return
    queue = bot.music_queues.get(guild.id, [])
    if not queue:
        return
    track = queue.pop(0)

    def _after(err: Exception | None) -> None:
        if err:
            print(f"Player error: {err}")
        fut = asyncio.run_coroutine_threadsafe(_play_next(guild, channel), bot.loop)
        try:
            fut.result(timeout=5)
        except Exception:
            pass

    source = discord.FFmpegPCMAudio(track["url"], before_options=FFMPEG_BEFORE, options=FFMPEG_OPTS)
    vc.play(source, after=_after)
    try:
        await channel.send(f"Now playing: **{track['title']}**")
    except Exception:
        pass


@bot.command(name="join")
async def join_vc(ctx: commands.Context) -> None:
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Pehle voice channel join karo.")
        return
    ch = ctx.author.voice.channel
    if ctx.voice_client:
        await ctx.voice_client.move_to(ch)
    else:
        await ch.connect()
    await ctx.send(f"Joined **{ch.name}**")


@bot.command(name="leave")
async def leave_vc(ctx: commands.Context) -> None:
    if ctx.guild:
        bot.music_queues.pop(ctx.guild.id, None)
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
        await ctx.send("Disconnected.")
    else:
        await ctx.send("Not in a voice channel.")


@bot.command(name="play", aliases=["p"])
async def play_cmd(ctx: commands.Context, *, query: str) -> None:
    if not ctx.guild or not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Pehle voice channel join karo.")
        return
    vc = ctx.voice_client
    if not vc:
        vc = await ctx.author.voice.channel.connect()
    elif vc.channel != ctx.author.voice.channel:
        await vc.move_to(ctx.author.voice.channel)

    status_msg = await ctx.send(f"Searching `{query}`...")
    track = await _extract_track(query)
    if not track:
        await status_msg.edit(content="Audio nahi mila.")
        return

    queue = bot.music_queues.setdefault(ctx.guild.id, [])
    queue.append(track)
    await status_msg.edit(content=f"Queued: **{track['title']}**")

    if isinstance(vc, discord.VoiceClient) and not vc.is_playing() and not vc.is_paused():
        await _play_next(ctx.guild, ctx.channel)


@bot.command(name="queue", aliases=["q"])
async def queue_cmd(ctx: commands.Context) -> None:
    if not ctx.guild:
        return
    queue = bot.music_queues.get(ctx.guild.id, [])
    if not queue:
        await ctx.send("Queue empty hai.")
        return
    lines = [f"{i + 1}. {t['title']}" for i, t in enumerate(queue[:15])]
    await ctx.send("\n".join(lines))


@bot.command(name="skip", aliases=["s"])
async def skip_cmd(ctx: commands.Context) -> None:
    vc = ctx.voice_client
    if isinstance(vc, discord.VoiceClient) and (vc.is_playing() or vc.is_paused()):
        vc.stop()
        await ctx.send("Skipped.")
    else:
        await ctx.send("Kuch play nahi ho raha.")


@bot.command(name="pause")
async def pause_cmd(ctx: commands.Context) -> None:
    vc = ctx.voice_client
    if isinstance(vc, discord.VoiceClient) and vc.is_playing():
        vc.pause()
        await ctx.send("Paused.")


@bot.command(name="resume")
async def resume_cmd(ctx: commands.Context) -> None:
    vc = ctx.voice_client
    if isinstance(vc, discord.VoiceClient) and vc.is_paused():
        vc.resume()
        await ctx.send("Resumed.")


@bot.command(name="stop")
async def stop_cmd(ctx: commands.Context) -> None:
    if ctx.guild:
        bot.music_queues.pop(ctx.guild.id, None)
    vc = ctx.voice_client
    if isinstance(vc, discord.VoiceClient):
        vc.stop()
        await ctx.send("Stopped and cleared queue.")


@bot.command(name="animal", aliases=["animals"])
async def animal_cmd(ctx: commands.Context, kind: str = "dog") -> None:
    endpoints: dict[str, tuple[str, str]] = {
        "dog": ("https://dog.ceo/api/breeds/image/random", "message"),
        "cat": ("https://api.thecatapi.com/v1/images/search", "list_url"),
        "fox": ("https://randomfox.ca/floof/", "image"),
        "bird": ("https://some-random-api.com/animal/bird", "image"),
        "panda": ("https://some-random-api.com/animal/panda", "image"),
        "koala": ("https://some-random-api.com/animal/koala", "image"),
    }
    entry = endpoints.get(kind.lower())
    if not entry:
        await ctx.send(f"Supported: `{', '.join(endpoints.keys())}`")
        return
    url, mode = entry
    async with aiohttp.ClientSession() as session:
        async with session.get(url, timeout=10) as resp:
            data = await resp.json(content_type=None)
    img = None
    if mode == "list_url" and isinstance(data, list) and data:
        img = data[0].get("url")
    elif isinstance(data, dict):
        img = data.get(mode)
    await ctx.send(img or "Image fetch nahi ho payi.")


@bot.command(name="giveaway", aliases=["gstart"])
@commands.has_permissions(manage_guild=True)
async def giveaway_cmd(ctx: commands.Context, seconds: int, *, prize: str) -> None:
    if not ctx.guild:
        return
    seconds = max(5, min(seconds, 604800))
    ends_at = time.time() + seconds
    msg = await ctx.send(f"🎉 **GIVEAWAY: {prize}**\nReact with 🎉 to enter! Ends in `{seconds}s`.")
    await msg.add_reaction("🎉")
    if bot.pool:
        async with bot.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO giveaways (message_id, channel_id, guild_id, prize, ends_at, ended)
                VALUES ($1, $2, $3, $4, $5, FALSE)
                """,
                msg.id,
                ctx.channel.id,
                ctx.guild.id,
                prize,
                ends_at,
            )
    else:
        async def _mem_end() -> None:
            await asyncio.sleep(seconds)
            refreshed = await ctx.channel.fetch_message(msg.id)
            users = [u async for u in refreshed.reactions[0].users() if not u.bot] if refreshed.reactions else []
            if users:
                await ctx.send(f"🏆 Winner for **{prize}**: {random.choice(users).mention}!")
            else:
                await ctx.send(f"No valid entries for **{prize}**.")
        bot.loop.create_task(_mem_end())


@bot.command(name="snipe")
async def snipe_cmd(ctx: commands.Context) -> None:
    data = bot.snipes.get(ctx.channel.id)
    if not data:
        await ctx.send("Koi deleted message nahi mila.")
        return
    embed = discord.Embed(description=data["content"], color=discord.Color.orange())
    embed.set_author(name=data["author"])
    await ctx.send(embed=embed)


@bot.command(name="clear", aliases=["purge"])
@commands.has_permissions(manage_messages=True)
async def clear_cmd(ctx: commands.Context, amount: int = 5) -> None:
    amount = max(1, min(amount, 100))
    deleted = await ctx.channel.purge(limit=amount + 1)
    await ctx.send(f"Deleted `{len(deleted) - 1}` messages.", delete_after=4)


@bot.command(name="kick")
@commands.has_permissions(kick_members=True)
async def kick_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason") -> None:
    await member.kick(reason=reason)
    await ctx.send(f"Kicked **{member}**.")


@bot.command(name="ban")
@commands.has_permissions(ban_members=True)
async def ban_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "No reason") -> None:
    await member.ban(reason=reason)
    await ctx.send(f"Banned **{member}**.")


@bot.command(name="timeout", aliases=["mute"])
@commands.has_permissions(moderate_members=True)
async def timeout_cmd(ctx: commands.Context, member: discord.Member, minutes: int = 10) -> None:
    until = discord.utils.utcnow() + discord.timedelta(minutes=max(1, min(minutes, 40320)))
    await member.timeout(until)
    await ctx.send(f"Timed out **{member}** for `{minutes}` min.")


@bot.command(name="ping")
async def ping_cmd(ctx: commands.Context) -> None:
    await ctx.send(f"Pong! `{round(bot.latency * 1000)}ms`")


@bot.command(name="userinfo", aliases=["ui"])
async def userinfo_cmd(ctx: commands.Context, member: discord.Member | None = None) -> None:
    target = member or ctx.author
    embed = discord.Embed(title=str(target), color=discord.Color.blurple())
    embed.add_field(name="ID", value=str(target.id))
    embed.add_field(name="Joined", value=str(target.joined_at))
    await ctx.send(embed=embed)


@bot.command(name="serverinfo", aliases=["si"])
async def serverinfo_cmd(ctx: commands.Context) -> None:
    if not ctx.guild:
        return
    embed = discord.Embed(title=ctx.guild.name, color=discord.Color.green())
    embed.add_field(name="Members", value=str(ctx.guild.member_count))
    embed.add_field(name="Channels", value=str(len(ctx.guild.channels)))
    await ctx.send(embed=embed)


@bot.tree.command(name="ping", description="Check bot latency")
async def slash_ping(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(f"Pong! `{round(bot.latency * 1000)}ms`")


@bot.tree.command(name="animal", description="Get a random animal image")
@app_commands.describe(kind="dog, cat, fox, bird, panda, koala")
async def slash_animal(interaction: discord.Interaction, kind: str = "dog") -> None:
    await interaction.response.defer()
    ctx = await bot.get_context(interaction.message) if interaction.message else None
    endpoints = {
        "dog": ("https://dog.ceo/api/breeds/image/random", "message"),
        "cat": ("https://api.thecatapi.com/v1/images/search", "list_url"),
        "fox": ("https://randomfox.ca/floof/", "image"),
        "bird": ("https://some-random-api.com/animal/bird", "image"),
        "panda": ("https://some-random-api.com/animal/panda", "image"),
        "koala": ("https://some-random-api.com/animal/koala", "image"),
    }
    url, mode = endpoints.get(kind.lower(), endpoints["dog"])
    async with aiohttp.ClientSession() as session:
        async with session.get(url, timeout=10) as resp:
            data = await resp.json(content_type=None)
    img = data[0].get("url") if mode == "list_url" and isinstance(data, list) and data else data.get(mode) if isinstance(data, dict) else None
    await interaction.followup.send(img or "Not found.")


@bot.event
async def on_message_delete(message: discord.Message) -> None:
    if message.author.bot:
        return
    bot.snipes[message.channel.id] = {
        "content": message.content or "[embed/attachment]",
        "author": str(message.author),
    }


@bot.event
async def on_member_join(member: discord.Member) -> None:
    guild = member.guild
    sec = bot.get_security(guild.id)
    if sec.get("antibot") and member.bot and not is_whitelisted(guild.id, member.id, "manage_guild"):
        try:
            await member.ban(reason="AntiBot enabled")
            await bot.send_sec_log(guild, f"AntiBot banned {member} (`{member.id}`)")
        except discord.Forbidden:
            pass
        return

    if sec.get("antiraid"):
        now = time.time()
        joins = [t for t in bot.raid_joins.get(guild.id, []) if now - t < 15]
        joins.append(now)
        bot.raid_joins[guild.id] = joins
        if len(joins) >= 6:
            sec["panicmode"] = True
            await bot.save_security(guild.id)
            await bot.send_sec_log(guild, f"AntiRaid triggered panicmode in **{guild.name}**!")


@bot.event
async def on_message(message: discord.Message) -> None:
    if message.author.bot:
        return
    if message.guild:
        sec = bot.get_security(message.guild.id)
        if sec.get("automod") and not is_whitelisted(message.guild.id, message.author.id, "manage_messages"):
            if any(w in message.content.lower() for w in ("discord.gg/", "free nitro", "steam gift")):
                try:
                    await message.delete()
                    await bot.send_sec_log(message.guild, f"AutoMod deleted spam from {message.author.mention}")
                    return
                except discord.Forbidden:
                    pass
    await bot.process_commands(message)


async def main() -> None:
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN is missing")
    async with bot:
        await bot.start(TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
