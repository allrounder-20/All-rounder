import asyncio
import json
import os
import random
import time
from datetime import timedelta
from typing import Any

import asyncpg
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
import yt_dlp

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")
SLASH_GUILD_ID = os.getenv("SLASH_GUILD_ID")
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
        self.verified_users: dict[int, set[int]] = {}
        self.ticket_counter: dict[int, int] = {}
        self.counting_state: dict[int, dict[str, Any]] = {}
        self.ytdl = yt_dlp.YoutubeDL(YTDL_OPTS)

    async def _get_prefix(self, message: discord.Message) -> list[str]:
        if not message.guild:
            return [DEFAULT_PREFIX]
        return [self.guild_prefixes.get(message.guild.id, DEFAULT_PREFIX)]

    def get_security(self, guild_id: int) -> dict[str, Any]:
        base = {mod: False for mod in SECURITY_MODULES} | {
            "log_channel_id": None,
            "honeypot_channel_id": None,
            "verified_role_id": None,
        }
        state = self.security_state.setdefault(guild_id, dict(base))
        for k, v in base.items():
            state.setdefault(k, v)
        return state

    def get_counting(self, guild_id: int) -> dict[str, Any]:
        return self.counting_state.setdefault(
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

    async def save_counting(self, guild_id: int) -> None:
        state = self.get_counting(guild_id)
        if self.pool:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO guild_counting (guild_id, state_json)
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
                        CREATE TABLE IF NOT EXISTS guild_counting (
                            guild_id BIGINT PRIMARY KEY,
                            state_json TEXT NOT NULL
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
                    cnt_rows = await conn.fetch("SELECT guild_id, state_json FROM guild_counting")
                    for r in cnt_rows:
                        self.counting_state[r["guild_id"]] = json.loads(r["state_json"])
            except Exception as exc:
                print(f"DB init fallback (memory): {exc}")
                self.pool = None

        self.loop.create_task(self._giveaway_watcher())

        if SLASH_GUILD_ID and SLASH_GUILD_ID.isdigit():
            guild_obj = discord.Object(id=int(SLASH_GUILD_ID))
            self.tree.copy_global_to(guild=guild_obj)
            await self.tree.sync(guild=guild_obj)
        else:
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
                                        await msg.edit(content=f"GIVEAWAY ENDED: {row['prize']} | Winner: {winner.mention}")
                                        await ch.send(f"Winner for **{row['prize']}**: {winner.mention}")
                                    else:
                                        await msg.edit(content=f"GIVEAWAY ENDED: {row['prize']} | No entries")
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
        print(f"Logged in as {self.user}")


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


class VerifyView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Verify", style=discord.ButtonStyle.green, custom_id="allrounder_verify_btn")
    async def verify_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return
        sec = bot.get_security(interaction.guild.id)
        role_id = sec.get("verified_role_id")
        role = interaction.guild.get_role(role_id) if role_id else discord.utils.get(interaction.guild.roles, name="Verified")
        if not role:
            try:
                role = await interaction.guild.create_role(name="Verified", reason="Verification setup")
                sec["verified_role_id"] = role.id
                await bot.save_security(interaction.guild.id)
            except discord.Forbidden:
                await interaction.response.send_message("Verified role permission missing.", ephemeral=True)
                return
        try:
            await interaction.user.add_roles(role, reason="Member verified")
            bot.verified_users.setdefault(interaction.guild.id, set()).add(interaction.user.id)
            await interaction.response.send_message("Verified.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("Role assign failed.", ephemeral=True)


class TicketControlView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Claim", style=discord.ButtonStyle.blurple, custom_id="allrounder_ticket_claim")
    async def claim_ticket(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if isinstance(interaction.channel, discord.TextChannel):
            await interaction.channel.send(f"Claimed by {interaction.user.mention}.")
        await interaction.response.send_message("Claimed.", ephemeral=True)

    @discord.ui.button(label="Close", style=discord.ButtonStyle.red, custom_id="allrounder_ticket_close")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            return
        await interaction.response.send_message("Closing in 3s...", ephemeral=True)
        await asyncio.sleep(3)
        try:
            await interaction.channel.delete(reason=f"Closed by {interaction.user}")
        except discord.Forbidden:
            pass


class TicketPanelView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Create Ticket", style=discord.ButtonStyle.green, custom_id="allrounder_ticket_create")
    async def create_ticket(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        guild = interaction.guild
        if not guild or not isinstance(interaction.user, discord.Member):
            return
        num = bot.ticket_counter.get(guild.id, 0) + 1
        bot.ticket_counter[guild.id] = num
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True),
        }
        try:
            ch = await guild.create_text_channel(f"ticket-{num:04d}", overwrites=overwrites, reason="Support ticket")
            await ch.send(f"{interaction.user.mention} Ticket opened.", view=TicketControlView())
            await interaction.response.send_message(f"Created {ch.mention}", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("Permission missing.", ephemeral=True)


def _parse_whitelist_args(raw: str) -> tuple[int | None, list[str]]:
    cleaned = raw.replace("=", " ").strip().split()
    if not cleaned:
        return None, []
    token = cleaned[0].strip("<@!>")
    uid = int(token) if token.isdigit() else None
    perms = [p.lower() for p in cleaned[1:]]
    return uid, perms


async def _apply_guild_lockdown(guild: discord.Guild, lock: bool) -> int:
    changed = 0
    for ch in guild.text_channels:
        if ch.name == "allrounder-sec-logs":
            continue
        ow = ch.overwrites_for(guild.default_role)
        desired_send = False if lock else None
        if ow.send_messages != desired_send:
            ow.send_messages = desired_send
            try:
                await ch.set_permissions(guild.default_role, overwrite=ow, reason="Lockdown toggle")
                changed += 1
            except discord.Forbidden:
                pass
    return changed


async def _set_module_core(guild: discord.Guild, actor: discord.abc.User, module: str, enabled: bool) -> str:
    sec = bot.get_security(guild.id)
    sec[module] = enabled
    await bot.save_security(guild.id)
    extra = ""
    if module == "lockdown":
        cnt = await _apply_guild_lockdown(guild, enabled)
        extra = f" ({cnt} channels)"
    elif module == "honeypot" and enabled and not sec.get("honeypot_channel_id"):
        try:
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(view_channel=True, send_messages=True),
                guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            }
            hp = await guild.create_text_channel("honeypot-trap", overwrites=overwrites, reason="Honeypot enabled")
            sec["honeypot_channel_id"] = hp.id
            await bot.save_security(guild.id)
            extra = f" ({hp.mention})"
        except discord.Forbidden:
            pass
    msg = f"`{module}` -> **{'ON' if enabled else 'OFF'}**{extra}"
    await bot.send_sec_log(guild, f"{msg} by {actor.mention}")
    return msg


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


@bot.command(name="h", aliases=["help"])
async def help_cmd(ctx: commands.Context) -> None:
    embed = discord.Embed(
        title="AllRounder Help",
        description=(
            f"Prefix: `{DEFAULT_PREFIX}` (lowercase) | No-prefix: `h`, `H`, `wl`/`whitelist`\n"
            "Security: `antinuke`, `antibetray`, `antiraid`, `antibot`, `panicmode`, `automod`, `lockdown`, `verification`, `honeypot`\n"
            "Whitelist: `whitelist`, `wl`, `antinuke whitelist`\n"
            "Tickets: `ticketpanel`, `tickets`\n"
            "Giveaway: `giveaway`, `gstart`\n"
            "Counting: `countchannel`, `countreset`, `countstatus`\n"
            "Music: `join`, `leave`, `play`/`p`, `queue`/`q`, `skip`/`s`, `pause`, `resume`, `stop`\n"
            "Mod: `verifypanel`, `snipe`, `clear`/`purge`, `kick`, `ban`, `unban`, `timeout`/`mute`, `untimeout`/`unmute`, `slowmode`, `ping`, `userinfo`/`ui`, `serverinfo`/`si`"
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
    m = mode.lower()
    if m in ("on", "enable"):
        await ctx.send(await _set_module_core(ctx.guild, ctx.author, "antinuke", True))
    elif m in ("off", "disable"):
        await ctx.send(await _set_module_core(ctx.guild, ctx.author, "antinuke", False))
    else:
        sec = bot.get_security(ctx.guild.id)
        await ctx.send(", ".join(f"{k}:{'ON' if sec.get(k) else 'OFF'}" for k in SECURITY_MODULES))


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
        current.update(ALL_PERMISSIONS if "all" in perms else [p for p in perms if p in ALL_PERMISSIONS])
        await bot.save_whitelist(ctx.guild.id, member.id, current)
    await ctx.send(f"Whitelist for {member.mention}:", view=PermissionWhitelistView(member, current))


@bot.command(name="whitelist", aliases=["wl"])
@commands.has_permissions(administrator=True)
async def root_whitelist(ctx: commands.Context, *, args: str = "") -> None:
    await antinuke_whitelist(ctx, args=args)


for _mod in SECURITY_MODULES:
    if _mod == "antinuke":
        continue

    @bot.command(name=_mod)
    @commands.has_permissions(administrator=True)
    async def _toggle_security(ctx: commands.Context, mode: str = "on", _m: str = _mod) -> None:
        if ctx.guild:
            await ctx.send(await _set_module_core(ctx.guild, ctx.author, _m, mode.lower() != "off"))


@bot.command(name="verifypanel")
@commands.has_permissions(administrator=True)
async def verify_panel(ctx: commands.Context) -> None:
    await ctx.send(embed=discord.Embed(title="Verification", color=discord.Color.green()), view=VerifyView())


@bot.command(name="ticketpanel", aliases=["tickets"])
@commands.has_permissions(administrator=True)
async def ticket_panel(ctx: commands.Context) -> None:
    await ctx.send(embed=discord.Embed(title="Support Tickets", color=discord.Color.blurple()), view=TicketPanelView())


@bot.command(name="giveaway", aliases=["gstart"])
@commands.has_permissions(manage_guild=True)
async def giveaway_cmd(ctx: commands.Context, seconds: int, *, prize: str) -> None:
    if not ctx.guild:
        return
    seconds = max(5, min(seconds, 604800))
    ends_at = time.time() + seconds
    msg = await ctx.send(f"GIVEAWAY: **{prize}** | React with 🎉 | Ends in `{seconds}s`")
    await msg.add_reaction("🎉")
    if bot.pool:
        async with bot.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO giveaways (message_id, channel_id, guild_id, prize, ends_at, ended) VALUES ($1,$2,$3,$4,$5,FALSE)",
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
                winner = random.choice(users)
                await refreshed.edit(content=f"GIVEAWAY ENDED: **{prize}** | Winner: {winner.mention}")
                await ctx.send(f"Winner for **{prize}**: {winner.mention}")
            else:
                await ctx.send(f"No entries for **{prize}**.")
        bot.loop.create_task(_mem_end())


@bot.command(name="countchannel")
@commands.has_permissions(manage_channels=True)
async def count_channel_cmd(ctx: commands.Context, channel: discord.TextChannel | None = None) -> None:
    if not ctx.guild:
        return
    ch = channel or (ctx.channel if isinstance(ctx.channel, discord.TextChannel) else None)
    if not ch:
        return
    state = bot.get_counting(ctx.guild.id)
    state.update({"channel_id": ch.id, "current": 0, "last_user_id": None, "last_message_id": None, "prev_user_id": None, "prev_message_id": None})
    await bot.save_counting(ctx.guild.id)
    await ctx.send(f"Counting channel: {ch.mention}")


@bot.command(name="countreset")
@commands.has_permissions(manage_channels=True)
async def count_reset_cmd(ctx: commands.Context) -> None:
    if not ctx.guild:
        return
    state = bot.get_counting(ctx.guild.id)
    state.update({"current": 0, "last_user_id": None, "last_message_id": None, "prev_user_id": None, "prev_message_id": None})
    await bot.save_counting(ctx.guild.id)
    await ctx.send("Counting reset to `0`.")


@bot.command(name="countstatus")
async def count_status_cmd(ctx: commands.Context) -> None:
    if not ctx.guild:
        return
    state = bot.get_counting(ctx.guild.id)
    ch_id = state.get("channel_id")
    await ctx.send(f"Channel: {f'<#{ch_id}>' if ch_id else 'None'} | Current: `{state.get('current', 0)}`")


@bot.command(name="join")
async def join_vc(ctx: commands.Context) -> None:
    if not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Join a voice channel first.")
        return
    ch = ctx.author.voice.channel
    await (ctx.voice_client.move_to(ch) if ctx.voice_client else ch.connect())
    await ctx.send(f"Joined **{ch.name}**")


@bot.command(name="leave")
async def leave_vc(ctx: commands.Context) -> None:
    if ctx.guild:
        bot.music_queues.pop(ctx.guild.id, None)
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
        await ctx.send("Disconnected.")


@bot.command(name="play", aliases=["p"])
async def play_cmd(ctx: commands.Context, *, query: str) -> None:
    if not ctx.guild or not ctx.author.voice or not ctx.author.voice.channel:
        await ctx.send("Join a voice channel first.")
        return
    vc = ctx.voice_client or await ctx.author.voice.channel.connect()
    if isinstance(vc, discord.VoiceClient) and vc.channel != ctx.author.voice.channel:
        await vc.move_to(ctx.author.voice.channel)
    status_msg = await ctx.send(f"Searching `{query}`...")
    track = await _extract_track(query)
    if not track:
        await status_msg.edit(content="Not found.")
        return
    bot.music_queues.setdefault(ctx.guild.id, []).append(track)
    await status_msg.edit(content=f"Queued: **{track['title']}**")
    if isinstance(vc, discord.VoiceClient) and not vc.is_playing() and not vc.is_paused():
        await _play_next(ctx.guild, ctx.channel)


@bot.command(name="queue", aliases=["q"])
async def queue_cmd(ctx: commands.Context) -> None:
    if not ctx.guild:
        return
    q = bot.music_queues.get(ctx.guild.id, [])
    await ctx.send("\n".join(f"{i+1}. {t['title']}" for i, t in enumerate(q[:15])) if q else "Empty.")


@bot.command(name="skip", aliases=["s"])
async def skip_cmd(ctx: commands.Context) -> None:
    vc = ctx.voice_client
    if isinstance(vc, discord.VoiceClient) and (vc.is_playing() or vc.is_paused()):
        vc.stop()
        await ctx.send("Skipped.")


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
        await ctx.send("Stopped.")


@bot.command(name="snipe")
async def snipe_cmd(ctx: commands.Context) -> None:
    data = bot.snipes.get(ctx.channel.id)
    if not data:
        await ctx.send("Nothing to snipe.")
        return
    embed = discord.Embed(description=data["content"], color=discord.Color.orange())
    embed.set_author(name=data["author"])
    await ctx.send(embed=embed)


@bot.command(name="clear", aliases=["purge"])
@commands.has_permissions(manage_messages=True)
async def clear_cmd(ctx: commands.Context, amount: int = 5) -> None:
    deleted = await ctx.channel.purge(limit=max(1, min(amount, 100)) + 1)
    await ctx.send(f"Deleted `{len(deleted) - 1}`.", delete_after=4)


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


@bot.command(name="unban")
@commands.has_permissions(ban_members=True)
async def unban_cmd(ctx: commands.Context, user_id: int, *, reason: str = "Unbanned") -> None:
    if ctx.guild:
        await ctx.guild.unban(discord.Object(id=user_id), reason=reason)
        await ctx.send(f"Unbanned `{user_id}`.")


@bot.command(name="timeout", aliases=["mute"])
@commands.has_permissions(moderate_members=True)
async def timeout_cmd(ctx: commands.Context, member: discord.Member, minutes: int = 10, *, reason: str = "No reason") -> None:
    until = discord.utils.utcnow() + timedelta(minutes=max(1, min(minutes, 40320)))
    await member.timeout(until, reason=reason)
    await ctx.send(f"Timed out **{member}** for `{minutes}`m.")


@bot.command(name="untimeout", aliases=["unmute"])
@commands.has_permissions(moderate_members=True)
async def untimeout_cmd(ctx: commands.Context, member: discord.Member, *, reason: str = "Removed") -> None:
    await member.timeout(None, reason=reason)
    await ctx.send(f"Untimed out **{member}**.")


@bot.command(name="slowmode")
@commands.has_permissions(manage_channels=True)
async def slowmode_cmd(ctx: commands.Context, seconds: int = 0) -> None:
    if isinstance(ctx.channel, discord.TextChannel):
        await ctx.channel.edit(slowmode_delay=max(0, min(seconds, 21600)))
        await ctx.send(f"Slowmode: `{seconds}`s.")


@bot.command(name="ping")
async def ping_cmd(ctx: commands.Context) -> None:
    await ctx.send(f"Pong! `{round(bot.latency * 1000)}ms`")


@bot.command(name="userinfo", aliases=["ui"])
async def userinfo_cmd(ctx: commands.Context, member: discord.Member | None = None) -> None:
    target = member or ctx.author
    embed = discord.Embed(title=str(target), color=discord.Color.blurple())
    embed.add_field(name="ID", value=str(target.id))
    await ctx.send(embed=embed)


@bot.command(name="serverinfo", aliases=["si"])
async def serverinfo_cmd(ctx: commands.Context) -> None:
    if ctx.guild:
        embed = discord.Embed(title=ctx.guild.name, color=discord.Color.green())
        embed.add_field(name="Members", value=str(ctx.guild.member_count))
        await ctx.send(embed=embed)


# Slash commands
sec_slash = app_commands.Group(name="security", description="Security module controls")
mod_slash = app_commands.Group(name="mod", description="Moderation commands")
music_slash = app_commands.Group(name="music", description="Music commands")
count_slash = app_commands.Group(name="count", description="Counting controls")


@sec_slash.command(name="toggle", description="Toggle a security module")
async def slash_sec_toggle(interaction: discord.Interaction, module: str, enabled: bool) -> None:
    if not interaction.guild or module not in SECURITY_MODULES:
        await interaction.response.send_message("Invalid module.", ephemeral=True)
        return
    msg = await _set_module_core(interaction.guild, interaction.user, module, enabled)
    await interaction.response.send_message(msg)


@sec_slash.command(name="status", description="Show security status")
async def slash_sec_status(interaction: discord.Interaction) -> None:
    if not interaction.guild:
        return
    sec = bot.get_security(interaction.guild.id)
    await interaction.response.send_message(", ".join(f"{k}:{'ON' if sec.get(k) else 'OFF'}" for k in SECURITY_MODULES))


@mod_slash.command(name="ban", description="Ban a member")
async def slash_ban(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason") -> None:
    await member.ban(reason=reason)
    await interaction.response.send_message(f"Banned **{member}**.")


@mod_slash.command(name="unban", description="Unban a user by ID")
async def slash_unban(interaction: discord.Interaction, user_id: str, reason: str = "Unbanned") -> None:
    if interaction.guild and user_id.isdigit():
        await interaction.guild.unban(discord.Object(id=int(user_id)), reason=reason)
        await interaction.response.send_message(f"Unbanned `{user_id}`.")


@mod_slash.command(name="timeout", description="Timeout a member")
async def slash_timeout(interaction: discord.Interaction, member: discord.Member, minutes: int = 10) -> None:
    await member.timeout(discord.utils.utcnow() + timedelta(minutes=max(1, min(minutes, 40320))))
    await interaction.response.send_message(f"Timed out **{member}** for `{minutes}`m.")


@music_slash.command(name="play", description="Play a song")
async def slash_music_play(interaction: discord.Interaction, query: str) -> None:
    if not interaction.guild or not isinstance(interaction.user, discord.Member) or not interaction.user.voice or not interaction.user.voice.channel:
        await interaction.response.send_message("Join voice channel first.", ephemeral=True)
        return
    await interaction.response.defer()
    vc = interaction.guild.voice_client or await interaction.user.voice.channel.connect()
    if isinstance(vc, discord.VoiceClient) and vc.channel != interaction.user.voice.channel:
        await vc.move_to(interaction.user.voice.channel)
    track = await _extract_track(query)
    if not track:
        await interaction.followup.send("Not found.")
        return
    bot.music_queues.setdefault(interaction.guild.id, []).append(track)
    await interaction.followup.send(f"Queued: **{track['title']}**")
    if isinstance(vc, discord.VoiceClient) and not vc.is_playing() and not vc.is_paused() and interaction.channel:
        await _play_next(interaction.guild, interaction.channel)


@count_slash.command(name="status", description="Counting status")
async def slash_count_status(interaction: discord.Interaction) -> None:
    if not interaction.guild:
        return
    state = bot.get_counting(interaction.guild.id)
    await interaction.response.send_message(f"Current: `{state.get('current', 0)}`")


@bot.tree.command(name="ping", description="Bot latency")
async def slash_ping(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(f"Pong! `{round(bot.latency * 1000)}ms`")


@bot.tree.command(name="giveaway", description="Start a giveaway")
async def slash_giveaway(interaction: discord.Interaction, seconds: int, prize: str) -> None:
    if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
        return
    seconds = max(5, min(seconds, 604800))
    msg = await interaction.channel.send(f"GIVEAWAY: **{prize}** | React with 🎉 | Ends in `{seconds}s`")
    await msg.add_reaction("🎉")
    await interaction.response.send_message("Giveaway started.", ephemeral=True)
    if bot.pool:
        async with bot.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO giveaways (message_id, channel_id, guild_id, prize, ends_at, ended) VALUES ($1,$2,$3,$4,$5,FALSE)",
                msg.id,
                interaction.channel.id,
                interaction.guild.id,
                prize,
                time.time() + seconds,
            )


@bot.tree.command(name="ticketpanel", description="Send ticket panel")
async def slash_ticketpanel(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(embed=discord.Embed(title="Support Tickets", color=discord.Color.blurple()), view=TicketPanelView())


bot.tree.add_command(sec_slash)
bot.tree.add_command(mod_slash)
bot.tree.add_command(music_slash)
bot.tree.add_command(count_slash)


@bot.event
async def on_guild_channel_delete(channel: discord.abc.GuildChannel) -> None:
    guild = channel.guild
    sec = bot.get_security(guild.id)
    if not (sec.get("antinuke") or sec.get("antibetray")):
        return
    try:
        async for entry in guild.audit_logs(limit=1, action=discord.AuditLogAction.channel_delete):
            actor = entry.user
            if not actor or actor.id == bot.user.id or is_whitelisted(guild.id, actor.id, "manage_channels"):
                continue
            member = guild.get_member(actor.id)
            if member:
                try:
                    await member.ban(reason="AntiNuke/AntiBetray channel delete")
                except discord.Forbidden:
                    pass
            await bot.send_sec_log(guild, f"Channel delete `#{channel.name}` by {actor.mention}")
    except discord.Forbidden:
        pass


@bot.event
async def on_guild_role_delete(role: discord.Role) -> None:
    guild = role.guild
    sec = bot.get_security(guild.id)
    if not (sec.get("antinuke") or sec.get("antibetray")):
        return
    try:
        async for entry in guild.audit_logs(limit=1, action=discord.AuditLogAction.role_delete):
            actor = entry.user
            if not actor or actor.id == bot.user.id or is_whitelisted(guild.id, actor.id, "manage_roles"):
                continue
            member = guild.get_member(actor.id)
            if member:
                try:
                    await member.ban(reason="AntiNuke/AntiBetray role delete")
                except discord.Forbidden:
                    pass
            await bot.send_sec_log(guild, f"Role delete `@{role.name}` by {actor.mention}")
    except discord.Forbidden:
        pass


@bot.event
async def on_message_delete(message: discord.Message) -> None:
    if message.author.bot:
        return
    bot.snipes[message.channel.id] = {"content": message.content or "[embed/attachment]", "author": str(message.author)}
    if message.guild:
        state = bot.get_counting(message.guild.id)
        if state.get("channel_id") == message.channel.id and state.get("last_message_id") == message.id and state.get("current", 0) > 0:
            state["current"] = max(0, state["current"] - 1)
            state["last_user_id"] = state.get("prev_user_id")
            state["last_message_id"] = state.get("prev_message_id")
            state["prev_user_id"] = None
            state["prev_message_id"] = None
            await bot.save_counting(message.guild.id)
            try:
                await message.channel.send(f"Count deleted — `{state['current'] + 1}` can be entered again.", delete_after=8)
            except discord.HTTPException:
                pass


@bot.event
async def on_member_join(member: discord.Member) -> None:
    guild = member.guild
    sec = bot.get_security(guild.id)
    if sec.get("antibot") and member.bot and not is_whitelisted(guild.id, member.id, "manage_guild"):
        try:
            await member.ban(reason="AntiBot enabled")
            await bot.send_sec_log(guild, f"AntiBot banned {member}")
        except discord.Forbidden:
            pass
        return
    if sec.get("antiraid"):
        now = time.time()
        joins = [t for t in bot.raid_joins.get(guild.id, []) if now - t < 15] + [now]
        bot.raid_joins[guild.id] = joins
        if len(joins) >= 6:
            sec["panicmode"] = True
            await _apply_guild_lockdown(guild, True)
            await bot.save_security(guild.id)
            await bot.send_sec_log(guild, f"AntiRaid panicmode in **{guild.name}**")


@bot.event
async def on_message(message: discord.Message) -> None:
    if message.author.bot or not message.guild:
        return

    guild = message.guild
    sec = bot.get_security(guild.id)

    hp_id = sec.get("honeypot_channel_id")
    if sec.get("honeypot") and hp_id and message.channel.id == hp_id:
        if not is_whitelisted(guild.id, message.author.id, "administrator"):
            member = guild.get_member(message.author.id)
            if member:
                try:
                    await member.ban(reason="Triggered honeypot")
                    await bot.send_sec_log(guild, f"Honeypot banned {member}")
                except discord.Forbidden:
                    pass
        return

    if sec.get("automod") and not is_whitelisted(guild.id, message.author.id, "manage_messages"):
        if any(w in message.content.lower() for w in ("discord.gg/", "free nitro", "steam gift")):
            try:
                await message.delete()
                await bot.send_sec_log(guild, f"AutoMod deleted spam from {message.author.mention}")
            except discord.Forbidden:
                pass
            return

    if sec.get("verification") and message.author.id != OWNER_ID:
        role_id = sec.get("verified_role_id")
        if role_id and isinstance(message.author, discord.Member):
            if all(r.id != role_id for r in message.author.roles) and not message.content.startswith(DEFAULT_PREFIX + "verifypanel"):
                return

    cnt = bot.get_counting(guild.id)
    if cnt.get("channel_id") == message.channel.id:
        raw = message.content.strip()
        if raw.isdigit():
            num = int(raw)
            expected = cnt.get("current", 0) + 1
            if cnt.get("last_user_id") == message.author.id:
                try:
                    await message.delete()
                except discord.Forbidden:
                    pass
                await message.channel.send(f"{message.author.mention} repeat nahi kar sakta!", delete_after=5)
                return
            if num == expected:
                cnt["prev_user_id"] = cnt.get("last_user_id")
                cnt["prev_message_id"] = cnt.get("last_message_id")
                cnt["current"] = num
                cnt["last_user_id"] = message.author.id
                cnt["last_message_id"] = message.id
                await bot.save_counting(guild.id)
            else:
                try:
                    await message.delete()
                except discord.Forbidden:
                    pass
                await message.channel.send(f"{message.author.mention} galat number! `{expected}` likho.", delete_after=5)
        return

    content_stripped = message.content.strip()
    lower_stripped = content_stripped.lower()

    if message.author.id == OWNER_ID or (
        isinstance(message.author, discord.Member) and message.author.guild_permissions.administrator
    ):
        for trig in ("antinuke whitelist", "antinuke wl", "whitelist", "wl"):
            if lower_stripped.startswith(trig + " ") or lower_stripped.startswith(trig + "="):
                rest = content_stripped[len(trig):].lstrip("= ").strip()
                uid, perms = _parse_whitelist_args(rest)
                target = guild.get_member(uid) if uid else None
                if target:
                    current = set(bot.whitelists.get(guild.id, {}).get(target.id, set()))
                    if perms:
                        current.update(ALL_PERMISSIONS if "all" in perms else [p for p in perms if p in ALL_PERMISSIONS])
                        await bot.save_whitelist(guild.id, target.id, current)
                    await message.channel.send(f"Whitelist for {target.mention}:", view=PermissionWhitelistView(target, current))
                    return

    if message.content.startswith(DEFAULT_PREFIX):
        rest = message.content[len(DEFAULT_PREFIX):]
        cmd_name = rest.split(" ", 1)[0] if rest else ""
        if cmd_name and cmd_name != cmd_name.lower():
            return
        await bot.process_commands(message)
        return

    no_prefix_map = {
        "h": "h",
        "help": "h",
        "ping": "ping",
        "countstatus": "countstatus",
        "queue": "queue",
        "q": "queue",
        "skip": "skip",
        "s": "skip",
        "pause": "pause",
        "resume": "resume",
        "stop": "stop",
        "snipe": "snipe",
        "userinfo": "userinfo",
        "ui": "userinfo",
        "serverinfo": "serverinfo",
        "si": "serverinfo",
    }
    first_word = lower_stripped.split(" ", 1)[0] if lower_stripped else ""
    if first_word in no_prefix_map:
        message.content = f"{DEFAULT_PREFIX}{no_prefix_map[first_word]}{content_stripped[len(first_word):]}"
        await bot.process_commands(message)
        return

    await bot.process_commands(message)


async def main() -> None:
    if not TOKEN:
        raise RuntimeError("DISCORD_TOKEN is missing")
    bot.add_view(VerifyView())
    bot.add_view(TicketPanelView())
    bot.add_view(TicketControlView())
    async with bot:
        await bot.start(TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
