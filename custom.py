"""Własne embedy (/embed, /edytuj-embed) i role za reakcje (/reakcja-rola, /usun-reakcja-rola, /reakcje)."""

from __future__ import annotations

import logging
import re
from typing import Callable

import discord
from discord import app_commands

DEFAULT_COLOR = 0xFFDB00
log = logging.getLogger("komunikacyjni")
LINK_RE = re.compile(r"discord(?:app)?\.com/channels/(\d+)/(\d+)/(\d+)")

# Ustawiane przez bot.py: dostęp do stanu i jego zapis.
get_state: Callable[[], dict] = lambda: {}
save_state: Callable[[dict], None] = lambda s: None


# --------------------------------------------------------------------------- pomocnicze


def parse_color(text: str | None) -> int:
    text = (text or "").strip().lstrip("#")
    if not text:
        return DEFAULT_COLOR
    if not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        raise ValueError("Kolor podaj jako 6 znaków HEX, np. `FFDB00` albo `#FFDB00`.")
    return int(text, 16)


def emoji_key(emoji: discord.PartialEmoji | str) -> str:
    """Wspólny klucz dla emoji: ID dla własnych emoji serwera, sam znak dla zwykłych."""
    if isinstance(emoji, str):
        emoji = discord.PartialEmoji.from_str(emoji.strip())
    if emoji.id:
        return str(emoji.id)
    return (emoji.name or "").replace("️", "")


async def resolve_message(interaction: discord.Interaction, ref: str) -> discord.Message:
    """Wiadomość z linku (PPM → Kopiuj link do wiadomości) albo z samego ID na bieżącym kanale."""
    ref = ref.strip()
    m = LINK_RE.search(ref)
    if m:
        guild_id, channel_id, message_id = map(int, m.groups())
        if guild_id != interaction.guild_id:
            raise ValueError("Ta wiadomość jest z innego serwera.")
    elif ref.isdigit():
        channel_id, message_id = interaction.channel_id, int(ref)
    else:
        raise ValueError("Podaj link do wiadomości (PPM na wiadomość → **Kopiuj link do wiadomości**) albo jej ID.")
    channel = interaction.guild.get_channel_or_thread(channel_id)
    if channel is None:
        try:
            channel = await interaction.guild.fetch_channel(channel_id)
        except discord.HTTPException:
            raise ValueError("Bot nie widzi kanału z tą wiadomością.") from None
    try:
        return await channel.fetch_message(message_id)
    except discord.NotFound:
        raise ValueError("Nie znalazłem tej wiadomości.") from None
    except discord.Forbidden:
        raise ValueError(f"Bot nie ma dostępu do historii kanału {channel.mention}.") from None


def build_embed(title: str, body: str, color: str, image: str, footer: str) -> discord.Embed:
    if not (title.strip() or body.strip() or image.strip()):
        raise ValueError("Embed musi mieć przynajmniej tytuł, treść albo obrazek.")
    embed = discord.Embed(title=title.strip() or None, description=body.strip() or None, color=parse_color(color))
    if image.strip():
        if not image.strip().startswith(("http://", "https://")):
            raise ValueError("Link do obrazka musi zaczynać się od `https://`.")
        embed.set_image(url=image.strip())
    if footer.strip():
        embed.set_footer(text=footer.strip())
    return embed


# --------------------------------------------------------------------------- okienko embeda


class EmbedModal(discord.ui.Modal):
    def __init__(self, target: discord.abc.Messageable | None = None,
                 edit: discord.Message | None = None):
        super().__init__(title="Edytuj embed" if edit else "Nowy embed", timeout=900)
        self.target, self.edit = target, edit
        old = edit.embeds[0] if edit and edit.embeds else None
        self.title_in = discord.ui.TextInput(label="Tytuł", required=False, max_length=256,
                                             default=old.title if old else None)
        self.body_in = discord.ui.TextInput(
            label="Treść", style=discord.TextStyle.paragraph,
            placeholder="Działa **pogrubienie**, *kursywa*, [link](https://…), Enter = nowa linia",
            required=False, max_length=4000, default=old.description if old else None)
        self.color_in = discord.ui.TextInput(
            label="Kolor paska (HEX)", required=False, max_length=7, placeholder="FFDB00",
            default=(f"{old.color.value:06X}" if old and old.color else "FFDB00"))
        self.image_in = discord.ui.TextInput(label="Link do obrazka (opcjonalnie)", required=False, max_length=500,
                                             default=old.image.url if old and old.image else None)
        self.footer_in = discord.ui.TextInput(label="Stopka (opcjonalnie)", required=False, max_length=2048,
                                              default=old.footer.text if old and old.footer else None)
        for item in (self.title_in, self.body_in, self.color_in, self.image_in, self.footer_in):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            embed = build_embed(self.title_in.value, self.body_in.value, self.color_in.value,
                                self.image_in.value, self.footer_in.value)
        except ValueError as e:
            await interaction.response.send_message(f"⚠️ {e}", ephemeral=True)
            return
        try:
            if self.edit:
                msg = await self.edit.edit(embed=embed)
                await interaction.response.send_message(f"✅ Zaktualizowano: {msg.jump_url}", ephemeral=True)
            else:
                msg = await self.target.send(embed=embed)
                await interaction.response.send_message(
                    f"✅ Wysłano: {msg.jump_url}\n"
                    f"Żeby dodać rolę za reakcję: `/reakcja-rola wiadomosc:{msg.jump_url} emoji:✅ rola:@Rola`",
                    ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message(
                "⛔ Bot nie może pisać na tym kanale (brak uprawnień Wysyłanie wiadomości / Osadzanie linków).",
                ephemeral=True)
        except discord.HTTPException as e:
            await interaction.response.send_message(f"⚠️ Discord odrzucił embed: {e.text}", ephemeral=True)


# --------------------------------------------------------------------------- komendy embedów


@app_commands.command(name="embed", description="Napisz i wyślij własny embed")
@app_commands.rename(nazwa="nazwa", tresc="treść", kolor="kolor", obrazek="obrazek", stopka="stopka", kanal="kanał")
@app_commands.describe(
    nazwa="Pogrubiony napis na samej górze embeda",
    tresc="Treść embeda. Nowa linia: wpisz \\n  (np. Linia 1\\nLinia 2)",
    kolor="Kolor paska po lewej w HEX, np. FFDB00 (domyślnie żółty)",
    obrazek="Link do obrazka pod treścią (https://…)",
    stopka="Mały napis na dole embeda",
    kanal="Kanał, na który wysłać (domyślnie ten, na którym piszesz)",
)
@app_commands.default_permissions(manage_messages=True)
@app_commands.guild_only()
async def embed_cmd(interaction: discord.Interaction, nazwa: str | None = None, tresc: str | None = None,
                    kolor: str | None = None, obrazek: str | None = None, stopka: str | None = None,
                    kanal: discord.TextChannel | None = None):
    target = kanal or interaction.channel
    if not (nazwa or tresc or obrazek):
        # bez nazwy i treści: okienko z wielolinijkowym polem treści
        await interaction.response.send_modal(EmbedModal(target=target))
        return
    body = (tresc or "").replace("\\n", "\n")
    embed = build_embed(nazwa or "", body, kolor or "", obrazek or "", stopka or "")
    try:
        msg = await target.send(embed=embed)
    except discord.Forbidden:
        raise ValueError(f"Bot nie może pisać na {target.mention} (brak uprawnień Wysyłanie wiadomości / "
                         "Osadzanie linków).") from None
    await interaction.response.send_message(
        f"✅ Wysłano: {msg.jump_url}\n"
        f"Żeby dodać rolę za reakcję: `/reakcja-rola wiadomosc:{msg.jump_url} emoji:✅ rola:@Rola`",
        ephemeral=True)


@app_commands.command(name="edytuj-embed", description="Popraw embed wysłany wcześniej przez bota")
@app_commands.describe(wiadomosc="Link do wiadomości z embedem (PPM → Kopiuj link do wiadomości)")
@app_commands.default_permissions(manage_messages=True)
@app_commands.guild_only()
async def edytuj_embed(interaction: discord.Interaction, wiadomosc: str):
    msg = await resolve_message(interaction, wiadomosc)
    if msg.author.id != interaction.client.user.id:
        raise ValueError("Mogę edytować tylko wiadomości wysłane przeze mnie.")
    await interaction.response.send_modal(EmbedModal(edit=msg))


# --------------------------------------------------------------------------- role za reakcje


def _rr() -> dict:
    return get_state().setdefault("reaction_roles", {})


@app_commands.command(name="reakcja-rola", description="Kliknięcie reakcji pod wiadomością daje rolę")
@app_commands.describe(wiadomosc="Link do wiadomości (PPM → Kopiuj link do wiadomości)",
                       emoji="Emoji reakcji, np. ✅ albo emoji z serwera",
                       rola="Rola, którą dostanie osoba klikająca reakcję",
                       znika="Tak = reakcja użytkownika od razu znika (zostaje tylko bota); "
                             "kolejne kliknięcie zabiera rolę")
@app_commands.choices(znika=[app_commands.Choice(name="Tak – reakcja znika", value=1),
                             app_commands.Choice(name="Nie – reakcja zostaje (domyślnie)", value=0)])
@app_commands.default_permissions(manage_roles=True)
@app_commands.guild_only()
async def reakcja_rola(interaction: discord.Interaction, wiadomosc: str, emoji: str, rola: discord.Role,
                       znika: app_commands.Choice[int] | None = None):
    clear = bool(znika and znika.value)
    await interaction.response.defer(ephemeral=True, thinking=True)
    me = interaction.guild.me
    if rola.is_default() or rola.managed:
        raise ValueError("Tej roli nie da się nadawać (to @everyone albo rola bota/integracji).")
    if not me.guild_permissions.manage_roles:
        raise ValueError("Bot nie ma uprawnienia **Zarządzanie rolami**.")
    if rola >= me.top_role:
        raise ValueError(f"Rola {rola.mention} jest wyżej niż rola bota. W Ustawieniach serwera → Role "
                         f"przeciągnij rolę bota **nad** {rola.mention}.")
    if isinstance(interaction.user, discord.Member) and rola >= interaction.user.top_role \
            and interaction.user != interaction.guild.owner:
        raise ValueError("Nie możesz przypisać roli wyższej lub równej twojej najwyższej roli.")
    if clear and not me.guild_permissions.manage_messages:
        raise ValueError("Do opcji „znika” bot potrzebuje uprawnienia **Zarządzanie wiadomościami** "
                         "(żeby usuwać reakcje użytkowników).")

    msg = await resolve_message(interaction, wiadomosc)
    try:
        partial = discord.PartialEmoji.from_str(emoji.strip())
        await msg.add_reaction(partial)
    except discord.HTTPException:
        raise ValueError("Nie mogę dodać tej reakcji. Użyj zwykłego emoji (np. ✅) albo emoji z **tego** serwera.") \
            from None

    _rr().setdefault(str(msg.id), {})[emoji_key(partial)] = {"role": rola.id, "emoji": str(partial),
                                                             "guild": interaction.guild_id, "clear": clear}
    save_state(get_state())
    how = ("Reakcja użytkownika od razu znika; kolejne kliknięcie zabiera rolę." if clear
           else "Odkliknięcie zabiera rolę.")
    await interaction.followup.send(
        f"✅ Kto kliknie {partial} pod {msg.jump_url}, dostanie rolę {rola.mention}. {how}", ephemeral=True)


@app_commands.command(name="usun-reakcja-rola", description="Usuń rolę przypisaną do reakcji")
@app_commands.describe(wiadomosc="Link do wiadomości", emoji="Emoji, które ma przestać dawać rolę")
@app_commands.default_permissions(manage_roles=True)
@app_commands.guild_only()
async def usun_reakcja_rola(interaction: discord.Interaction, wiadomosc: str, emoji: str):
    await interaction.response.defer(ephemeral=True, thinking=True)
    msg = await resolve_message(interaction, wiadomosc)
    entries = _rr().get(str(msg.id), {})
    key = emoji_key(emoji)
    if key not in entries:
        raise ValueError("Pod tą wiadomością to emoji nie daje żadnej roli.")
    entry = entries.pop(key)
    if not entries:
        _rr().pop(str(msg.id), None)
    save_state(get_state())
    try:
        await msg.clear_reaction(entry["emoji"])
    except discord.HTTPException:
        pass  # brak uprawnienia Zarządzanie wiadomościami – reakcja zostaje, ale już nic nie daje
    await interaction.followup.send(f"🗑️ Usunięto: {entry['emoji']} → <@&{entry['role']}>.", ephemeral=True)


@app_commands.command(name="reakcje", description="Lista ról za reakcje na tym serwerze")
@app_commands.default_permissions(manage_roles=True)
@app_commands.guild_only()
async def reakcje(interaction: discord.Interaction):
    lines = []
    for msg_id, entries in _rr().items():
        for e in entries.values():
            if e.get("guild", interaction.guild_id) == interaction.guild_id:
                lines.append(f"{e['emoji']} → <@&{e['role']}> (wiadomość `{msg_id}`)"
                             + (" · znika" if e.get("clear") else ""))
    text = "\n".join(lines) or "Brak ustawionych ról za reakcje."
    await interaction.response.send_message(text[:2000], ephemeral=True,
                                            allowed_mentions=discord.AllowedMentions.none())


COMMANDS = (embed_cmd, edytuj_embed, reakcja_rola, usun_reakcja_rola, reakcje)


# --------------------------------------------------------------------------- obsługa kliknięć


async def handle_reaction(client: discord.Client, payload: discord.RawReactionActionEvent, add: bool) -> None:
    if payload.guild_id is None or payload.user_id == client.user.id:
        return
    entry = _rr().get(str(payload.message_id), {}).get(emoji_key(payload.emoji))
    if not entry:
        return
    clear = entry.get("clear", False)
    if clear and not add:
        return  # to bot usunął reakcję użytkownika – nic nie zmieniamy
    guild = client.get_guild(payload.guild_id)
    if guild is None:
        return
    role = guild.get_role(entry["role"])
    if role is None:
        return
    member = payload.member if add else None
    if member is None:
        member = guild.get_member(payload.user_id)
        if member is None:
            try:
                member = await guild.fetch_member(payload.user_id)
            except discord.HTTPException:
                return
    if member.bot:
        return
    if clear:
        # usuń reakcję użytkownika, żeby została tylko reakcja bota
        channel = guild.get_channel_or_thread(payload.channel_id)
        if channel is not None:
            try:
                await channel.get_partial_message(payload.message_id).remove_reaction(payload.emoji, member)
            except discord.HTTPException as e:
                log.error("Nie mogę usunąć reakcji (potrzebne Zarządzanie wiadomościami): %s", e)
    try:
        if clear:
            # tryb przełącznika: klik daje rolę, kolejny klik ją zabiera
            if role in member.roles:
                await member.remove_roles(role, reason="Rola za reakcję (ponowne kliknięcie)")
            else:
                await member.add_roles(role, reason="Rola za reakcję")
        elif add and role not in member.roles:
            await member.add_roles(role, reason="Rola za reakcję")
        elif not add and role in member.roles:
            await member.remove_roles(role, reason="Rola za reakcję (odkliknięto)")
    except discord.Forbidden:
        log.error(
            "Brak uprawnień do roli %s – rola bota musi być wyżej i mieć Zarządzanie rolami", role)
