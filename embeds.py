"""Budowanie embedów Discord z komunikatów ZTM (wspólne dla bota i webhooka)."""

from __future__ import annotations

from datetime import datetime, timezone

import discord

import scraper

BOT_NAME = "KOMUNIKACYJNI PASJONACI"
EMBED_COLOR = discord.Color(0xFFDB00)
SOURCE_ICON = "https://rj.transportgzm.pl/static/pygoweb/images/logo_icon.png"



def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def _lines_field(lines: list[str]) -> str:
    return _cut(" ".join(f"`{l}`" for l in lines), 1024)


def build_embeds(detail: scraper.NewsDetail, updated: bool = False,
                 image_urls: list[str] | None = None) -> list[discord.Embed]:
    """image_urls pozwala podmienić adresy grafik (np. na "attachment://obraz1.png")."""
    images = detail.images if image_urls is None else image_urls
    title = ("🔄 Aktualizacja: " if updated else "📢 ") + detail.title
    description = ""
    if detail.lead:
        description += f"> **{_cut(detail.lead, 400)}**\n\n"
    description += scraper.summarize(detail, limit=1800) or "*Szczegóły pod linkiem w tytule.*"

    embed = discord.Embed(
        title=_cut(title, 256),
        url=detail.url,
        description=_cut(description, 4096),
        color=EMBED_COLOR,
        timestamp=datetime.now(timezone.utc),
    )
    embed.set_author(name=BOT_NAME)

    if detail.dates:
        embed.add_field(name="📅 Termin", value=_cut("\n".join(detail.dates), 1024), inline=False)
    if detail.tram_lines:
        embed.add_field(name="🚋 Tramwaje", value=_lines_field(detail.tram_lines), inline=False)
    if detail.bus_lines:
        embed.add_field(name="🚌 Autobusy", value=_lines_field(detail.bus_lines), inline=False)
    if detail.other_lines:
        embed.add_field(name="🚎 Inne linie", value=_lines_field(detail.other_lines), inline=False)
    if detail.attachments:
        links = "\n".join(f"[{_cut(n, 80)}]({u})" for n, u in detail.attachments[:5])
        embed.add_field(name="📎 Załączniki", value=_cut(links, 1024), inline=False)

    embed.set_footer(text="Źródło: rj.transportgzm.pl • Komunikaty ZTM", icon_url=SOURCE_ICON)

    embeds = [embed]
    if images:
        embed.set_image(url=images[0])
        # Kolejne grafiki: embedy z tym samym URL tworzą na Discordzie galerię (max 4).
        for img in images[1:4]:
            extra = discord.Embed(url=detail.url, color=EMBED_COLOR)
            extra.set_image(url=img)
            embeds.append(extra)
    return embeds
