"""Powitania i pożegnania członków serwera (karta graficzna z avatarem)."""

from __future__ import annotations

import io
from pathlib import Path

import discord
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SERVER_NAME = "KOMUNIKACYJNI PASJONACI"
ACCENT = (255, 219, 0)  # #FFDB00

WELCOME_TEXT = (
    "Witamy {mention} na **" + SERVER_NAME + "**! Koniecznie przeczytaj regulamin "
    "oraz zweryfikuj się aby uzyskać dostęp do reszty serwera!"
)
GOODBYE_TEXT = "**{name}** właśnie zdezerterował!"

FONTS_DIR = Path(__file__).with_name("fonts")
CARD_W, CARD_H = 1000, 500
AVATAR = 230


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(str(FONTS_DIR / name), size)
    except OSError:
        return ImageFont.load_default(size)


def _fit(draw: ImageDraw.ImageDraw, text: str, size: int, bold: bool, max_w: int):
    """Zmniejsza czcionkę, aż tekst zmieści się w max_w."""
    while size > 14:
        font = _font(size, bold)
        if draw.textlength(text, font=font) <= max_w:
            return font
        size -= 2
    return _font(size, bold)


def render_card(avatar_png: bytes, line1: str, line2: str) -> bytes:
    """Karta jak u MEE6: okrągły avatar z żółtą obwódką i dwie linie tekstu."""
    card = Image.new("RGB", (CARD_W, CARD_H), (12, 12, 14))
    draw = ImageDraw.Draw(card)
    # subtelny żółty pasek u dołu
    draw.rectangle([0, CARD_H - 8, CARD_W, CARD_H], fill=ACCENT)

    # avatar w kółku
    try:
        av = Image.open(io.BytesIO(avatar_png)).convert("RGBA").resize((AVATAR, AVATAR), Image.LANCZOS)
    except Exception:  # noqa: BLE001 – brak/uszkodzony avatar → szare kółko
        av = Image.new("RGBA", (AVATAR, AVATAR), (88, 101, 242, 255))
    scale = 4  # antyaliasing maski
    mask = Image.new("L", (AVATAR * scale, AVATAR * scale), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, AVATAR * scale, AVATAR * scale], fill=255)
    mask = mask.resize((AVATAR, AVATAR), Image.LANCZOS)

    ring = 8
    cx, top = CARD_W // 2, 48
    ring_box = [cx - AVATAR // 2 - ring, top - ring, cx + AVATAR // 2 + ring, top + AVATAR + ring]
    glow = Image.new("RGBA", card.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([b + d for b, d in zip(ring_box, (-6, -6, 6, 6))], fill=ACCENT + (90,))
    glow = glow.filter(ImageFilter.GaussianBlur(12))
    card.paste(glow, (0, 0), glow)
    draw.ellipse(ring_box, fill=ACCENT)
    card.paste(av, (cx - AVATAR // 2, top), mask)

    f1 = _fit(draw, line1, 48, True, CARD_W - 80)
    f2 = _font(32)
    y1 = top + AVATAR + ring + 36
    draw.text((cx, y1), line1, font=f1, fill=(255, 255, 255), anchor="mt")
    draw.text((cx, y1 + 68), line2, font=f2, fill=(170, 170, 178), anchor="mt")

    out = io.BytesIO()
    card.save(out, format="PNG", optimize=True)
    return out.getvalue()


async def avatar_bytes(member: discord.abc.User) -> bytes:
    try:
        return await member.display_avatar.replace(size=256, format="png").read()
    except Exception:  # noqa: BLE001
        return b""


async def welcome_payload(member: discord.Member) -> dict:
    count = member.guild.member_count or len(member.guild.members)
    png = render_card(
        await avatar_bytes(member),
        f"{member.display_name} dołączył(a) do serwera",
        f"Członek #{count}",
    )
    # Obrazek w embedzie (jak MEE6): mniejszy i z odstępem od lewej krawędzi.
    embed = discord.Embed(color=discord.Color.from_rgb(*ACCENT))
    embed.set_image(url="attachment://powitanie.png")
    return {
        "content": WELCOME_TEXT.format(mention=member.mention),
        "embed": embed,
        "file": discord.File(io.BytesIO(png), filename="powitanie.png"),
        "allowed_mentions": discord.AllowedMentions(users=True, roles=False, everyone=False),
    }


def goodbye_payload(member: discord.abc.User) -> dict:
    name = discord.utils.escape_markdown(member.name)
    return {
        "content": GOODBYE_TEXT.format(name=name),
        "allowed_mentions": discord.AllowedMentions.none(),
    }
