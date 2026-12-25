from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse
from typing import Callable, Awaitable

from config import Settings
from services.progress import format_download_progress, humanbytes
from utils.logging_config import redact_command, safe_url_label
from utils.models import DownloadArtifact, DownloadOption, ParsedInput


VIDEO_EXTENSIONS = {"mp4", "mkv", "webm", "mov"}
AUDIO_EXTENSIONS = {"mp3", "m4a", "aac", "wav", "flac", "opus", "weba"}
logger = logging.getLogger(__name__)


def _writable_cookie_copy(source: str, settings: Settings, prefix: str) -> str | None:
    src = Path(source)
    if not src.is_file():
        return None
    try:
        settings.work_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix=prefix, suffix=".txt", dir=settings.work_dir, delete=False
        ) as output:
            dest = Path(output.name)
            dest.chmod(0o600)
            with src.open("rb") as original:
                shutil.copyfileobj(original, output)
        return str(dest)
    except OSError:
        if "dest" in locals():
            dest.unlink(missing_ok=True)
        return None


def _cleanup_cookie_copy(command: list[str]) -> None:
    try:
        index = command.index("--cookies")
        path = Path(command[index + 1])
        if path.name.startswith(("instagram_ytdlp_cookies-", "tiktok_ytdlp_cookies-")):
            path.unlink(missing_ok=True)
    except (ValueError, IndexError, OSError):
        pass


def _command_base(parsed_input: ParsedInput, settings: Settings) -> list[str]:
    command = [
        "yt-dlp",
        "--no-warnings",
        "--user-agent",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    ]
    if settings.http_proxy:
        command.extend(["--proxy", settings.http_proxy])
    if parsed_input.username:
        command.extend(["--username", parsed_input.username])
    if parsed_input.password:
        command.extend(["--password", parsed_input.password])
    host = (urlparse(parsed_input.source_url).hostname or "").lower()
    # ponytail: Reuse GALLERY_DL_COOKIES until Instagram tools need separate credentials.
    if host == "instagram.com" or host.endswith(".instagram.com"):
        cookie = _writable_cookie_copy(
            settings.gallery_dl_cookies, settings, "instagram_ytdlp_cookies-"
        )
    elif host == "tiktok.com" or host.endswith(".tiktok.com"):
        cookie = _writable_cookie_copy(settings.tiktok_cookies, settings, "tiktok_ytdlp_cookies-")
    else:
        cookie = ""
    if cookie and Path(cookie).is_file():
        command.extend(["--cookies", cookie])
    return command


async def _run_command(
    command: list[str],
    cwd: Path | None = None,
    progress_callback: Callable[[dict], Awaitable[None]] | None = None,
) -> tuple[str, str]:
    logger.debug("Running yt-dlp command | cwd=%s command=%s", cwd, redact_command(command))
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=str(cwd) if cwd else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    stderr_data = b""
    while True:
        line = await process.stderr.readline()
        if not line:
            break
        line_text = line.decode(errors="replace").strip()
        stderr_data += line
        # Parse yt-dlp progress lines: [download] 54.2% of 1.23MiB at 3.45MiB/s ETA 00:02
        progress_match = re.match(
            r"\[download\]\s+([\d.]+)%\s+of\s+([\d.]+)\s+([KMGT]?i?B)\sat\s+([\d.]+)\s+([KMGT]?i?B)/s\s+ETA\s+(\d{2}:\d{2})",
            line_text,
        )
        if progress_match and progress_callback:
            percentage = float(progress_match.group(1))
            total_str = progress_match.group(2) + " " + progress_match.group(3)
            speed_str = progress_match.group(5) + " " + progress_match.group(6)
            eta = int(progress_match.group(7))
            await progress_callback({
                "status": "downloading",
                "percentage": percentage,
                "total": total_str,  # Total file size from "of X"
                "speed": speed_str,
                "eta": eta,
            })
        elif progress_match and not progress_callback:
            logger.debug("yt-dlp progress | %s", line_text)

    stdout, stderr = await process.communicate()
    stderr_text = stderr.decode().strip() or stderr_data.decode().strip()
    _cleanup_cookie_copy(command)
    if process.returncode != 0:
        error_text = stderr_text or stdout.decode().strip() or "yt-dlp failed"
        logger.warning(
            "yt-dlp command failed | cwd=%s command=%s error=%s",
            cwd,
            redact_command(command),
            error_text.splitlines()[0],
        )
        raise RuntimeError(error_text)
    return stdout.decode().strip(), stderr_text


def _is_audio_only(format_note: str | None) -> bool:
    return bool(format_note and "audio only" in format_note.lower())


def _label_for_format(format_data: dict, index: int) -> str:
    format_note = (
        format_data.get("format_note")
        or format_data.get("format")
        or f"Format {index + 1}"
    )
    size = format_data.get("filesize") or format_data.get("filesize_approx") or 0
    ext = format_data.get("ext", "")
    height = format_data.get("height")
    quality = f"{height}p" if height else format_note
    size_part = f" · {humanbytes(size)}" if size else ""
    ext_part = f" ({ext})" if ext else ""
    return f"🎬 {quality}{ext_part}{size_part}".strip()


def _ext_from_url(url: str) -> str | None:
    suffix = Path(urlparse(url).path).suffix
    return suffix.lstrip(".") if suffix else None


def _option_id(prefix: str, index: int) -> str:
    return f"{prefix}{index}"


async def probe_url(parsed_input: ParsedInput, settings: Settings) -> dict:
    command = _command_base(parsed_input, settings)
    command.extend(["--allow-dynamic-mpd", "--dump-single-json", parsed_input.source_url])
    logger.info("Probing source with yt-dlp | source=%s", safe_url_label(parsed_input.source_url))
    stdout, _ = await _run_command(command)
    if "\n" in stdout:
        stdout = stdout.splitlines()[0]
    payload = json.loads(stdout)
    logger.info(
        "Probe complete | source=%s title=%s extractor=%s",
        safe_url_label(parsed_input.source_url),
        payload.get("title", "-"),
        payload.get("extractor_key", payload.get("extractor", "-")),
    )
    return payload


def build_quick_youtube_options() -> list[DownloadOption]:
    return [
        DownloadOption(
            option_id="quick_audio",
            label="🎵 Audio",
            send_type="audio",
            mode="youtube_quick",
        ),
        DownloadOption(
            option_id="quick_video",
            label="🎬 Video",
            send_type="video",
            mode="youtube_quick",
        ),
    ]


def build_ytdlp_options(info: dict) -> list[DownloadOption]:
    options: list[DownloadOption] = []
    formats = info.get("formats") or []
    for index, format_data in enumerate(formats):
        format_note = format_data.get("format_note") or format_data.get("format")
        if format_note and "dash" in format_note.lower():
            continue
        if _is_audio_only(format_note):
            continue
        ext = format_data.get("ext")
        format_id = format_data.get("format_id")
        if not ext or not format_id:
            continue
        options.append(
            DownloadOption(
                option_id=_option_id("fmt", len(options)),
                label=_label_for_format(format_data, index),
                send_type="video",
                mode="ytdlp_format",
                format_id=str(format_id),
                file_ext=ext,
            )
        )

    if info.get("duration"):
        for quality in ("64k", "128k", "320k"):
            options.append(
                DownloadOption(
                    option_id=_option_id("audio", len(options)),
                    label=f"🎵 MP3 · {quality}",
                    send_type="audio",
                    mode="ytdlp_audio",
                    file_ext="mp3",
                    audio_quality=quality,
                )
            )
    return options


def build_ytdlp_fallback_options() -> list[DownloadOption]:
    """Build a generic yt-dlp option when probing did not return formats.

    Some TikTok and Instagram links can still be downloaded by yt-dlp even
    when the metadata probe fails. Keep that attempt ahead of gallery-dl.
    """
    return [
        DownloadOption(
            option_id="ytdlp_best",
            label="⬇️ Download media",
            send_type="video",
            mode="ytdlp_format",
            format_id="best",
        )
    ]


def build_direct_options(
    parsed_input: ParsedInput, info: dict | None = None
) -> list[DownloadOption]:
    ext = None
    source_url = parsed_input.source_url
    if info:
        ext = info.get("ext")
    if not ext:
        ext = _ext_from_url(source_url)

    send_type = "document"
    if ext and ext.lower() in VIDEO_EXTENSIONS:
        send_type = "video"
    elif ext and ext.lower() in AUDIO_EXTENSIONS:
        send_type = "audio"

    options = [
        DownloadOption(
            option_id="direct_primary",
            label="🎬 Send as media" if send_type != "document" else "📄 Send as document",
            send_type=send_type,
            mode="direct",
            file_ext=ext,
        )
    ]
    if send_type != "document":
        options.append(
            DownloadOption(
                option_id="direct_document",
                label="📄 Send as document",
                send_type="document",
                mode="direct",
                file_ext=ext,
            )
        )
    return options


def _pick_downloaded_file(work_dir: Path) -> Path:
    files = [
        path
        for path in work_dir.rglob("*")
        if path.is_file()
        and not path.name.endswith(".part")
        and path.suffix.lower() not in {".json", ".jpg", ".jpeg", ".png", ".webp"}
    ]
    if not files:
        discovered = sorted(
            str(path.relative_to(work_dir))
            for path in work_dir.rglob("*")
            if path.is_file()
        )
        logger.warning(
            "No downloaded media file found | work_dir=%s files=%s",
            work_dir,
            discovered,
        )
        raise RuntimeError("No file was downloaded")
    files.sort(key=lambda item: item.stat().st_mtime, reverse=True)
    return files[0]


def _caption_from_info(info: dict, fallback: str) -> str:
    title = info.get("title")
    webpage = info.get("webpage_url")
    if title and webpage:
        return f'<b><a href="{webpage}">{title}</a></b>'
    return title or fallback


async def download_quick_youtube(
    parsed_input: ParsedInput,
    option: DownloadOption,
    settings: Settings,
    work_dir: Path,
    progress_callback: Callable[[dict], Awaitable[None]] | None = None,
) -> DownloadArtifact:
    info = await probe_url(parsed_input, settings)
    work_dir = work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    command = _command_base(parsed_input, settings)
    output_template = str(work_dir / "%(title)s [%(id)s].%(ext)s")

    if option.option_id == "quick_audio":
        command.extend(
            [
                "-f",
                "bestaudio",
                "--extract-audio",
                "--audio-format",
                "mp3",
                "-o",
                output_template,
                parsed_input.source_url,
            ]
        )
        send_type = "audio"
    else:
        command.extend(
            [
                "-f",
                "best[ext=mp4]/best",
                "-o",
                output_template,
                parsed_input.source_url,
            ]
        )
        send_type = "video"

    logger.info(
        "Starting quick YouTube download | source=%s mode=%s work_dir=%s",
        safe_url_label(parsed_input.source_url),
        option.option_id,
        work_dir,
    )
    await _run_command(command, cwd=work_dir, progress_callback=progress_callback)
    file_path = _pick_downloaded_file(work_dir)
    logger.info(
        "Quick YouTube download complete | file=%s bytes=%s send_type=%s",
        file_path.name,
        file_path.stat().st_size,
        send_type,
    )
    return DownloadArtifact(
        path=file_path,
        file_name=file_path.name,
        send_type=send_type,
        caption=_caption_from_info(info, file_path.stem),
    )


async def download_selected_format(
    parsed_input: ParsedInput,
    option: DownloadOption,
    info: dict,
    settings: Settings,
    work_dir: Path,
    progress_callback: Callable[[dict], Awaitable[None]] | None = None,
) -> DownloadArtifact:
    work_dir = work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    command = _command_base(parsed_input, settings)
    output_template = str(work_dir / "%(title)s [%(id)s].%(ext)s")

    if option.mode == "ytdlp_audio":
        command.extend(
            [
                "--extract-audio",
                "--audio-format",
                option.file_ext or "mp3",
                "--audio-quality",
                option.audio_quality or "128k",
                "-o",
                output_template,
                parsed_input.source_url,
            ]
        )
        send_type = "audio"
    else:
        # =========================================================================
        # ⬇️ BAGIAN INI YANG DIGANTI ⬇️
        # =========================================================================
        format_selector = option.format_id or "best"
        is_yt = "youtube" in parsed_input.source_url or "youtu.be" in parsed_input.source_url
        if is_yt:
            format_selector = f"{format_selector}+bestaudio"

        command.extend([
            "-f",
            format_selector,
        ])

        # Hanya pasang embed-subs untuk YouTube agar tidak memicu error di TikTok/IG
        if is_yt:
            command.append("--embed-subs")

        command.extend([
            "-o",
            output_template,
            parsed_input.source_url,
        ])
        send_type = option.send_type
        # =========================================================================

    logger.info(
        "Starting yt-dlp format download | source=%s mode=%s format=%s send_type=%s work_dir=%s",
        safe_url_label(parsed_input.source_url),
        option.mode,
        option.format_id or option.audio_quality or option.file_ext or "-",
        send_type,
        work_dir,
    )
    await _run_command(command, cwd=work_dir, progress_callback=progress_callback)
    file_path = _pick_downloaded_file(work_dir)
    logger.info(
        "yt-dlp format download complete | file=%s bytes=%s send_type=%s",
        file_path.name,
        file_path.stat().st_size,
        send_type,
    )
    return DownloadArtifact(
        path=file_path,
        file_name=file_path.name,
        send_type=send_type,
        caption=_caption_from_info(info, file_path.stem),
    )
