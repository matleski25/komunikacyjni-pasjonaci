"""Jednorazowe sprawdzenie komunikatów ZTM i wysłanie nowych przez webhook Discord.

Uruchamiane cyklicznie przez GitHub Actions (.github/workflows/komunikaty.yml),
ale działa też lokalnie:

    DISCORD_WEBHOOK_URL=... python webhook_run.py            # sprawdź nowe
    DISCORD_WEBHOOK_URL=... python webhook_run.py --numer 3784  # wyślij konkretny
    python webhook_run.py --numer 3784                        # bez webhooka: podgląd w konsoli

Stan (wysłane komunikaty) zapisywany jest w state.json obok skryptu.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import os
import sys
from pathlib import Path

import aiohttp
import discord

import scraper
from embeds import BOT_NAME, build_embeds

WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
POST_UPDATES = os.getenv("POST_UPDATES", "true").lower() in ("1", "true", "tak", "yes")
PING_ROLE_ID = (os.getenv("PING_ROLE_ID") or "").strip()
AVATAR_URL = (os.getenv("AVATAR_URL") or "").strip() or None
STATE_FILE = Path(os.getenv("STATE_FILE", Path(__file__).with_name("state.json")))
MAX_POSTS_PER_RUN = 10  # bezpiecznik przed zasypaniem kanału

log = logging.getLogger("komunikacyjni")
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text("utf-8"))
        except json.JSONDecodeError:
            log.warning("Uszkodzony %s – zaczynam od nowa", STATE_FILE)
    return {"seen": {}, "initialized": False}


def save_state(state: dict) -> None:
    data = {"seen": dict(sorted(state["seen"].items(), key=lambda kv: int(kv[0]))),
            "initialized": state.get("initialized", False)}
    STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")


async def download_images(session: aiohttp.ClientSession, urls: list[str]) -> list[discord.File]:
    """Pobiera grafiki i dołącza je jako pliki – wtedy Discord pokaże je nawet,
    gdyby sam nie mógł dostać się do strony ZTM."""
    files = []
    for i, url in enumerate(urls[:4], start=1):
        try:
            async with session.get(url, headers=scraper.HEADERS,
                                   timeout=aiohttp.ClientTimeout(total=30)) as r:
                r.raise_for_status()
                data = await r.read()
        except Exception as e:  # noqa: BLE001
            log.warning("Nie pobrano grafiki %s: %s", url, e)
            continue
        if len(data) > 20 * 1024 * 1024:
            log.warning("Grafika za duża (%d B): %s", len(data), url)
            continue
        ext = url.rsplit(".", 1)[-1].split("?")[0].lower()
        ext = ext if ext in ("png", "jpg", "jpeg", "gif", "webp") else "png"
        files.append(discord.File(io.BytesIO(data), filename=f"grafika{i}.{ext}"))
    return files


async def send(session: aiohttp.ClientSession, detail: scraper.NewsDetail, updated: bool) -> None:
    files = await download_images(session, detail.images)
    if files:
        embeds = build_embeds(detail, updated, image_urls=[f"attachment://{f.filename}" for f in files])
    else:
        embeds = build_embeds(detail, updated)

    if not WEBHOOK_URL:
        print("\n===== PODGLĄD (brak DISCORD_WEBHOOK_URL) =====")
        for e in embeds:
            print(json.dumps(e.to_dict(), ensure_ascii=False, indent=2))
        print("Grafiki:", [f.filename for f in files])
        return

    webhook = discord.Webhook.from_url(WEBHOOK_URL, session=session)
    await webhook.send(
        content=f"<@&{PING_ROLE_ID}>" if PING_ROLE_ID else discord.utils.MISSING,
        embeds=embeds,
        files=files or discord.utils.MISSING,
        username=BOT_NAME,
        avatar_url=AVATAR_URL or discord.utils.MISSING,
        allowed_mentions=discord.AllowedMentions(roles=True),
        wait=True,
    )
    log.info("Wysłano: [%s] %s", detail.id, detail.title)


async def run_check(session: aiohttp.ClientSession) -> int:
    state = load_state()
    seen: dict = state.setdefault("seen", {})
    items = await scraper.get_news_list(session)
    log.info("Na stronie jest %d komunikatów", len(items))

    if not state.get("initialized"):
        for it in items:
            seen[it.id] = it.dates
        state["initialized"] = True
        save_state(state)
        log.info("Pierwsze uruchomienie – zapamiętano %d komunikatów, nic nie wysłano", len(items))
        return 0

    if not WEBHOOK_URL:
        log.warning("Brak DISCORD_WEBHOOK_URL – nic nie wysyłam (nowe komunikaty poczekają na webhook)")
        return 0

    posted = 0
    for it in reversed(items):  # od najstarszych
        is_new = it.id not in seen
        is_updated = not is_new and POST_UPDATES and seen[it.id] != it.dates
        if not (is_new or is_updated):
            continue
        if posted >= MAX_POSTS_PER_RUN:
            log.warning("Osiągnięto limit %d wiadomości – reszta w następnym uruchomieniu", MAX_POSTS_PER_RUN)
            break
        detail = await scraper.get_news_detail(session, it.url)
        if not detail.dates and it.dates:
            detail.dates = [it.dates]
        await send(session, detail, updated=is_updated)
        seen[it.id] = it.dates
        save_state(state)  # zapis po każdym, żeby błąd w połowie nie dał duplikatów
        posted += 1
        await asyncio.sleep(1)

    save_state(state)
    log.info("Opublikowano: %d", posted)
    return posted


async def main() -> int:
    if WEBHOOK_URL and not WEBHOOK_URL.startswith("https://"):
        log.error("DISCORD_WEBHOOK_URL musi zaczynać się od https:// – skopiuj cały adres webhooka")
        return 1
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--numer", type=int, help="wyślij konkretny komunikat (numer z adresu /v2/news/i/<nr>/)")
    args = parser.parse_args()

    async with aiohttp.ClientSession(trust_env=True) as session:
        try:
            if args.numer:
                detail = await scraper.get_news_detail(session, f"{scraper.BASE_URL}/v2/news/i/{args.numer}/")
                await send(session, detail, updated=False)
            else:
                await run_check(session)
        except scraper.FetchError as e:
            log.error("Nie udało się pobrać strony ZTM: %s", e)
            return 1
        except ValueError as e:
            log.error("Nieprawidłowy adres webhooka – skopiuj go ponownie z Discorda (%s)", e)
            return 1
        except discord.HTTPException as e:
            log.error("Discord odrzucił wiadomość (sprawdź adres webhooka): %s", e)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
