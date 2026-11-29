"""Bygger en fristående HTML-fil. Inga externa resurser, inget skickas iväg."""

from __future__ import annotations

import html
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from ai_matare.aggregate import buckets
from ai_matare.db import Row
from ai_matare.prognos import Prognos, femtimmarsprognoser, prognoser, skiljer_sig
from ai_matare.labels import (
    COLORS,
    DARK_COLORS,
    UNKNOWN_DARK,
    UNKNOWN_LIGHT,
    plan_label,
    series_class,
    source_label,
    source_sort_key,
)

WIDTH = 760
HEIGHT = 240
PAD_L = 42
PAD_R = 16
PAD_T = 16
PAD_B = 32

# Båda paletterna ska gå att läsa: brödtext minst 4,5:1, linjer minst 3:1.
LIGHT_THEME = {
    "paper": "#f3efe4",
    "card": "#fbf8f1",
    "ink": "#1c1915",
    "muted": "#5c564c",
    "line": "#e3d9c6",
    "accent": "#0f6e6e",
    "bad": "#9a3412",
    "banner-bg": "#f3e1c4",
    "banner-ink": "#6a3b12",
    "bar-track": "#ebe3d4",
    "chart": "#f7f3ea",
    "grid": "#efe8da",
    "grid-strong": "#e4dccb",
    "ok": "#166534",
    "over": "#b91c1c",
    "tak": "#9a3412",
    "ok-ink": "#14532d",
    "ok-bg": "#dcfce7",
    "over-ink": "#7f1d1d",
    "over-bg": "#fee2e2",
}
DARK_THEME = {
    "paper": "#141210",
    "card": "#221e19",
    "ink": "#f6f1e7",
    "muted": "#d5c9b8",
    "line": "#4a4339",
    "accent": "#6fa8a0",
    "bad": "#fdba74",
    "banner-bg": "#4a3216",
    "banner-ink": "#fff1d6",
    "bar-track": "#3a322a",
    "chart": "#1b1814",
    "grid": "#3c362e",
    "grid-strong": "#564e43",
    "ok": "#8fbf9a",
    "over": "#fca5a5",
    "tak": "#fdba74",
    "ok-ink": "#dcfce7",
    "ok-bg": "#052e16",
    "over-ink": "#fee2e2",
    "over-bg": "#450a0a",
}


# Enkel mätare: båge, visare och nav. Egen bakgrund så den syns i bokmärkesfältet.
_FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'>"
    "<rect width='16' height='16' rx='3' fill='#115e59'/>"
    "<path d='M3.2 11.2a4.8 4.8 0 0 1 9.6 0' fill='none' stroke='#f7f3ea' "
    "stroke-width='1.8' stroke-linecap='round'/>"
    "<path d='M8 11.2L11.3 6.4' fill='none' stroke='#f6d76b' "
    "stroke-width='1.8' stroke-linecap='round'/>"
    "<circle cx='8' cy='11.2' r='1.3' fill='#f7f3ea'/>"
    "</svg>"
)


def favicon_href() -> str:
    """Data-URI utan råa http-adresser. # kodas så att fragmentet inte äter ikonen."""
    return "data:image/svg+xml," + quote(_FAVICON_SVG, safe="")


def _theme_css() -> str:
    def block(theme: dict[str, str]) -> str:
        return "\n".join(f"    --{name}: {value};" for name, value in theme.items())

    return (
        ":root {\n"
        "    color-scheme: light dark;\n"
        f"{block(LIGHT_THEME)}\n"
        "  }\n"
        "  @media (prefers-color-scheme: dark) {\n"
        "    :root {\n"
        f"{block(DARK_THEME)}\n"
        "    }\n"
        "  }"
    )


def _series_css() -> str:
    def rules(colors: dict[str, str], unknown: str) -> str:
        lines = []
        items = [(series_class(source), color) for source, color in colors.items()]
        items.append(("s-okand", unknown))
        for slug, color in items:
            lines.append(
                f"  .{slug} {{ stroke: {color}; }} "
                f".{slug}.dot {{ fill: {color}; stroke: none; }} "
                f".swatch.{slug} {{ background: {color}; }}"
            )
        return "\n".join(lines)

    return (
        f"{rules(COLORS, UNKNOWN_LIGHT)}\n"
        "  @media (prefers-color-scheme: dark) {\n"
        f"{rules(DARK_COLORS, UNKNOWN_DARK)}\n"
        "  }"
    )


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.1f}".replace(".", ",") + " %"


def _fmt_delta(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def format_alder(seconds: float) -> str:
    if seconds < 60:
        return "0 min"
    mins, _ = divmod(int(seconds), 60)
    hours, mins = divmod(mins, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {mins} min"
    return f"{mins} min"


def alder_sekunder(tid: datetime, now: datetime) -> float:
    return (_aware(now) - _aware(tid)).total_seconds()


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _fmt_reset(seconds: int | None) -> str:
    if seconds is None:
        return "—"
    if seconds <= 0:
        return "nu"
    mins, _ = divmod(int(seconds), 60)
    hours, mins = divmod(mins, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {mins} min"
    return f"{mins} min"


def format_tid_kvar(sekunder: float | None) -> str:
    """Kort tid kvar till återställning: '1d 4h', '5h 20m' eller '38m'.

    Minst ett dygn visas som dagar och timmar, annars timmar och minuter,
    annars minuter. Saknas tiden, eller är den 0 eller redan passerad, blir det '–'.
    """
    if sekunder is None or sekunder <= 0:
        return "–"
    minuter = int(sekunder // 60)
    if minuter < 60:
        return f"{minuter}m"
    timmar, minuter = divmod(minuter, 60)
    if timmar < 24:
        return f"{timmar}h {minuter}m"
    dygn, timmar = divmod(timmar, 24)
    return f"{dygn}d {timmar}h"


def _local(dt: datetime) -> datetime:
    return _aware(dt).astimezone()


def _sekunder_kvar(row: Row, now: datetime) -> int | None:
    if row.aterstallning_tid is None:
        return row.sekunder_till_aterstallning
    return int((_aware(row.aterstallning_tid) - _aware(now)).total_seconds())


CODEX_NOT = (
    "Endast Codex CLI, kan underskatta: siffran uppdateras bara när Codex CLI körs, "
    "så Hermes användning av samma ChatGPT-kvot däremellan syns inte."
)
UTGANGEN_NOT = "Ingen mätning i aktuellt fönster"


def _utgangen(row: Row, now: datetime) -> bool:
    """Sant när kvotfönstret har återställts efter mätningen. Siffran gäller då inte längre."""
    kvar = _sekunder_kvar(row, now)
    if row.aterstallning_tid is None and row.sekunder_till_aterstallning is not None:
        kvar = int(
            (_aware(row.tid) + timedelta(seconds=int(row.sekunder_till_aterstallning)) - _aware(now)).total_seconds()
        )
    return kvar is not None and kvar <= 0


def _ar_okand(row: Row, now: datetime) -> bool:
    """Kunde inte läsa, eller fönstret har återställts efter mätningen."""
    if not row.ok or row.procent_anvant is None:
        return True
    return _utgangen(row, now)


def _ar_ny_kvot(row: Row, now: datetime) -> bool:
    """Giltig mätning som visas som 0,0 %, till exempel direkt efter en återställning."""
    if _ar_okand(row, now):
        return False
    return _fmt_pct(float(row.procent_anvant)) == "0,0 %"


def _tillfalligt_fel(row: Row) -> bool:
    """Mätningen gick inte att läsa. Skiljs från utgånget fönster, som har en siffra."""
    return not row.ok or row.procent_anvant is None


def _senaste_bra_i_fonster(rows: list[Row], kalla: str, now: datetime) -> Row | None:
    """Senaste lyckade mätningen för källan vars kvotfönster fortfarande gäller."""
    best: Row | None = None
    for row in rows:
        if row.kalla != kalla or _tillfalligt_fel(row) or _utgangen(row, now):
            continue
        if best is None or _aware(row.tid) >= _aware(best.tid):
            best = row
    return best


def _rena_aldre_delposter(latest: dict[str, Row]) -> dict[str, Row]:
    """Delposter som inte kom med i senaste SuperGrok-svaret tas bort."""
    total = latest.get("supergrok")
    if total is None:
        return latest
    out = dict(latest)
    for source in [key for key in latest if key.startswith("supergrok:")]:
        if _aware(latest[source].tid) < _aware(total.tid):
            del out[source]
    return out


def _senaste_rad_per_kalla(rows: list[Row], *, bara_ok: bool) -> dict[str, Row]:
    latest: dict[str, Row] = {}
    for row in rows:
        if bara_ok and _tillfalligt_fel(row):
            continue
        prev = latest.get(row.kalla)
        if prev is None or _aware(row.tid) >= _aware(prev.tid):
            latest[row.kalla] = row
    return latest


def _senaste_per_kalla(rows: list[Row], *, bara_ok: bool) -> dict[str, Row]:
    """Senaste raden per källa. Delposter som inte kom med i senaste SuperGrok-svaret tas bort.

    En delpost med mätt 0 % som finns i det senaste svaret behålls.
    """
    return _rena_aldre_delposter(_senaste_rad_per_kalla(rows, bara_ok=bara_ok))


def _visa_per_kalla(rows: list[Row], now: datetime) -> tuple[dict[str, Row], dict[str, Row]]:
    """Senaste raden per källa, där ett tillfälligt fel får falla tillbaka på senaste giltiga siffra.

    Utgånget fönster ersätts inte. Andra dicten mappar källa till felraden som hoppades över.
    """
    rak = _senaste_rad_per_kalla(rows, bara_ok=False)
    latest: dict[str, Row] = {}
    hoppade: dict[str, Row] = {}
    for kalla, row in rak.items():
        if _tillfalligt_fel(row):
            bra = _senaste_bra_i_fonster(rows, kalla, now)
            if bra is not None:
                latest[kalla] = bra
                hoppade[kalla] = row
                continue
        latest[kalla] = row
    return _rena_aldre_delposter(latest), hoppade


def _delar_text(latest: dict[str, Row]) -> str:
    """Alla SuperGrok-delposter som API:t gav, och deras summa."""
    parts = [
        latest[source]
        for source in sorted(latest, key=source_sort_key)
        if source.startswith("supergrok:") and latest[source].ok and latest[source].procent_anvant is not None
    ]
    if not parts:
        return ""
    terms = " + ".join(f"{source_label(row.kalla)} {_fmt_pct(row.procent_anvant)}" for row in parts)
    summa = sum(float(row.procent_anvant or 0) for row in parts)
    return f"Delar: {terms} = {_fmt_pct(summa)}"


def _har_codex(rows: list[Row]) -> bool:
    return any(row.kalla.startswith("codex:") and row.ok and row.procent_anvant is not None for row in rows)


_CODEX_TOM = (
    "<article class='meter'>"
    "<header><h3>Codex</h3></header>"
    "<p class='big'>Ingen data än</p>"
    "<p class='meta'>Codex: ingen data än</p>"
    "</article>"
)


def _chart(rows: list[Row], *, mode: str, now: datetime) -> str:
    if mode == "timme":
        start = now - timedelta(hours=48)
        chosen = [row for row in rows if row.ok and row.procent_anvant is not None and row.tid >= start]
        title = "Senaste 48 timmarna"
        tick_hours = 6
    else:
        start = now - timedelta(days=62)
        chosen = [row for row in rows if row.ok and row.procent_anvant is not None and row.tid >= start]
        collapsed: dict[tuple[str, str], Row] = {}
        for row in chosen:
            key = (_local(row.tid).strftime("%Y-%m-%d"), row.kalla)
            collapsed[key] = row
        chosen = list(collapsed.values())
        title = "Senaste två månaderna, sista mätningen varje dag"
        tick_hours = 24 * 7

    if len(chosen) < 1:
        return (
            f"<section class='card'><h2>{_esc(title)}</h2>"
            "<p class='empty'>Inga mätpunkter i det här fönstret ännu.</p></section>"
        )

    sources = []
    for row in chosen:
        if row.kalla not in sources:
            sources.append(row.kalla)
    t0 = min(row.tid for row in chosen)
    t1 = max(row.tid for row in chosen)
    if t1 <= t0:
        t1 = t0 + timedelta(minutes=15)
    span = (t1 - t0).total_seconds() or 1
    y_max = max(100.0, max(float(row.procent_anvant or 0) for row in chosen))

    def x_of(dt: datetime) -> float:
        return PAD_L + (WIDTH - PAD_L - PAD_R) * ((dt - t0).total_seconds() / span)

    def y_of(pct: float) -> float:
        inner = HEIGHT - PAD_T - PAD_B
        return PAD_T + inner * (1 - pct / y_max)

    parts = [
        f"<section class='card'><h2>{_esc(title)}</h2>",
        f"<svg viewBox='0 0 {WIDTH} {HEIGHT}' role='img' aria-label='{_esc(title)}'>",
        f"<rect class='chart-bg' x='0' y='0' width='{WIDTH}' height='{HEIGHT}'/>",
    ]
    for tick in (0, 25, 50, 75, 100):
        if tick > y_max:
            continue
        y = y_of(tick)
        parts.append(
            f"<line class='grid-strong' x1='{PAD_L}' y1='{y:.1f}' x2='{WIDTH - PAD_R}' y2='{y:.1f}'/>"
        )
        parts.append(
            f"<text x='{PAD_L - 6}' y='{y + 4:.1f}' text-anchor='end' class='axis'>{tick}</text>"
        )

    cursor = t0
    while cursor <= t1:
        x = x_of(cursor)
        parts.append(
            f"<line class='grid' x1='{x:.1f}' y1='{PAD_T}' x2='{x:.1f}' y2='{HEIGHT - PAD_B}'/>"
        )
        label = _local(cursor).strftime("%d/%m %H") if mode == "timme" else _local(cursor).strftime("%d/%m")
        parts.append(
            f"<text x='{x:.1f}' y='{HEIGHT - 10}' text-anchor='middle' class='axis'>{_esc(label)}</text>"
        )
        cursor += timedelta(hours=tick_hours)

    for source in sources:
        pts = [(x_of(row.tid), y_of(float(row.procent_anvant or 0)), row) for row in chosen if row.kalla == source]
        pts.sort(key=lambda item: item[0])
        slug = series_class(source)
        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
        parts.append(f"<polyline class='{slug}' fill='none' stroke-width='2.2' points='{poly}'/>")
        for x, y, row in pts:
            tip = (
                f"{source_label(source)} {_local(row.tid).strftime('%Y-%m-%d %H:%M')} "
                f"{_fmt_pct(row.procent_anvant)} använt"
            )
            parts.append(
                f"<circle class='{slug} dot' cx='{x:.1f}' cy='{y:.1f}' r='3.2'><title>{_esc(tip)}</title></circle>"
            )

    parts.append("</svg><ul class='legend'>")
    for source in sources:
        parts.append(
            f"<li><i class='swatch {series_class(source)}'></i>{_esc(source_label(source))}</li>"
        )
    parts.append("</ul></section>")
    return "".join(parts)


def _table(rows: list[Row], kind: str, heading: str) -> str:
    found = buckets(rows, kind)
    body = []
    if not found:
        body.append("<tr><td colspan='6' class='empty'>Inga mätningar ännu.</td></tr>")
    for bucket in found:
        body.append(
            "<tr>"
            f"<td>{_esc(bucket.etikett)}</td>"
            f"<td>{_esc(source_label(bucket.kalla))}</td>"
            f"<td class='num'>{_fmt_delta(bucket.forbrukning)}</td>"
            f"<td class='num'>{_fmt_pct(bucket.start_procent)}</td>"
            f"<td class='num'>{_fmt_pct(bucket.slut_procent)}</td>"
            f"<td class='num'>{bucket.aterstallningar}</td>"
            "</tr>"
        )
    return (
        f"<section class='card'><h2>{_esc(heading)}</h2>"
        "<table><thead><tr>"
        "<th>Period</th><th>Källa</th><th>Förbrukning</th>"
        "<th>Första %</th><th>Sista %</th><th>Återställningar</th>"
        "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table>"
        "<p class='note'>Förbrukning är procentenheter mellan mätningar. "
        "Olika källor är olika potter och ska inte läggas ihop. "
        "Grok Bot visas totalt, eftersom användningsrapporten inte delar upp per bot.</p>"
        "</section>"
    )


def _latest(rows: list[Row], now: datetime) -> str:
    latest, hoppade = _visa_per_kalla(rows, now)
    if not latest:
        return (
            "<section class='card'><h2>Just nu</h2>"
            "<p class='empty'>Inga mätningar ännu.</p>"
            "<p class='meta'>Codex: ingen data än</p></section>"
        )
    cards = []
    for source in sorted(latest, key=source_sort_key):
        row = latest[source]
        codex_not = f"<p class='meta'>{_esc(CODEX_NOT)}</p>" if source.startswith("codex:") else ""
        if _ar_okand(row, now):
            cards.append(_okant_kort(source, row, codex_not))
            continue
        left = max(0.0, 100.0 - float(row.procent_anvant))
        width = max(0.0, min(100.0, left))
        plan = plan_label(row.plan) or row.plan or ""
        age = ""
        mattad = ""
        delar = ""
        if source == "supergrok":
            text = _delar_text(latest)
            if text:
                delar = f"<p class='meta delar'>{_esc(text)}</p>"
        if source.startswith("codex:"):
            age = f"<p class='meta'>Dataålder {_esc(format_alder(alder_sekunder(row.tid, now)))}</p>"
            mattad = f" senast mätt kl. {_local(row.tid).strftime('%H:%M')}"
        elif source in hoppade:
            age = f"<p class='meta'>Dataålder {_esc(format_alder(alder_sekunder(row.tid, now)))}</p>"
        fel_html = ""
        if source in hoppade:
            fel = hoppade[source].fel or "senaste mätningen misslyckades"
            fel_html = (
                f"<p class='meta'>Senaste försöket misslyckades ({_esc(fel)}). "
                "Visar senaste giltiga siffra.</p>"
            )
        ny = _ar_ny_kvot(row, now)
        ny_html = "<p class='ny-kvot'>ny kvot</p>" if ny else ""
        cards.append(
            "<article class='meter'>"
            f"<header><h3>{_esc(source_label(source))}</h3>"
            f"<span>{_esc(plan)}</span></header>"
            f"<p class='big'>{_fmt_pct(left)} kvar</p>"
            f"{ny_html}"
            f"<div class='bar' aria-hidden='true'><span style='width:{width:.1f}%'></span></div>"
            f"<p class='meta'>Använt {_fmt_pct(row.procent_anvant)}{mattad} · återställning om {_fmt_reset(_sekunder_kvar(row, now))}</p>"
            f"<p class='meta'>Senast {_esc(_local(row.tid).strftime('%Y-%m-%d %H:%M'))}</p>"
            f"{delar}"
            f"{age}"
            f"{fel_html}"
            f"{codex_not}"
            "</article>"
        )
    if not _har_codex(rows):
        cards.append(_CODEX_TOM)
    return "<section class='now'>" + "".join(cards) + "</section>"


def _okant_kort(source: str, row: Row, codex_not: str) -> str:
    """Okänt läge, utan stapel. Gäller både oläsbar siffra och utgånget fönster."""
    if row.ok and row.procent_anvant is not None:
        meta = (
            f"{_esc(UTGANGEN_NOT)}. Senast {_fmt_pct(row.procent_anvant)} använt "
            f"den {_esc(_local(row.tid).strftime('%Y-%m-%d'))} kl. {_esc(_local(row.tid).strftime('%H:%M'))}, "
            "fönstret har återställts sedan dess."
        )
    else:
        meta = _esc(row.fel or "senaste mätningen misslyckades")
    return (
        "<article class='meter meter-okant'>"
        f"<header><h3>{_esc(source_label(source))}</h3></header>"
        "<p class='big'>okänt</p>"
        f"<p class='meta'>{meta}</p>"
        f"{codex_not}"
        "</article>"
    )


def _prognos_avsnitt(rows: list[Row], now: datetime) -> str:
    found = prognoser(rows, now)
    if not found:
        return ""
    return (
        "<section class='card'><h2>Veckoprognos</h2>"
        "<p class='note'>Snittakt från 0 % vid periodens start, sju dygn före återställning, "
        "dragen till resetdatumet. Om takten de senaste 48 timmarna skiljer sig mer än 20 % "
        "nämns den också. Heldragen linje är uppmätt, streckad linje är prognosen "
        "och den vågräta linjen är taket på 100 %.</p>"
        "<div class='forecasts'>"
        + "".join(_prognos_kort(item) for item in found)
        + "</div></section>"
    )


def _prognos_kort(item: Prognos) -> str:
    namn = _esc(source_label(item.kalla))
    codex_not = f"<p class='meta'>{_esc(CODEX_NOT)}</p>" if item.kalla.startswith("codex:") else ""
    if item.utgangen:
        return (
            "<article class='forecast'>"
            f"<header><h3>{namn}</h3></header>"
            f"<p class='meta'>{_esc(UTGANGEN_NOT)}, ingen prognos.</p>"
            f"{codex_not}"
            "</article>"
        )
    if item.prognos_procent is None or item.reset_tid is None or item.linje_vid_start is None:
        return (
            "<article class='forecast'>"
            f"<header><h3>{namn}</h3></header>"
            "<p class='meta'>för lite data</p>"
            "</article>"
        )
    if item.over_taket:
        klass, markering = "over", "över taket"
    elif item.prognos_procent < 100 - 1e-4:
        klass, markering = "ok", "under taket"
    else:
        klass, markering = "ok", "på taket"
    reset_text = _local(item.reset_tid).strftime("%Y-%m-%d %H:%M")
    mattad = ""
    if item.kalla.startswith("codex:") and item.punkter:
        mattad = f" senast mätt kl. {_local(item.punkter[-1][0]).strftime('%H:%M')}"
    text = f"Prognos {_fmt_pct(item.prognos_procent)}{mattad} vid återställning {reset_text}."
    if item.prognos_48h is not None and skiljer_sig(item.prognos_procent, item.prognos_48h):
        text += f" Senaste 48 timmarna ger {_fmt_pct(item.prognos_48h)}."
    if item.over_taket and item.nar_taket is not None:
        text += f" Taket nås {_local(item.nar_taket).strftime('%Y-%m-%d %H:%M')}."
    elif item.over_taket:
        text += " Taket är redan nått."
    return (
        f"<article class='forecast {klass}'>"
        f"<header><h3>{namn}</h3><span class='pill'>{markering}</span></header>"
        f"<p class='meta'>{_esc(text)}</p>"
        f"{codex_not}"
        f"{_prognos_svg(item)}"
        "</article>"
    )


def _prognos_svg(item: Prognos) -> str:
    assert item.reset_tid is not None
    assert item.prognos_procent is not None
    assert item.linje_vid_start is not None
    pts = item.punkter
    origin = item.period_start or pts[0][0]
    t0 = min(origin, pts[0][0])
    t1 = max(item.reset_tid, pts[-1][0])
    span = (t1 - t0).total_seconds() or 1.0
    values = [pct for _, pct in pts]
    values.extend([item.prognos_procent, 0.0, 100.0])
    y_min = min(0.0, min(values))
    y_max = max(100.0, max(values))
    pad = (y_max - y_min) * 0.08 or 1.0
    if y_min < 0:
        y_min -= pad
    y_max += pad
    height = 168

    def x_of(dt: datetime) -> float:
        return PAD_L + (WIDTH - PAD_L - PAD_R) * ((dt - t0).total_seconds() / span)

    def y_of(pct: float) -> float:
        inner = height - PAD_T - PAD_B
        clamped = min(max(pct, y_min), y_max)
        return PAD_T + inner * (1 - (clamped - y_min) / (y_max - y_min))

    slug = series_class(item.kalla)
    farg = "over" if item.over_taket else "ok"
    actual = " ".join(f"{x_of(tid):.1f},{y_of(pct):.1f}" for tid, pct in pts)
    forecast = (
        f"{x_of(origin):.1f},{y_of(0.0):.1f} "
        f"{x_of(item.reset_tid):.1f},{y_of(item.prognos_procent):.1f}"
    )
    y100 = y_of(100.0)
    label = f"{source_label(item.kalla)}, prognos {_fmt_pct(item.prognos_procent)}"
    parts = [
        f"<svg viewBox='0 0 {WIDTH} {height}' role='img' aria-label='{_esc(label)}'>",
        f"<rect class='chart-bg' x='0' y='0' width='{WIDTH}' height='{height}'/>",
        f"<line class='taklinje' x1='{PAD_L}' y1='{y100:.1f}' x2='{WIDTH - PAD_R}' y2='{y100:.1f}'/>",
        f"<text class='axis' x='{WIDTH - PAD_R}' y='{max(PAD_T + 11, y100 - 4):.1f}' text-anchor='end'>100 %</text>",
        f"<polyline class='{slug}' fill='none' stroke-width='2.2' points='{actual}'/>",
        f"<polyline class='prognoslinje linje-{farg}' points='{forecast}'/>",
    ]
    for tid, pct in pts:
        parts.append(f"<circle class='{slug} dot' cx='{x_of(tid):.1f}' cy='{y_of(pct):.1f}' r='2.6'/>")
    parts.append(
        f"<circle class='dot-{farg}' cx='{x_of(item.reset_tid):.1f}' cy='{y_of(item.prognos_procent):.1f}' r='3.4'/>"
    )
    if item.nar_taket is not None and t0 <= _aware_utc(item.nar_taket) <= t1:
        parts.append(
            f"<circle class='dot-{farg}' cx='{x_of(item.nar_taket):.1f}' cy='{y100:.1f}' r='3.2'/>"
        )
    parts.append(f"<text class='axis' x='{PAD_L}' y='{height - 8}'>{_esc(_local(t0).strftime('%d/%m %H'))}</text>")
    parts.append(
        f"<text class='axis' x='{WIDTH - PAD_R}' y='{height - 8}' text-anchor='end'>"
        f"{_esc(_local(t1).strftime('%d/%m %H'))}</text>"
    )
    parts.append("</svg>")
    return "".join(parts)


def _aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


_STAPEL_MAX = 130.0
_STAPEL_FONT = 11.0
_STAPEL_FONT_MIN = 8.0
# Andel av teckenstorleken. Tilltagen så att grannetiketter inte möts.
_STAPEL_TECKEN = 0.62


def _reset_tid_rad(row: Row) -> datetime | None:
    if row.aterstallning_tid is not None:
        return _aware(row.aterstallning_tid)
    if row.sekunder_till_aterstallning is None:
        return None
    return _aware(row.tid) + timedelta(seconds=int(row.sekunder_till_aterstallning))


def _stapel_reset(row: Row, latest: dict[str, Row]) -> datetime | None:
    """Egen återställningstid. Delkvot utan resets_at ärver SuperGroks."""
    if row.aterstallning_tid is not None:
        return _aware(row.aterstallning_tid)
    if row.kalla.startswith("supergrok:"):
        parent = latest.get("supergrok")
        if parent is not None:
            inherited = _reset_tid_rad(parent)
            if inherited is not None:
                return inherited
    return _reset_tid_rad(row)


def _stapel_kvar(row: Row, latest: dict[str, Row], now: datetime, utgangen: bool) -> str:
    """Tid kvar från rapportens genereringstid. Utgånget fönster eller saknad tid blir streck."""
    if utgangen:
        return format_tid_kvar(None)
    reset = _stapel_reset(row, latest)
    if reset is None:
        return format_tid_kvar(None)
    sekunder = (_aware(reset) - _aware(now)).total_seconds()
    return format_tid_kvar(sekunder)


def _css_px(value: float) -> str:
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _stapel_px(text: str, font: float) -> float:
    return len(text) * font * _STAPEL_TECKEN


def _stapel_yta(namn: list[str]) -> tuple[float, float]:
    """SVG-bredd och teckenstorlek så att etiketterna under staplarna inte krockar.

    Först krymps texten, ned till 8 px. Räcker inte det breddas diagrammet och
    kortet får rulla i sidled, så bokstäverna inte skalas sönder.
    """
    pad_l, pad_r = 46.0, 12.0
    glapp = 6.0
    count = max(len(namn), 1)
    prover = list(namn) + ["ny kvot", "100,0 %", "↑ 999,9 %", "okänt"]
    font = _STAPEL_FONT
    bredd = float(WIDTH)

    def ryms(font_px: float, svg_bredd: float) -> bool:
        slot = (svg_bredd - pad_l - pad_r) / count
        for text in prover:
            storlek = min(9.0, font_px) if text == "ny kvot" else font_px
            if _stapel_px(text, storlek) + glapp > slot:
                return False
        return True

    while font > _STAPEL_FONT_MIN + 1e-9 and not ryms(font, bredd):
        font = round(font - 0.5, 1)
    if not ryms(font, bredd):
        behov = max(
            _stapel_px(text, min(9.0, font) if text == "ny kvot" else font) + glapp for text in prover
        )
        bredd = pad_l + pad_r + behov * count
    return bredd, font


def _stapel_ordning(source: str) -> tuple[int, str]:
    """SuperGrok, alla dess delposter (även nya), Grok Bot, Codex vecka, Codex 5 h."""
    if source == "supergrok":
        return (0, "")
    if source.startswith("supergrok:"):
        return (1, source_label(source).lower())
    fast = {"grok-bot": 2, "codex:vecka": 3, "codex:5h": 4}
    return (fast.get(source, 5), source)



def _med_kanda_delkvoter(rows: list[Row], latest: dict[str, Row]) -> dict[str, Row]:
    """Visa tidigare kända SuperGrok-delkvoter som mätt 0 % när svaret saknar delposter helt.

    Efter en återställning skickar API:t ofta inga delposter alls. Diagrammet ska ändå
    visa alla kvoter, så en känd delkvot som saknas räknas som 0 % med totalens tid
    och återställning. Gäller bara när totalen är en giltig mätning.
    """
    total = latest.get("supergrok")
    if total is None or not total.ok or total.procent_anvant is None:
        return latest
    if any(kalla.startswith("supergrok:") for kalla in latest):
        # Svaret har egna delposter; en som saknas har tagits bort eller bytt namn.
        return latest
    kanda = {row.kalla for row in rows if row.kalla.startswith("supergrok:")}
    out = dict(latest)
    for kalla in kanda:
        if kalla not in out:
            out[kalla] = replace(total, kalla=kalla, procent_anvant=0.0)
    return out


def _stapel(rows: list[Row], now: datetime) -> str:
    """Stapel per kvot. Fylld del är läget nu, streckad del prognosen vid reset.

    En mätt 0 % får siffran och etiketten ny kvot, men ingen stapel.
    Okänt ritas inte heller. Ett tillfälligt fel ritar senaste giltiga siffra
    i fönstret, med ålder. Varje delkvot i senaste svaret har en egen kolumn.
    """
    latest, hoppade = _visa_per_kalla(rows, now)
    if not latest:
        return ""
    tillagda = set(_med_kanda_delkvoter(rows, latest)) - set(latest)
    latest = _med_kanda_delkvoter(rows, latest)
    forecast = {item.kalla: item for item in prognoser(rows, now)}
    forecast.update({item.kalla: item for item in femtimmarsprognoser(rows, now)})
    for kalla in tillagda:
        forecast.pop(kalla, None)
    sources = sorted(latest, key=_stapel_ordning)
    count = len(sources)
    # Samma rityta som förut (208 px). Extra botten får plats med etiketten ny kvot.
    height = 372
    pad_l, pad_r, pad_t, pad_b = 46.0, 12.0, 20.0, 144.0
    bredd, font = _stapel_yta([source_label(source) for source in sources])
    bredd_hel = WIDTH if bredd <= WIDTH + 0.1 else int(bredd + 0.999)
    inner_w = bredd_hel - pad_l - pad_r
    inner_h = height - pad_t - pad_b
    slot = inner_w / count
    bar_w = min(40.0, slot * 0.46)
    svg_style = f" style='width:{bredd_hel}px;max-width:none'" if bredd_hel > WIDTH else ""
    y_namn = height - 120
    y_varde = height - 102
    y_ny = height - 86
    y_prognos = height - 68
    y_tid = height - 46
    y_alder = height - 28

    def y_of(pct: float) -> float:
        clamped = min(max(pct, 0.0), _STAPEL_MAX)
        return pad_t + inner_h * (1 - clamped / _STAPEL_MAX)

    y_base = y_of(0.0)
    y100 = y_of(100.0)
    parts = [
        "<section class='card stapeldiagram'>",
        "<div class='stapel-huvud'><h2>Användning</h2>"
        "<details class='info'><summary title='Förklaring' aria-label='Förklaring'>i</summary>"
        "<p class='note'>Fylld stapel är läget nu. En mätt 0 % visas som 0,0 % med etiketten "
        "ny kvot och ingen stapel, så att en ny kvot inte ser ut som förbrukning. Misslyckas en "
        "mätning visas senaste giltiga siffra i samma fönster, med hur gammal den är under tiden "
        "kvar. Finns ingen sådan, eller har fönstret återställts, står det okänt i grått och "
        "utan stapel. Varje SuperGrok-delkvot har en "
        "egen stapel, även vid 0 %. Skickar API:t inga delposter efter en återställning visas "
        "tidigare kända delkvoter som ny kvot. Den streckade delen är prognosen vid reset, grön "
        "på eller under 100 % och röd över. Linjen är 100 %. Över 130 % kapas och får en pil. "
        "Under siffrorna står tiden kvar till återställning, grå och röd om prognosen är över "
        "100 %.</p></details></div>",
        "<div class='stapel-legend'><span><i class='lg-nu'></i>Förbrukat</span>"
        "<span><i class='lg-prognos'></i>Prognos vid återställning</span></div>",
        f"<svg class='stapel'{svg_style} viewBox='0 0 {bredd_hel} {height}' role='img' "
        "aria-label='Kvot och prognos vid återställning'>",
        f"<rect class='chart-bg' x='0' y='0' width='{bredd_hel}' height='{height}'/>",
    ]
    for index, source in enumerate(sources):
        row = latest[source]
        okand = _ar_okand(row, now)
        ny = _ar_ny_kvot(row, now)
        current = 0.0 if okand else float(row.procent_anvant or 0)
        item = forecast.get(source)
        prognos = None if okand or item is None else item.prognos_procent
        cx = pad_l + slot * (index + 0.5)
        x = cx - bar_w / 2
        if prognos is not None and prognos > min(current, _STAPEL_MAX) + 0.05:
            y_top = y_of(prognos)
            y_from = y_of(min(current, _STAPEL_MAX))
            ghost_h = y_from - y_top
            if ghost_h > 0.4:
                farg = "ok" if prognos <= 100 + 1e-4 else "over"
                parts.append(
                    f"<rect class='bar-forecast {farg}' x='{x:.1f}' y='{y_top:.1f}' "
                    f"width='{bar_w:.1f}' height='{ghost_h:.1f}'/>"
                )
        if not okand and not ny:
            y_cur = y_of(current)
            solid_h = y_base - y_cur
            if solid_h > 0.4:
                parts.append(
                    f"<rect class='bar-nu' x='{x:.1f}' y='{y_cur:.1f}' width='{bar_w:.1f}' height='{solid_h:.1f}'/>"
                )
        if prognos is not None and prognos > _STAPEL_MAX + 1e-4:
            tip = y_of(_STAPEL_MAX)
            parts.append(
                f"<polygon class='bar-pil' points='{cx:.1f},{tip - 9:.1f} "
                f"{cx - 4.5:.1f},{tip - 1:.1f} {cx + 4.5:.1f},{tip - 1:.1f}'/>"
            )
        if prognos is not None and prognos > _STAPEL_MAX + 1e-4:
            prognos_text = f"↑ {_fmt_pct(prognos)}"
        else:
            prognos_text = None if prognos is None else _fmt_pct(prognos)
        kvar_text = _stapel_kvar(row, latest, now, okand)
        kvar_klass = "bar-kvar over" if prognos is not None and prognos > 100 + 1e-4 else "bar-kvar"
        varde_klass = "bar-okant" if okand else "bar-varde"
        varde_text = "okänt" if okand else _fmt_pct(current)
        stil = f" style='font-size:{_css_px(font)}px'"
        ny_stil = f" style='font-size:{_css_px(min(9.0, font))}px'"
        parts.append(
            f"<text class='axis' x='{cx:.1f}' y='{y_namn:.1f}' text-anchor='middle'{stil}>"
            f"{_esc(source_label(source))}</text>"
        )
        parts.append(
            f"<text class='{varde_klass}' x='{cx:.1f}' y='{y_varde:.1f}' text-anchor='middle'{stil}>"
            f"{_esc(varde_text)}</text>"
        )
        if ny:
            parts.append(
                f"<text class='bar-ny' x='{cx:.1f}' y='{y_ny:.1f}' text-anchor='middle'{ny_stil}>"
                "ny kvot</text>"
            )
        if prognos_text is not None:
            parts.append(
                f"<text class='bar-varde' x='{cx:.1f}' y='{y_prognos:.1f}' text-anchor='middle'{stil}>"
                f"{_esc(prognos_text)}</text>"
            )
        parts.append(
            f"<text class='{kvar_klass}' x='{cx:.1f}' y='{y_tid:.1f}' text-anchor='middle'{stil}>"
            f"{_esc(kvar_text)}</text>"
        )
        if source in hoppade:
            alder_stil = f" style='font-size:{_css_px(min(9.0, font))}px'"
            alder_text = f"för {format_alder(alder_sekunder(row.tid, now))}"
            parts.append(
                f"<text class='bar-alder' x='{cx:.1f}' y='{y_alder:.1f}' text-anchor='middle'{alder_stil}>"
                f"{_esc(alder_text)}</text>"
            )
    parts.append(
        f"<line class='taklinje' x1='{pad_l}' y1='{y100:.1f}' x2='{bredd_hel - pad_r}' y2='{y100:.1f}'/>"
    )
    parts.append(
        f"<text class='axis' x='{pad_l - 6}' y='{y100 + 4:.1f}' text-anchor='end'>100 %</text>"
    )
    parts.append("</svg></section>")
    return "".join(parts)


def render(rows: list[Row], *, demo: bool = False, now: datetime | None = None) -> str:
    clock = now or datetime.now(timezone.utc)
    banner = ""
    if demo:
        banner = "<p class='banner'>Exempeldata, inte dina riktiga kvoter.</p>"
    generated = _local(clock).strftime("%Y-%m-%d %H:%M")
    return f"""<!DOCTYPE html>
<html lang="sv">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<link rel="icon" type="image/svg+xml" href="{favicon_href()}">
<title>AI-kvotmätare</title>
<style>
  {_theme_css()}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--paper);
    color: var(--ink);
    font-family: "Avenir Next", "Segoe UI", "Helvetica Neue", sans-serif;
    line-height: 1.45;
  }}
  main {{ max-width: 980px; margin: 0 auto; padding: 28px 18px 64px; }}
  h1 {{ font-family: Palatino, "Palatino Linotype", Georgia, serif; font-weight: 600; font-size: 2rem; margin: 0 0 4px; letter-spacing: -0.02em; }}
  h2 {{ font-size: 1.05rem; margin: 0 0 12px; }}
  h3 {{ margin: 0; font-size: 0.95rem; }}
  .lede {{ color: var(--muted); margin: 0 0 18px; }}
  .banner {{ background: var(--banner-bg); color: var(--banner-ink); padding: 10px 12px; border-radius: 10px; }}
  .now {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin: 16px 0; }}
  .meter, .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 14px 14px 12px; }}
  .meter header {{ display: flex; justify-content: space-between; gap: 8px; color: var(--muted); }}
  .big {{ font-family: Palatino, Georgia, serif; font-size: 1.7rem; margin: 8px 0; }}
  .meta, .note, .empty {{ color: var(--muted); font-size: 0.86rem; }}
  .bar {{ height: 8px; background: var(--bar-track); border-radius: 99px; overflow: hidden; }}
  .bar span {{ display: block; height: 100%; background: var(--accent); }}
  .ny-kvot {{ margin: -4px 0 8px; font-size: 0.75rem; color: var(--ink); }}
  .meter-okant .big {{ color: var(--muted); }}
  .forecasts {{ display: grid; gap: 12px; }}
  .forecast {{ border: 1px solid var(--line); border-radius: 12px; padding: 10px 12px 8px; }}
  .forecast.ok {{ box-shadow: inset 4px 0 0 var(--ok); }}
  .forecast.over {{ box-shadow: inset 4px 0 0 var(--over); }}
  .forecast header {{ display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }}
  .pill {{ font-size: 0.78rem; font-weight: 650; border-radius: 99px; padding: 2px 8px; }}
  .forecast.ok .pill {{ color: var(--ok-ink); background: var(--ok-bg); }}
  .forecast.over .pill {{ color: var(--over-ink); background: var(--over-bg); }}
  .prognoslinje {{ fill: none; stroke-width: 2; stroke-dasharray: 6 4; }}
  .linje-ok {{ stroke: var(--ok); }}
  .linje-over {{ stroke: var(--over); }}
  .dot-ok {{ fill: var(--ok); stroke: none; }}
  .dot-over {{ fill: var(--over); stroke: none; }}
  .taklinje {{ stroke: var(--tak); stroke-dasharray: 4 3; }}
  .stapel-huvud {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .stapel-huvud h2 {{ margin: 0; }}
  details.info {{ display: inline-block; }}
  details.info > summary {{ list-style: none; cursor: pointer; width: 18px; height: 18px; line-height: 18px; text-align: center; border-radius: 50%; border: 1px solid var(--muted); color: var(--muted); font-size: 12px; font-style: italic; font-family: Georgia, serif; user-select: none; }}
  details.info > summary::-webkit-details-marker {{ display: none; }}
  details.info[open] {{ display: block; flex-basis: 100%; }}
  details.info[open] > summary {{ display: inline-block; }}
  .stapel-legend {{ display: flex; gap: 18px; margin: 10px 0 8px; font-size: 12px; color: var(--muted); }}
  .stapel-legend span {{ display: inline-flex; align-items: center; gap: 6px; }}
  .stapel-legend i {{ display: inline-block; width: 18px; height: 10px; border-radius: 2px; }}
  .stapel-legend .lg-nu {{ background: var(--accent); }}
  .stapel-legend .lg-prognos {{ border: 1.5px dashed var(--ok); background: color-mix(in srgb, var(--ok) 16%, transparent); box-sizing: border-box; }}
  .bar-nu {{ fill: var(--accent); }}
  .bar-forecast {{ fill-opacity: 0.16; stroke-width: 1.5; stroke-dasharray: 4 3; }}
  .bar-forecast.ok {{ fill: var(--ok); stroke: var(--ok); }}
  .bar-forecast.over {{ fill: var(--over); stroke: var(--over); }}
  .bar-pil {{ fill: var(--over); }}
  .bar-varde {{ fill: var(--ink); font-size: 11px; font-family: "Avenir Next", "Segoe UI", sans-serif; }}
  .bar-ny {{ fill: var(--ink); font-size: 9px; font-family: "Avenir Next", "Segoe UI", sans-serif; }}
  .bar-okant {{ fill: var(--muted); font-size: 11px; font-family: "Avenir Next", "Segoe UI", sans-serif; }}
  .bar-kvar {{ fill: var(--muted); font-size: 11px; font-family: "Avenir Next", "Segoe UI", sans-serif; }}
  .bar-kvar.over {{ fill: var(--over); }}
  .bar-alder {{ fill: var(--muted); font-size: 9px; font-family: "Avenir Next", "Segoe UI", sans-serif; }}
  .card {{ margin-top: 14px; overflow-x: auto; }}
  svg {{ width: 100%; height: auto; display: block; }}
  .chart-bg {{ fill: var(--chart); }}
  .grid {{ stroke: var(--grid); }}
  .grid-strong {{ stroke: var(--grid-strong); }}
  .axis {{ fill: var(--muted); font-size: 11px; font-family: "Avenir Next", "Segoe UI", sans-serif; }}
  .legend {{ display: flex; flex-wrap: wrap; gap: 10px 16px; list-style: none; padding: 8px 0 0; margin: 0; }}
  .legend i {{ display: inline-block; width: 10px; height: 10px; border-radius: 99px; margin-right: 6px; }}
  {_series_css()}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
  th, td {{ text-align: left; padding: 8px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }}
  th {{ color: var(--muted); font-weight: 600; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  @media (max-width: 640px) {{
    h1 {{ font-size: 1.6rem; }}
    .big {{ font-size: 1.4rem; }}
  }}
</style>
</head>
<body>
<main>
  <h1>AI-kvotmätare</h1>
  <p class="lede">Lokal logg. Sidan öppnas som fil och pratar inte med någon server. Uppdaterad { _esc(generated) }.</p>
  {banner}
  {_stapel(rows, clock)}
  {_latest(rows, clock)}
  {_prognos_avsnitt(rows, clock)}
  {_chart(rows, mode="timme", now=clock)}
  {_chart(rows, mode="dag", now=clock)}
  {_table(rows, "dag", "Förbrukning per dag")}
  {_table(rows, "vecka", "Förbrukning per vecka")}
  {_table(rows, "manad", "Förbrukning per månad")}
</main>
</body>
</html>
"""


def write_html(path, rows: list[Row], *, demo: bool = False, now: datetime | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(render(rows, demo=demo, now=now), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    os.chmod(path, 0o600)
