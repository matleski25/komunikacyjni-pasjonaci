"""KOMUNIKACYJNI PASJONACI – bot Discord publikujący komunikaty z rj.transportgzm.pl"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

import scraper
from embeds import BOT_NAME, build_embeds

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "")
DEFAULT_CHANNEL_ID = int(os.getenv("CHANNEL_ID", "0") or 0)
CHECK_MINUTES = float(os.getenv("CHECK_INTERVAL_MINUTES", "5"))
POST_UPDATES = os.getenv("POST_UPDATES", "true").lower() in ("1", "true", "tak", "yes")
PING_ROLE_ID = int(os.getenv("PING_ROLE_ID", "0") or 0)
STATE_FILE = Path(os.getenv("STATE_FILE", Path(__file__).with_name("state.json")))

log = logging.getLogger("komunikacyjni")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


# --------------------------------------------------------------------------- stan


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text("utf-8"))
        except json.JSONDecodeError:
            log.warning("Uszkodzony %s – zaczynam od nowa", STATE_FILE)
    return {"seen": {}, "channels": {}, "initialized": False}


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(STATE_FILE)


# --------------------------------------------------------------------------- bot


class KomunikacyjniBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=discord.Intents.default())
        self.state = load_state()
        self.http_session: aiohttp.ClientSession | None = None
        self.check_lock = asyncio.Lock()

    async def setup_hook(self):
        self.http_session = aiohttp.ClientSession(trust_env=True)
        self.tree.add_command(ostatnie)
        self.tree.add_command(komunikat)
        self.tree.add_command(ustaw_kanal)
        self.tree.add_command(sprawdz)
        self.tree.add_command(diagnoza)
        self.tree.on_error = on_command_error
        await self.tree.sync()
        self.checker.change_interval(minutes=CHECK_MINUTES)
        self.checker.start()

    async def close(self):
        if self.http_session:
            await self.http_session.close()
        await super().close()

    async def connectivity_report(self) -> str:
        """Sprawdza, czy z serwera da się połączyć z różnymi stronami (diagnoza hostingu)."""
        targets = [
            ("Google", "https://www.google.com/"),
            ("GitHub", "https://github.com/"),
            ("ZTM https", scraper.NEWS_URL),
            ("ZTM http", scraper.NEWS_URL.replace("https://", "http://")),
        ]
        lines = []
        for name, url in targets:
            start = asyncio.get_running_loop().time()
            try:
                async with self.http_session.get(url, headers=scraper.HEADERS,
                                                 timeout=aiohttp.ClientTimeout(total=15)) as r:
                    ms = (asyncio.get_running_loop().time() - start) * 1000
                    lines.append(f"✅ {name}: HTTP {r.status} ({ms:.0f} ms)")
            except asyncio.TimeoutError:
                lines.append(f"❌ {name}: brak odpowiedzi w 15 s")
            except Exception as e:  # noqa: BLE001
                lines.append(f"❌ {name}: {type(e).__name__}: {e}")
        return "\n".join(lines)

    async def on_ready(self):
        log.info("Zalogowano jako %s (%s)", self.user, self.user.id)
        log.info("Test połączenia:\n%s", await self.connectivity_report())
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching, name="komunikaty ZTM 🚋"))

    # --- kanały docelowe

    def target_channels(self) -> list[discord.abc.Messageable]:
        ids = {int(c) for c in self.state.get("channels", {}).values()}
        if not ids and DEFAULT_CHANNEL_ID:
            ids.add(DEFAULT_CHANNEL_ID)
        out = []
        for cid in ids:
            ch = self.get_channel(cid)
            if ch is None:
                log.warning("Nie widzę kanału %s – sprawdź ID i uprawnienia bota", cid)
            else:
                out.append(ch)
        return out

    async def publish(self, detail: scraper.NewsDetail, updated: bool) -> None:
        embeds = build_embeds(detail, updated)
        content = f"<@&{PING_ROLE_ID}>" if PING_ROLE_ID else None
        for ch in self.target_channels():
            try:
                await ch.send(content=content, embeds=embeds)
            except discord.HTTPException as e:
                log.error("Nie udało się wysłać na %s: %s", ch, e)

    # --- sprawdzanie strony

    async def check_news(self) -> int:
        """Zwraca liczbę opublikowanych komunikatów."""
        async with self.check_lock:
            items = await scraper.get_news_list(self.http_session)
            seen: dict = self.state.setdefault("seen", {})

            if not self.state.get("initialized"):
                # Pierwsze uruchomienie: zapamiętaj obecne komunikaty, nie spamuj kanału.
                for it in items:
                    seen[it.id] = it.dates
                self.state["initialized"] = True
                save_state(self.state)
                log.info("Pierwsze uruchomienie – zapamiętano %d komunikatów", len(items))
                return 0

            posted = 0
            # od najstarszych, żeby na kanale była właściwa kolejność
            for it in reversed(items):
                is_new = it.id not in seen
                is_updated = not is_new and POST_UPDATES and seen[it.id] != it.dates
                if not (is_new or is_updated):
                    continue
                try:
                    detail = await scraper.get_news_detail(self.http_session, it.url)
                except Exception as e:  # noqa: BLE001
                    log.error("Błąd pobierania %s: %s", it.url, e)
                    continue
                if not detail.dates and it.dates:
                    detail.dates = [it.dates]
                await self.publish(detail, updated=is_updated)
                seen[it.id] = it.dates
                save_state(self.state)
                posted += 1
                await asyncio.sleep(1)
            return posted

    @tasks.loop(minutes=5)
    async def checker(self):
        try:
            n = await self.check_news()
            if n:
                log.info("Opublikowano %d komunikat(ów)", n)
        except Exception as e:  # noqa: BLE001
            log.exception("Błąd sprawdzania strony: %s", e)

    @checker.before_loop
    async def _wait_ready(self):
        await self.wait_until_ready()


bot = KomunikacyjniBot()


# --------------------------------------------------------------------------- komendy


@app_commands.command(name="ostatnie", description="Pokaż najnowsze komunikaty ZTM")
@app_commands.describe(ile="Ile komunikatów pokazać (1–5)")
async def ostatnie(interaction: discord.Interaction, ile: app_commands.Range[int, 1, 5] = 3):
    await interaction.response.defer(thinking=True)
    items = await scraper.get_news_list(bot.http_session)
    items.sort(key=lambda i: int(i.id), reverse=True)
    embeds: list[discord.Embed] = []
    for it in items[:ile]:
        detail = await scraper.get_news_detail(bot.http_session, it.url)
        embeds.append(build_embeds(detail)[0])
    await interaction.followup.send(embeds=embeds)


@app_commands.command(name="komunikat", description="Pokaż komunikat o podanym numerze (z adresu /v2/news/i/<nr>/)")
@app_commands.describe(numer="Numer komunikatu, np. 3762")
async def komunikat(interaction: discord.Interaction, numer: int):
    await interaction.response.defer(thinking=True)
    url = f"{scraper.BASE_URL}/v2/news/i/{numer}/"
    detail = await scraper.get_news_detail(bot.http_session, url)
    await interaction.followup.send(embeds=build_embeds(detail))


@app_commands.command(name="ustaw-kanal", description="Ustaw kanał, na który bot wysyła nowe komunikaty")
@app_commands.describe(kanal="Kanał tekstowy na komunikaty")
@app_commands.default_permissions(manage_guild=True)
@app_commands.guild_only()
async def ustaw_kanal(interaction: discord.Interaction, kanal: discord.TextChannel):
    bot.state.setdefault("channels", {})[str(interaction.guild_id)] = kanal.id
    save_state(bot.state)
    await interaction.response.send_message(f"✅ Nowe komunikaty będą wysyłane na {kanal.mention}.", ephemeral=True)


@app_commands.command(name="sprawdz", description="Sprawdź od razu, czy są nowe komunikaty")
@app_commands.default_permissions(manage_guild=True)
async def sprawdz(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True, thinking=True)
    n = await bot.check_news()
    await interaction.followup.send(f"Gotowe – nowych/zaktualizowanych komunikatów: **{n}**.", ephemeral=True)


@app_commands.command(name="diagnoza", description="Sprawdź, czy serwer bota łączy się ze stroną ZTM")
@app_commands.default_permissions(manage_guild=True)
async def diagnoza(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True, thinking=True)
    await interaction.followup.send(await bot.connectivity_report(), ephemeral=True)


async def on_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    """Każdy błąd komendy kończy się odpowiedzią, a nie wiecznym „bot myśli…”."""
    cause = getattr(error, "original", error)
    if isinstance(cause, scraper.FetchError):
        msg = f"⚠️ Nie udało się pobrać komunikatu: {cause}"
    elif isinstance(error, app_commands.MissingPermissions):
        msg = "⛔ Nie masz uprawnień do tej komendy."
    else:
        msg = f"⚠️ Wystąpił błąd: `{type(cause).__name__}: {cause}`"
    log.error("Błąd komendy /%s: %r", interaction.command.name if interaction.command else "?", cause,
              exc_info=cause)
    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except discord.HTTPException:
        pass


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Brak DISCORD_TOKEN – uzupełnij plik .env (patrz .env.example)")
    bot.run(TOKEN, log_handler=None)
