"""Pobieranie i parsowanie komunikatów ze strony https://rj.transportgzm.pl/v2/news/"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin

import aiohttp
from bs4 import BeautifulSoup, NavigableString, Tag

BASE_URL = "https://rj.transportgzm.pl"
NEWS_URL = f"{BASE_URL}/v2/news/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 KomunikacyjniPasjonaciBot/1.1",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5",
}

BLOCK_TAGS = {
    "p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
    "tr", "table", "tbody", "thead", "blockquote", "section",
}
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")


@dataclass
class NewsItem:
    """Pozycja z listy komunikatów."""
    id: str
    title: str
    url: str
    dates: str  # np. "Ostatnia aktualizacja: 27.11.2026 05:58"
    lead: str


@dataclass
class NewsDetail:
    """Pełny komunikat."""
    id: str
    title: str
    url: str
    dates: list[str] = field(default_factory=list)
    lead: str = ""
    paragraphs: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    attachments: list[tuple[str, str]] = field(default_factory=list)  # (nazwa, url)
    tram_lines: list[str] = field(default_factory=list)
    bus_lines: list[str] = field(default_factory=list)
    other_lines: list[str] = field(default_factory=list)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


class FetchError(Exception):
    """Nie udało się pobrać strony ZTM (czytelny opis w treści)."""


async def fetch(session: aiohttp.ClientSession, url: str, attempts: int = 3) -> str:
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status == 404:
                    raise FetchError(f"Strona nie istnieje (404): {url}")
                r.raise_for_status()
                if "/news/i/" in url and "/news/i/" not in str(r.url):
                    raise FetchError("Nie ma takiego komunikatu (strona przekierowała na listę)")
                return await r.text()
        except FetchError:
            raise
        except asyncio.TimeoutError as e:
            last = FetchError(f"Strona ZTM nie odpowiedziała w 20 s (próba {attempt}/{attempts})")
            last.__cause__ = e
        except aiohttp.ClientResponseError as e:
            last = FetchError(f"Strona ZTM zwróciła błąd HTTP {e.status}")
        except aiohttp.ClientError as e:
            last = FetchError(f"Brak połączenia ze stroną ZTM: {type(e).__name__}: {e}")
        if attempt < attempts:
            await asyncio.sleep(2 * attempt)
    raise last  # type: ignore[misc]


# --------------------------------------------------------------------------- lista


def parse_list(html: str) -> list[NewsItem]:
    soup = BeautifulSoup(html, "html.parser")
    items: list[NewsItem] = []
    for panel in soup.select("div.panel.panel-default"):
        link = panel.select_one(".panel-heading h2 a[href*='/v2/news/i/']")
        if not link:
            continue
        m = re.search(r"/v2/news/i/(\d+)", link["href"])
        if not m:
            continue
        headers = panel.select(".panel-heading h2")
        dates = _clean(headers[1].get_text(" ")) if len(headers) > 1 else ""
        lead_el = panel.select_one(".panel-body")
        items.append(NewsItem(
            id=m.group(1),
            title=_clean(link.get_text(" ")),
            url=urljoin(BASE_URL, link["href"]),
            dates=dates,
            lead=_clean(lead_el.get_text(" ")) if lead_el else "",
        ))
    return items


async def get_news_list(session: aiohttp.ClientSession) -> list[NewsItem]:
    return parse_list(await fetch(session, NEWS_URL))


# --------------------------------------------------------------------------- szczegóły


def _html_to_paragraphs(root: Tag) -> list[str]:
    """Zamienia HTML treści na listę akapitów (Discord markdown, pogrubienia zachowane)."""
    paragraphs: list[str] = []
    buf: list[str] = []

    def flush():
        line = _clean("".join(buf))
        buf.clear()
        # wordowe punktory "·" -> "•"
        line = re.sub(r"^[·•▪o§]\s*", "• ", line)
        line = line.replace("****", "").replace("** **", " ")
        if line and line not in ("•", "**", "** **"):
            paragraphs.append(line)

    def walk(node):
        for child in node.children:
            if isinstance(child, NavigableString):
                if child.__class__.__name__ == "Comment":
                    continue
                buf.append(str(child))
            elif isinstance(child, Tag):
                name = child.name
                if name in ("script", "style", "img"):
                    continue
                if name == "br":
                    flush()
                elif name in ("strong", "b"):
                    inner = child.get_text()
                    if not inner.strip():
                        buf.append(inner)  # np. pogrubiona sama spacja między słowami
                    else:
                        lead = " " if inner[:1].isspace() else ""
                        trail = " " if inner[-1:].isspace() else ""
                        buf.append(f"{lead}**{_clean(inner)}**{trail}")
                elif name == "li":
                    flush()
                    buf.append("• ")
                    walk(child)
                    flush()
                elif name in BLOCK_TAGS:
                    flush()
                    walk(child)
                    flush()
                else:
                    walk(child)

    walk(root)
    flush()
    # sklej "**44** , **72**" -> "**44**, **72**"
    return [re.sub(r"\s+([,.;:!?)])", r"\1", p) for p in paragraphs]


def parse_detail(html: str, url: str) -> NewsDetail:
    soup = BeautifulSoup(html, "html.parser")
    panel = soup.select_one("div.content div.panel") or soup
    title_el = panel.select_one(".panel-heading h2")
    m = re.search(r"/v2/news/i/(\d+)", url)
    detail = NewsDetail(
        id=m.group(1) if m else url,
        title=_clean(title_el.get_text(" ")) if title_el else "Komunikat",
        url=url,
    )

    dates_el = panel.select_one("div.bb-1")
    if dates_el:
        text = _clean(dates_el.get_text(" "))
        # rozbij na "Data obowiązywania od: ...", "Ostatnia aktualizacja: ..." itd.
        parts = re.split(r"\s(?=(?:Data obowiązywania|Ostatnia aktualizacja|Aktualizacja obowiązuje))", text)
        detail.dates = [p.strip() for p in parts if p.strip()]

    bodies = panel.select("div.panel-body")
    content = None
    if len(bodies) >= 2:
        detail.lead = _clean(bodies[0].get_text(" "))
        content = bodies[1]
    elif bodies:
        content = bodies[0]

    if content is None:
        return detail

    # obrazki
    seen = set()
    for img in content.find_all("img"):
        src = img.get("src")
        if src:
            full = quote(urljoin(url, src.strip()), safe=":/?&=%()#~+,;@!")
            if full not in seen:
                seen.add(full)
                detail.images.append(full)
    # obrazki podlinkowane bez <img>
    for a in content.find_all("a", href=True):
        href = quote(urljoin(url, a["href"].strip()), safe=":/?&=%()#~+,;@!")
        low = href.lower().split("?")[0]
        if low.endswith(IMAGE_EXT) and href not in seen:
            seen.add(href)
            detail.images.append(href)
        elif "/media/" in low and not low.endswith(IMAGE_EXT):
            name = _clean(a.get_text(" ")) or low.rsplit("/", 1)[-1]
            if (name, href) not in detail.attachments:
                detail.attachments.append((name, href))

    # linie (z linków do rozkładów)
    for a in content.find_all("a", href=True):
        rm = re.search(r"/v2/rozklady/(\d+)-([^/]+)/", a["href"])
        if not rm:
            continue
        label = _clean(a.get_text(" ")) or rm.group(2)
        kind = rm.group(1)
        target = detail.tram_lines if kind == "0" else detail.bus_lines if kind == "3" else detail.other_lines
        if label not in target:
            target.append(label)

    detail.paragraphs = _html_to_paragraphs(content)
    return detail


async def get_news_detail(session: aiohttp.ClientSession, url: str) -> NewsDetail:
    return parse_detail(await fetch(session, url), url)


# --------------------------------------------------------------------------- streszczenie

IMPORTANT_RE = re.compile(
    r"UWAGA|zawiesz|wstrzyma|objazd|zmienion|skrócon|nie będą|nie będzie|"
    r"komunikacj\w* zastępcz|przywróc|likwid|uruchom|od\s+\d{1,2}\s+\w+\s+\d{4}|do odwołania",
    re.IGNORECASE,
)


def _group(paras: list[str]) -> list[str]:
    """Łączy nagłówki typu "...na przystankach:" z krótką listą punktów w jedną linię."""
    out: list[str] = []
    i = 0
    while i < len(paras):
        p = paras[i]
        j = i + 1
        bullets = []
        while j < len(paras) and paras[j].startswith("•"):
            bullets.append(paras[j][1:].strip())
            j += 1
        if p.rstrip("*").endswith(":") and bullets and sum(map(len, bullets)) / len(bullets) <= 60:
            shown = bullets[:6]
            rest = len(bullets) - len(shown)
            line = f"{p} {', '.join(shown)}"
            if rest:
                line += f" (+{rest} innych)"
            out.append(line)
            i = j
            continue
        out.append(p)
        i += 1
    return out


def summarize(detail: NewsDetail, limit: int = 1500) -> str:
    """Wybiera najważniejsze informacje z komunikatu, mieszcząc się w limicie znaków.

    Zasada: początek komunikatu (zwykle: co, od kiedy i dlaczego) + akapity
    ze słowami kluczowymi (UWAGA, zawieszenie, objazd, zmiana trasy, daty itp.).
    Długie listy przystanków są skracane do kilku pozycji.
    """
    paras = [p for p in _group(detail.paragraphs)]
    if not paras:
        return ""

    chosen: list[int] = []
    length = 0

    def add(idx: int) -> bool:
        nonlocal length
        p = paras[idx]
        if idx in chosen:
            return True
        if length + len(p) + 2 > limit:
            return False
        chosen.append(idx)
        length += len(p) + 2
        return True

    for idx, p in enumerate(paras):
        if len(p) > limit // 2:
            paras[idx] = p[: limit // 2].rsplit(" ", 1)[0] + "…"

    # 1) początek komunikatu
    for idx in range(min(2, len(paras))):
        if idx == 0 or not paras[idx].rstrip("*").endswith(":"):
            add(idx)

    # 2) ważne akapity
    for idx in range(2, len(paras)):
        p = paras[idx]
        if p.rstrip("*").endswith(":"):
            continue  # sam nagłówek bez treści nic nie mówi
        if IMPORTANT_RE.search(p) and not add(idx):
            break

    chosen.sort()
    text = "\n\n".join(paras[i] for i in chosen)
    if len(chosen) < len(paras):
        text += "\n\n*…pełna treść pod linkiem w tytule.*"
    return text
