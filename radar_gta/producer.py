"""Daily news-to-Shorts production pipeline for Radar GTA Cloud."""

from __future__ import annotations

import argparse
import base64
import difflib
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .daily_ledger import DailyLedger, day_key

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "editorial.json"
STATE_PATH = ROOT / "state" / "seen.json"
OUTPUT_DIR = ROOT / "output"
VOICE_DIR = ROOT / ".cache" / "piper"
VOICE_NAME = "es_AR-daniela-high"
GEMINI_MODEL = "gemini-3.5-flash-lite"
YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
USER_AGENT = "RadarGTACloud/0.3 (+https://github.com/Federicocho08/radar-gta-cloud)"
TOPIC_WORDS = ("gta 6", "gta vi", "grand theft auto vi", "grand theft auto 6")
PALETTES = [
    ((8, 16, 34), (20, 42, 72), (52, 211, 190)),
    ((22, 13, 34), (54, 28, 62), (255, 180, 76)),
    ((8, 25, 31), (16, 61, 64), (100, 220, 150)),
    ((25, 17, 12), (72, 42, 30), (255, 125, 95)),
]


def load_config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def clean_html(value: str) -> str:
    value = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value or "")
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def entry_date(entry: Any) -> datetime | None:
    for field in ("published", "updated", "created"):
        raw = getattr(entry, field, None)
        if raw:
            try:
                value = parsedate_to_datetime(raw)
                if value.tzinfo is None:
                    value = value.replace(tzinfo=timezone.utc)
                return value.astimezone(timezone.utc)
            except (TypeError, ValueError, OverflowError):
                pass
    for field in ("published_parsed", "updated_parsed"):
        raw = getattr(entry, field, None)
        if raw:
            try:
                return datetime(*raw[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
    return None


def story_id(url: str, title: str) -> str:
    raw = (url.strip() or title.strip()).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def read_seen() -> set[str]:
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return set(state.get("seen_ids", []))
    except (FileNotFoundError, json.JSONDecodeError, AttributeError):
        return set()


def fetch_candidates(config: dict[str, Any], seen: set[str]) -> list[dict[str, Any]]:
    import feedparser
    import requests

    now = datetime.now(timezone.utc)
    max_age = timedelta(days=int(config["production"]["max_source_age_days"]))
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for feed_url in config["feeds"]:
        try:
            response = requests.get(
                feed_url,
                headers={"User-Agent": USER_AGENT},
                timeout=(10, 25),
            )
            response.raise_for_status()
            feed = feedparser.parse(response.content)
        except Exception as exc:
            print(f"WARNING: no se pudo leer {feed_url}: {exc}", file=sys.stderr)
            continue

        feed_title = clean_html(getattr(feed.feed, "title", "") or feed_url)
        for entry in feed.entries:
            title = clean_html(getattr(entry, "title", "") or "")
            link = (getattr(entry, "link", "") or "").strip()
            summary = clean_html(
                getattr(entry, "summary", "")
                or getattr(entry, "description", "")
                or ""
            )
            if not title or not link or link in seen_urls:
                continue
            searchable = (title + " " + summary).lower()
            if not any(word in searchable for word in TOPIC_WORDS):
                continue

            published = entry_date(entry)
            if published is None or now - published > max_age or published > now + timedelta(hours=2):
                continue
            if len(summary) < 35:
                summary = title

            identifier = story_id(link, title)
            if identifier in seen:
                continue

            normalized_title = re.sub(r"[^a-z0-9 ]", " ", title.lower())
            normalized_title = re.sub(r"\s+", " ", normalized_title).strip()
            duplicate = False
            for existing in candidates:
                other = re.sub(r"[^a-z0-9 ]", " ", existing["title"].lower())
                other = re.sub(r"\s+", " ", other).strip()
                if difflib.SequenceMatcher(None, normalized_title, other).ratio() >= 0.86:
                    duplicate = True
                    break
            if duplicate:
                continue

            source_obj = getattr(entry, "source", None)
            source_name = clean_html(getattr(source_obj, "title", "") or feed_title)
            candidates.append({
                "story_id": identifier,
                "title": title[:240],
                "summary": summary[:1600],
                "url": link,
                "source": source_name[:120],
                "published_at": published.isoformat(),
            })
            seen_urls.add(link)

    def editorial_priority(item: dict[str, Any]) -> tuple[int, str]:
        text = (item["title"] + " " + item["summary"]).lower()
        impact = sum(1 for word in ("rockstar", "postgame", "online", "fecha", "release", "delay", "retraso", "jugadores", "players", "gameplay", "precio", "price", "rumor", "polémica", "controversy", "story", "historia") if word in text)
        return impact, item["published_at"]

    # Prefer recent coverage, then editorial relevance within each weekly band.
    candidates.sort(
        key=lambda item: (
            -((now - datetime.fromisoformat(item["published_at"])).days // 7),
            *editorial_priority(item),
        ),
        reverse=True,
    )
    return candidates[: int(config["production"]["max_candidates"])]


def generate_scripts(candidates: list[dict[str, Any]], config: dict[str, Any], validation_attempt: int = 1) -> list[dict[str, Any]]:
    import requests

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Falta GEMINI_API_KEY. Seguí docs/SETUP.md para configurarla como secreto.")

    required_count = int(config["production"]["daily_video_count"])
    if len(candidates) < required_count:
        raise RuntimeError(
            f"Solo se encontraron {len(candidates)} noticias recientes y distintas; "
            f"se necesitan {required_count}. No se inventarán temas."
        )

    prompt = f"""
Sos el guionista editorial de Radar GTA, un canal argentino de noticias y análisis de GTA VI.
Generá exactamente {required_count} Shorts DIFERENTES usando exclusivamente las fuentes JSON.
TODO el contenido público debe estar en español rioplatense: títulos, portada, narración y descripción. Los títulos de YouTube deben estar en español, nunca copies el titular inglés de la fuente. Traducí y adaptá el sentido al español; conservá solo nombres propios y marcas en su idioma original. Ejemplo: "GTA 6 wins big at The Game Awards 2026" → "GTA 6 arrasó en los Game Awards 2026".
Cada video debe usar un story_id distinto. No inventes fechas, cifras, declaraciones, funciones,
personajes, mecánicas ni confirmaciones. No uses datos externos ni conocimiento propio que no
aparezca en las fuentes. Si el artículo habla de rumores, presentalos explícitamente como no
confirmados y atribuilos a la publicación. No describas ni reproduzcas material filtrado.
También sirven novedades pequeñas, declaraciones menores, detalles de tráilers oficiales y notas de contexto si aportan información verificable. Indicá la fecha o el contexto cuando la fuente no sea reciente. No conviertas artículos antiguos en noticias nuevas ni repitas el mismo hecho con titulares distintos.

Priorizá temas con impacto directo para jugadores: decisiones de Rockstar, historia, gameplay,
lanzamiento, funciones, controversias o dudas concretas. No descartes noticias técnicas: explicá
cómo afectan al jugador. Para cada noticia imaginá tres ganchos distintos y elegí internamente
el más claro y específico; devolvé solo el elegido. Empezá con una pregunta directa o dato
llamativo en el primer segundo, sin saludos ni introducciones genéricas. No uses clickbait ni
exageres. Confirmá el dato principal inmediatamente y explicá por qué importa. Cerrá, cuando
sea natural, con una pregunta breve y específica que invite a comentar, sin pedir interacción
de forma artificial. Si la fuente no permite una pregunta honesta, cerrá con el dato útil.

Cada narración debe tener entre 24 y 28 palabras habladas. Límite absoluto: nunca menos de
{config['editorial']['min_script_words']} ni más de {config['editorial']['max_script_words']} palabras.
Contá las palabras de cada narración antes de devolver el JSON. Si supera 28, reescribila más
corta y volvé a contar. No agregues frases de relleno, saludos ni despedidas. El título, la
portada y la descripción no forman parte de la narración. Usá un gancho concreto y un cierre útil. Usá español rioplatense natural, ritmo ágil y frases fáciles de narrar. No repitas
el mismo titular con otras palabras. Alterná enfoques de noticia, contexto, verificación y análisis.
No llames oficial a algo salvo que la fuente lo respalde claramente. No imites voces reales.
La personalidad de Radar GTA es la de un creador argentino entusiasmado por los videojuegos: cercano, curioso y expresivo, nunca apagado ni solemne. Abrí con una reacción natural como ¡Ojo con esto!, ¡Mirá esto! o ¿Sabías esto? cuando corresponda, alternando recursos para no sonar repetitivo. Usá puntuación expresiva y preguntas breves para marcar la entonación de Piper, con una sola exclamación o pregunta por guion como máximo. Variá el ritmo con frases cortas y palabras de énfasis. Para rumores, desmentidas o noticias negativas mantené energía y claridad sin fingir alegría. Evitá gritar, exagerar o prometer novedades. No agregues palabras de relleno.

Devolvé SOLO JSON válido con esta forma:
{{
  "videos": [
    {{
      "story_id": "uno de los IDs suministrados",
      "format": "noticia|contexto|verificacion|analisis",
      "title": "título en español para YouTube de hasta 70 caracteres",
      "headline": "frase de portada de hasta 7 palabras",
      "narration": "narración completa",
      "description": "descripción original y breve",
      "tags": ["GTA VI", "GTA 6", "Rockstar Games"]
    }}
  ]
}}

FUENTES:
{json.dumps(candidates, ensure_ascii=False)}
"""
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent"
    )
    request_body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.65,
            "maxOutputTokens": 4500,
        },
    }
    response = None
    for attempt in range(5):
        try:
            response = requests.post(
                url,
                params={"key": api_key},
                json=request_body,
                headers={"Content-Type": "application/json"},
                timeout=(20, 120),
            )
        except requests.RequestException as exc:
            if attempt == 4:
                raise RuntimeError(
                    f"Gemini no respondió después de cinco intentos: {type(exc).__name__}. "
                    "No se publicará nada."
                ) from exc
            delay = min(15 * (2 ** attempt), 120)
            print(
                f"Gemini no respondió (intento {attempt + 1}/5); "
                f"nuevo intento en {delay} segundos.",
                file=sys.stderr,
            )
            time.sleep(delay)
            continue

        if response.status_code in (429, 500, 502, 503, 504) and attempt < 4:
            retry_after = response.headers.get("Retry-After", "")
            try:
                delay = min(max(int(retry_after), 5), 120) if retry_after else min(15 * (2 ** attempt), 120)
            except ValueError:
                delay = min(15 * (2 ** attempt), 120)
            print(
                f"Gemini respondió HTTP {response.status_code} "
                f"(intento {attempt + 1}/5); nuevo intento en {delay} segundos.",
                file=sys.stderr,
            )
            time.sleep(delay)
            continue
        break

    if response is None:
        raise RuntimeError("Gemini no devolvió una respuesta.")
    if response.status_code == 429:
        raise RuntimeError(
            "Gemini agotó la cuota o el límite de velocidad incluso después de reintentar. "
            "No se publicará nada."
        )
    response.raise_for_status()
    data = response.json()
    try:
        raw = data["candidates"][0]["content"]["parts"][0]["text"]
        result = json.loads(raw)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Gemini no devolvió el JSON esperado: {exc}") from exc

    videos = result.get("videos")
    if not isinstance(videos, list) or len(videos) != required_count:
        raise RuntimeError(f"Gemini no devolvió exactamente {required_count} guiones.")
    by_id = {item["story_id"]: item for item in candidates}
    used: set[str] = set()
    clean: list[dict[str, Any]] = []

    for index, video in enumerate(videos, start=1):
        identifier = str(video.get("story_id", ""))
        if identifier not in by_id or identifier in used:
            raise RuntimeError(f"Los guiones deben usar {required_count} fuentes distintas y válidas.")
        used.add(identifier)
        narration = re.sub(r"\s+", " ", str(video.get("narration", ""))).strip()
        word_count = len(re.findall(r"\b[\wÁÉÍÓÚÜÑáéíóúüñ]+\b", narration))
        minimum = int(config["editorial"]["min_script_words"])
        maximum = int(config["editorial"]["max_script_words"])
        if not minimum <= word_count <= maximum:
            message = f"El guion {index} tiene {word_count} palabras; se requieren {minimum} a {maximum}."
            if validation_attempt < 4:
                print(f"{message} Reintentando generación ({validation_attempt}/4).", file=sys.stderr)
                return generate_scripts(candidates, config, validation_attempt + 1)
            raise RuntimeError(f"{message} Agotados los reintentos de validación.")
        title = str(video.get("title", "")).strip()[:70]
        headline = str(video.get("headline", "")).strip()[:80]
        description = str(video.get("description", "")).strip()
        if not title or not headline or not description:
            raise RuntimeError(f"Al guion {index} le falta título, portada o descripción.")
        # Catch obvious English headlines without rejecting English proper names.
        english = set(re.findall(r"[a-z]+", title.lower())) & {
            "wins", "appears", "cancelled", "canceled", "reported", "cut",
            "songs", "from", "after", "before", "with", "without", "will",
            "new", "release", "launch", "announced", "confirms", "reveals",
            "how", "why", "what", "when", "could", "would", "says"
        }
        if english:
            if validation_attempt < 4:
                print(f"Título {index} parece estar en inglés; regenerando el lote.", file=sys.stderr)
                return generate_scripts(candidates, config, validation_attempt + 1)
            raise RuntimeError(f"Título {index} parece estar en inglés; se detiene la publicación.")
        tags = video.get("tags", [])
        if not isinstance(tags, list):
            tags = []
        clean.append({
            "index": index,
            "story_id": identifier,
            "format": str(video.get("format", "noticia"))[:30],
            "title": title,
            "headline": headline,
            "narration": narration,
            "description": description,
            "tags": [str(tag)[:30] for tag in tags[:15]],
            "source": by_id[identifier],
            "video_file": "",
        })
    return clean


def require_voice_files() -> Path:
    model = VOICE_DIR / f"{VOICE_NAME}.onnx"
    config = VOICE_DIR / f"{VOICE_NAME}.onnx.json"
    if not model.exists() or not config.exists():
        raise RuntimeError("No se encontró el modelo Piper argentino. Revisá el paso Download Argentine voice model.")
    return model


def synthesize_audio(text: str, output_wav: Path, model: Path) -> float:
    command = [
        sys.executable, "-m", "piper",
        "--model", str(model),
        "--output_file", str(output_wav),
    ]
    subprocess.run(
        command,
        input=text.strip() + "\n",
        text=True,
        check=True,
        timeout=240,
    )
    with wave.open(str(output_wav), "rb") as audio:
        frames = audio.getnframes()
        rate = audio.getframerate()
    duration = frames / float(rate)
    if not 11 <= duration <= 15:
        # Normalize moderate TTS variation without changing pitch.
        tempo = duration / 13.0
        if not 0.5 <= tempo <= 2.0:
            raise RuntimeError(f"Duración de voz fuera de rango corregible: {duration:.1f} segundos.")
        normalized = output_wav.with_name(output_wav.stem + "_normalized.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(output_wav),
             "-filter:a", f"atempo={tempo:.8f}", str(normalized)],
            check=True, timeout=240,
        )
        normalized.replace(output_wav)
        with wave.open(str(output_wav), "rb") as audio:
            duration = audio.getnframes() / float(audio.getframerate())
        print(f"Voice duration normalized to {duration:.2f}s", flush=True)
    if not 11 <= duration <= 15:
        raise RuntimeError(f"Duración de voz inesperada: {duration:.1f} segundos.")
    return duration


def split_caption_chunks(narration: str, max_words: int = 7) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", narration.strip())
    chunks: list[str] = []
    for sentence in sentences:
        words = sentence.split()
        while words:
            chunks.append(" ".join(words[:max_words]))
            words = words[max_words:]
    return chunks


def srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def create_srt(narration: str, duration: float, path: Path) -> None:
    chunks = split_caption_chunks(narration, max_words=4)
    weights = [max(1, len(chunk.split())) for chunk in chunks]
    total = sum(weights)
    cursor = 0.0
    lines: list[str] = []
    for index, (chunk, weight) in enumerate(zip(chunks, weights), start=1):
        segment = duration * weight / total
        start = cursor
        end = duration if index == len(chunks) else cursor + segment
        lines.append(f"{index}\n{srt_timestamp(start)} --> {srt_timestamp(end)}\n{chunk}\n")
        cursor = end
    path.write_text("\n".join(lines), encoding="utf-8")


def wrap_for_width(draw: Any, text: str, font: Any, max_width: int) -> str:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = (current + " " + word).strip()
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return "\n".join(lines)


def create_cover(video: dict[str, Any], out_path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    width, height = 1080, 1920
    top, bottom, accent = PALETTES[(video["index"] - 1) % len(PALETTES)]
    image = Image.new("RGB", (width, height), top)
    pixels = image.load()
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(int(top[i] * (1 - ratio) + bottom[i] * ratio) for i in range(3))
        for x in range(width):
            pixels[x, y] = color

    draw = ImageDraw.Draw(image, "RGBA")
    center = (850, 700)
    for radius in (180, 330, 480, 630, 780):
        draw.ellipse(
            (center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius),
            outline=(*accent, 48),
            width=3,
        )
    for x in range(50, width, 110):
        draw.line((x, 0, x, height), fill=(255, 255, 255, 14), width=1)
    for y in range(120, height, 120):
        draw.line((0, y, width, y), fill=(255, 255, 255, 12), width=1)
    for i in range(12):
        x = (i * 137 + 80) % width
        y = 1000 + (i * 79) % 700
        draw.rectangle(
            (x, y, x + 60 + (i % 4) * 25, y + 35 + (i % 5) * 15),
            fill=(4, 8, 18, 120),
        )

    fonts = "/usr/share/fonts/truetype/dejavu"
    font_brand = ImageFont.truetype(f"{fonts}/DejaVuSans-Bold.ttf", 34)
    font_label = ImageFont.truetype(f"{fonts}/DejaVuSans-Bold.ttf", 25)
    font_head = ImageFont.truetype(f"{fonts}/DejaVuSans-Bold.ttf", 88)
    font_bottom = ImageFont.truetype(f"{fonts}/DejaVuSans.ttf", 27)

    draw.rounded_rectangle(
        (64, 76, 610, 152), radius=26,
        fill=(0, 0, 0, 100), outline=(*accent, 150), width=2,
    )
    draw.text((94, 98), "RADAR GTA", font=font_brand, fill=(255, 255, 255, 255))
    draw.text((68, 250), f"GTA VI  /  {video['format'].upper()}", font=font_label, fill=(*accent, 255))
    headline = wrap_for_width(draw, video["headline"].upper(), font_head, 930)
    draw.multiline_text(
        (65, 430), headline, font=font_head, fill=(255, 255, 255, 255),
        spacing=18, stroke_width=2, stroke_fill=(0, 0, 0, 110),
    )
    draw.rounded_rectangle(
        (64, 1510, 1016, 1690), radius=34,
        fill=(0, 0, 0, 105), outline=(*accent, 130), width=2,
    )
    draw.text((98, 1550), "NOTICIAS • CONTEXTO • ANÁLISIS", font=font_label, fill=(255, 255, 255, 230))
    draw.text((98, 1610), f"Fuente: {video['source']['source'][:58]}", font=font_bottom, fill=(225, 232, 244, 240))
    draw.text((68, 1800), "INFORMACIÓN CON FUENTES · RADAR GTA", font=font_label, fill=(220, 230, 245, 220))
    image.save(out_path, quality=94)


def render_video(video: dict[str, Any], workdir: Path, model: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    audio = workdir / "voice.wav"
    cover = workdir / "cover.png"
    subtitles = workdir / "captions.srt"
    output = workdir / "radar_gta_short.mp4"

    duration = synthesize_audio(video["narration"], audio, model)
    create_cover(video, cover)
    create_srt(video["narration"], duration, subtitles)

    subtitle_path = str(subtitles.resolve()).replace("\\", "\\\\").replace(":", "\\:")
    force_style = (
        "FontName=DejaVu Sans,FontSize=36,Bold=1,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00101010,BorderStyle=1,Outline=3,Shadow=0,"
        "Alignment=2,MarginV=360"
    )
    video_filter = (
        "scale=1188:2112,"
        "zoompan=z='min(zoom+0.00035,1.06)':d=1:"
        "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,"
        f"subtitles='{subtitle_path}':force_style='{force_style}'"
    )
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-loop", "1", "-framerate", "30", "-i", str(cover),
        "-i", str(audio),
        "-vf", video_filter,
        "-map", "0:v:0", "-map", "1:a:0",
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        str(output),
    ]
    subprocess.run(command, check=True, timeout=300)
    if not output.exists() or output.stat().st_size < 100_000:
        raise RuntimeError("FFmpeg no generó un MP4 válido.")
    video["video_file"] = str(output)
    video["duration_seconds"] = round(duration, 2)
    return output


def build_description(video: dict[str, Any]) -> str:
    source = video["source"]
    tags = " ".join("#" + re.sub(r"[^A-Za-z0-9]", "", tag) for tag in video["tags"][:8])
    return (
        f"{video['description']}\n\n"
        f"Fuente consultada: {source['source']} — {source['url']}\n"
        "Radar GTA: noticias y análisis. Los rumores se identifican como no confirmados. "
        "Gráficos y narración originales; no se incluye material de terceros.\n\n"
        f"{tags} #Shorts"
    )[:4900]


def next_publish_slots(config: dict[str, Any], count: int, allow_partial: bool = False, occupied: set[str] | None = None, now: datetime | None = None) -> list[datetime]:
    local_tz = ZoneInfo(config["timezone"])
    now = now or datetime.now(local_tz)
    occupied = occupied or set()
    slots: list[datetime] = []
    # Automatic production must never silently schedule tomorrow's batch.
    automatic = os.environ.get("AUTO_PUBLISH", "false").lower() == "true"
    for day_offset in range(0, 1 if automatic else 4):
        date = (now + timedelta(days=day_offset)).date()
        for clock in config["production"]["publish_times"]:
            hour, minute = (int(part) for part in clock.split(":"))
            candidate = datetime(date.year, date.month, date.day, hour, minute, tzinfo=local_tz)
            if candidate > now + timedelta(minutes=20) and candidate.isoformat() not in occupied:
                slots.append(candidate)
            if len(slots) == count:
                return slots
    if automatic and allow_partial:
        return slots
    raise RuntimeError("No quedan suficientes horarios para el lote.")


def upload_to_youtube(video: dict[str, Any], publish_at: datetime, config: dict[str, Any]) -> str:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not all((client_id, client_secret, refresh_token)):
        raise RuntimeError("Faltan secretos de OAuth de YouTube. Seguí docs/SETUP.md.")

    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        # Refresh with the scopes originally granted to this token; requesting a
        # different scope here can cause Google's invalid_scope error.
    )
    credentials.refresh(Request())
    youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)

    scheduled_utc = (
        publish_at.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )
    body = {
        "snippet": {
            "defaultLanguage": "es-AR",
            "defaultAudioLanguage": "es-AR",
            "title": video["title"][:100],
            "description": build_description(video),
            "tags": video["tags"][:15],
            "categoryId": str(config["publishing"]["category_id"]),
            "defaultLanguage": "es",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": scheduled_utc,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video["video_file"], mimetype="video/mp4", resumable=True)
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
        notifySubscribers=bool(config["publishing"]["notify_subscribers"]),
    )
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Subida {int(status.progress() * 100)}%: {video['title']}")
    video_id = response.get("id")
    if not video_id:
        raise RuntimeError("YouTube no devolvió el ID del video.")
    return str(video_id)


def persist_seen(story_id_value: str) -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repository = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repository:
        print("WARNING: no se pudo guardar el historial de noticias.", file=sys.stderr)
        return

    import requests

    api_url = f"https://api.github.com/repos/{repository}/contents/state/seen.json"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    response = requests.get(api_url, headers=headers, timeout=20)
    sha = None
    current: dict[str, Any] = {"seen_ids": []}
    if response.status_code == 200:
        payload = response.json()
        sha = payload.get("sha")
        try:
            encoded = payload.get("content", "").replace("\n", "")
            current = json.loads(base64.b64decode(encoded).decode("utf-8"))
        except Exception:
            current = {"seen_ids": []}
    elif response.status_code != 404:
        response.raise_for_status()

    ids = list(dict.fromkeys(current.get("seen_ids", []) + [story_id_value]))[-250:]
    new_content = json.dumps({"seen_ids": ids}, ensure_ascii=False, indent=2) + "\n"
    body: dict[str, Any] = {
        "message": "chore: update published story history",
        "content": base64.b64encode(new_content.encode("utf-8")).decode("ascii"),
        "branch": "main",
    }
    if sha:
        body["sha"] = sha
    saved = requests.put(api_url, headers=headers, json=body, timeout=20)
    saved.raise_for_status()


def self_test() -> int:
    assert len(split_caption_chunks("Una dos tres. Cuatro cinco seis.")) == 2
    assert srt_timestamp(1.234) == "00:00:01,234"
    assert len(next_publish_slots(load_config(), 4, now=datetime(2030, 1, 1, 0, 0, tzinfo=ZoneInfo(load_config()["timezone"])))) == 4
    model = require_voice_files()
    sample = {
        "index": 1,
        "format": "verificacion",
        "headline": "Una prueba de Radar GTA",
        "narration": (
            "Esta es una prueba de la voz argentina de Radar GTA. "
            "Estamos verificando que el audio, los subtítulos y el video vertical "
            "se puedan generar correctamente en la nube. También comprobamos que el formato sea compatible con los teléfonos, que los subtítulos sean legibles y que el video esté listo para publicarse automáticamente en nuestro canal."
        ),
        "source": {"source": "Prueba interna"},
    }
    with tempfile.TemporaryDirectory() as temp_dir:
        result = render_video(sample, Path(temp_dir), model)
        if not result.exists():
            raise RuntimeError("La prueba de renderizado no produjo un MP4.")
    print("Self-test OK: horarios, subtítulos, Piper TTS y FFmpeg.")
    return 0


def run_pipeline() -> int:
    config = load_config()
    auto_publish = (os.environ.get("AUTO_PUBLISH", "false").lower() == "true" and config["publishing"]["enabled"] and not config["editorial"]["require_human_review_before_publish"])
    if auto_publish:
        required = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
        missing = [name for name in required if not os.environ.get(name, "").strip()]
        if missing:
            raise RuntimeError("Faltan secretos de YouTube: " + ", ".join(missing))

    ledger = DailyLedger(day_key(config["timezone"])) if auto_publish else None
    slots = next_publish_slots(config, 4, allow_partial=auto_publish, occupied=set(ledger.data["slots"]) if ledger else None)
    if auto_publish and not slots:
        print("No quedan horarios disponibles hoy; se omite el lote.")
        return 0

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for child in OUTPUT_DIR.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()

    candidates = fetch_candidates(config, read_seen())
    print(f"Noticias recientes encontradas: {len(candidates)}")
    videos = generate_scripts(candidates, config)[:len(slots)]
    model = require_voice_files()

    metadata: list[dict[str, Any]] = []
    for video in videos:
        folder = OUTPUT_DIR / f"{video['index']:02d}-{video['story_id']}"
        render_video(video, folder, model)
        video["description"] = build_description(video)
        (folder / "script.txt").write_text(
            f"{video['title']}\n\n{video['narration']}\n\n"
            f"Fuente: {video['source']['source']}\n{video['source']['url']}\n",
            encoding="utf-8",
        )

    slots = slots[:len(videos)]
    if ledger and any(slot.date().isoformat() != ledger.date for slot in slots):
        raise RuntimeError("Los horarios no pertenecen al día del historial; no se subirá nada.")
    for video, publish_at in zip(videos, slots):
        video["scheduled_local"] = publish_at.isoformat()
        video["video_file"] = str(
            (OUTPUT_DIR / f"{video['index']:02d}-{video['story_id']}" / "radar_gta_short.mp4")
            .relative_to(ROOT)
        )
        metadata.append({
            key: video[key]
            for key in ("index", "story_id", "format", "title", "headline", "narration",
                        "description", "tags", "source", "scheduled_local", "video_file",
                        "duration_seconds")
        })

    (OUTPUT_DIR / "manifest.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if auto_publish:
        # Validate OAuth before reserving a slot: authentication failures cannot upload a video.
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        Credentials(
            token=None,
            refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"].strip(),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["YOUTUBE_CLIENT_ID"].strip(),
            client_secret=os.environ["YOUTUBE_CLIENT_SECRET"].strip(),
        ).refresh(Request())
        print(f"AUTO_PUBLISH=true: programando {len(videos)} Shorts.")
        for video, publish_at in zip(videos, slots):
            key = ledger.claim(publish_at, video)
            youtube_id = upload_to_youtube(video, publish_at, config)
            ledger.confirm(key, youtube_id)
            print(f"Programado: https://youtube.com/shorts/{youtube_id} — {publish_at.isoformat()}")
            persist_seen(video["story_id"])
    else:
        print("AUTO_PUBLISH=false: no se publicó nada; los MP4 quedan como artefactos.")
    print(f"Producción terminada: {len(videos)} videos en {OUTPUT_DIR}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Radar GTA daily Shorts producer")
    parser.add_argument("--self-test", action="store_true", help="render a test video")
    args = parser.parse_args()
    try:
        if args.self_test:
            return self_test()
        return run_pipeline()
    except subprocess.CalledProcessError as exc:
        print(f"ERROR: falló un comando externo: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
