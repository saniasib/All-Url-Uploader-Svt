from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Callable, Awaitable
import httpx
from PIL import Image

from config import Settings
from utils.logging_config import redact_command, safe_url_label
from utils.models import DownloadArtifact, DownloadOption, ParsedInput

logger = logging.getLogger(__name__)


async def _run_command(
    command: list[str],
    cwd: Path | None = None,
    progress_callback: Callable[[dict], Awaitable[None]] | None = None,
) -> tuple[str, str]:
    logger.debug(
        "Running gallery-dl command | cwd=%s command=%s",
        cwd,
        redact_command(command),
    )

    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=str(cwd) if cwd else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    stdout_lines = []
    stderr_lines = []

    async def read_stream(stream, lines_list, is_stdout=True):
        while True:
            line = await stream.readline()
            if not line:
                break
            line_text = line.decode(errors="replace").strip()
            lines_list.append(line_text)
            if progress_callback and is_stdout and "Downloading" in line_text and "%" in line_text:
                try:
                    parts = line_text.split()
                    for part in parts:
                        if part.endswith('%'):
                            percentage = float(part[:-1])
                            await progress_callback({
                                "status": "downloading",
                                "percentage": percentage,
                            })
                            break
                except (ValueError, IndexError):
                    pass

    # Read both streams concurrently to avoid deadlock
    await asyncio.gather(
        read_stream(process.stdout, stdout_lines, is_stdout=True),
        read_stream(process.stderr, stderr_lines, is_stdout=False),
    )

    await process.wait()

    stdout_text = "\n".join(stdout_lines).strip()
    stderr_text = "\n".join(stderr_lines).strip()

    if process.returncode != 0:
        error_text = stderr_text or stdout_text or "gallery-dl failed"

        logger.warning(
            "gallery-dl command failed | cwd=%s command=%s error=%s",
            cwd,
            redact_command(command),
            error_text.splitlines()[0] if error_text else error_text,
        )

        raise RuntimeError(error_text)
    return stdout_text, stderr_text


def _pick_cookie_file() -> str | None:
    env_cookie = os.environ.get("GALLERY_DL_COOKIES", "").strip()
    candidates = [Path(env_cookie)] if env_cookie else []
    candidates.append(Path("cookies.txt"))
    return next((str(path) for path in candidates if path.is_file()), None)


def _convert_webp_to_jpg(folder: Path) -> None:
    try:
        from PIL import Image
    except Exception as e:
        logger.warning("[webp] PIL not available: %s", e)
        return

    for root, _, files in os.walk(folder):
        for fn in files:
            if not fn.lower().endswith(".webp"):
                continue
            src = os.path.join(root, fn)
            dst = os.path.splitext(src)[0] + ".jpg"
            try:
                im = Image.open(src).convert("RGB")
                im.save(dst, "JPEG", quality=95)
                os.remove(src)
                logger.info("[webp] converted -> %s", dst)
            except Exception as e:
                logger.warning("[webp] convert failed %s: %s", src, e)


def _command_base(
    parsed_input: ParsedInput,
    settings: Settings,
) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "gallery_dl",
        "-v",
    ]

    if settings.http_proxy:
        command.extend([
            "--proxy",
            settings.http_proxy,
        ])

    cookie = _writable_cookie_copy(settings)
    if cookie:
        command.extend(["--cookies", cookie])


    # TikTok CDN returns 503 "Maximum threads for service reached" on bursts.
    command.extend(["-R", "8", "--sleep-request", "1.0", "--sleep-retries", "2"])
    return command


def _writable_cookie_copy(settings: Settings) -> str | None:
    """gallery-dl writes cookies back; give each process a private writable copy."""
    source = _pick_cookie_file()
    if not source:
        return None
    try:
        settings.work_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            prefix="gallerydl-cookies-", suffix=".txt", dir=settings.work_dir, delete=False
        ) as cookie_file:
            dest = Path(cookie_file.name)
            dest.chmod(0o600)
            with open(source, "rb") as original:
                shutil.copyfileobj(original, cookie_file)
    except OSError as exc:
        if "dest" in locals():
            dest.unlink(missing_ok=True)
        logger.warning("Cannot copy gallery-dl cookie file | error=%s", exc)
        return None
    return str(dest)


def _cleanup_cookie_copy(command: list[str]) -> None:
    try:
        path = Path(command[command.index("--cookies") + 1])
        if path.name.startswith("gallerydl-cookies-"):
            path.unlink(missing_ok=True)
    except (ValueError, IndexError, OSError):
        pass


def _valid_image_file(path: Path) -> bool:
    try:
        header = path.open("rb").read(12)
    except OSError:
        return False
    suffix = path.suffix.lower()
    return (
        (suffix in {".jpg", ".jpeg"} and header.startswith(b"\xff\xd8\xff"))
        or (suffix == ".png" and header.startswith(b"\x89PNG\r\n\x1a\n"))
        or (suffix == ".gif" and header.startswith((b"GIF87a", b"GIF89a")))
        or (suffix == ".webp" and header.startswith(b"RIFF") and header[8:12] == b"WEBP")
        or suffix not in {".jpg", ".jpeg", ".png", ".gif", ".webp"}
    )


def _pick_all_downloaded_files(work_dir: Path) -> list[Path]:
    files: list[Path] = []
    for root, _, filenames in os.walk(work_dir):
        for fn in sorted(filenames):
            if fn.endswith(".part") or fn.endswith(".ytdl"):
                continue
            path = Path(root) / fn
            if not _valid_image_file(path):
                logger.warning("[image] dropping corrupt file %s", path.name)
                path.unlink(missing_ok=True)
                continue
            files.append(path)

    if not files:
        raise RuntimeError("gallery-dl finished but no files found")

    return files


def build_gallerydl_options() -> list[DownloadOption]:
    return [
        DownloadOption(
            option_id="gallerydl_download",
            label="Download (gallery-dl)",
            send_type="video",
            mode="gallerydl",
        )
    ]


_IMAGE_MAGIC = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF8")


async def _download_media_file(
    client: httpx.AsyncClient, url: str, path: Path, *, image: bool
) -> bool:
    """Fetch with retries; reject error bodies so Telegram never gets a fake image."""
    for attempt in range(3):
        try:
            response = await client.get(url)
            body = response.content
            if response.status_code == 200 and body:
                if not image or body.startswith(_IMAGE_MAGIC):
                    path.write_bytes(body)
                    return True
        except httpx.HTTPError as exc:
            logger.warning("Media fetch failed | attempt=%s error=%s", attempt + 1, exc)
        await asyncio.sleep(1 + attempt)
    logger.warning("Skipping media after retries | url=%s", safe_url_label(url))
    return False


async def download_tiktok_api(url: str, work_dir: Path) -> list[DownloadArtifact]:
    """Fallback download TikTok foto & video tanpa terpengaruh WAF 403."""
    api_url = "https://www.tikwm.com/api/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }

    async with httpx.AsyncClient(timeout=30.0, headers=headers, follow_redirects=True) as client:
        res = await client.post(api_url, data={"url": url, "count": 12, "cursor": 0, "web": 1, "hd": 1})
        res_json = res.json()
        data = res_json.get("data", {})

    if not data:
        raise RuntimeError("TikTok API fallback returned empty data")

    artifacts: list[DownloadArtifact] = []
    caption = data.get("title", "")

    # 1. Postingan berupa Slideshow / Carousel Foto
    if "images" in data and data["images"]:
        async with httpx.AsyncClient(timeout=30.0, headers=headers, follow_redirects=True) as client:
            for idx, img_url in enumerate(data["images"]):
                if not isinstance(img_url, str) or not img_url.startswith("http"):
                    continue
                img_path = work_dir / f"photo_{idx+1:02d}.jpg"
                if await _download_media_file(client, img_url, img_path, image=True):
                    artifacts.append(
                        DownloadArtifact(
                            path=img_path,
                            file_name=img_path.name,
                            send_type="photo",
                            caption=caption,
                        )
                    )

        # Cari URL musik yang valid
        music_url = None
        if isinstance(data.get("music"), str) and data["music"].startswith("http"):
            music_url = data["music"]
        elif isinstance(data.get("music_info"), dict):
            m_play = data["music_info"].get("play")
            if isinstance(m_play, str) and m_play.startswith("http"):
                music_url = m_play

        if music_url:
            audio_path = work_dir / f"audio_{data.get('id', 'tiktok')}.mp3"
            async with httpx.AsyncClient(timeout=30.0, headers=headers, follow_redirects=True) as client:
                if await _download_media_file(client, music_url, audio_path, image=False):
                    artifacts.append(
                        DownloadArtifact(
                            path=audio_path,
                            file_name=audio_path.name,
                            send_type="audio",
                            caption=caption,
                        )
                    )

    # 2. Postingan berupa Video biasa / Live Photo clip
    elif "play" in data or "hdplay" in data:
        video_url = data.get("hdplay") or data.get("play")
        if isinstance(video_url, str) and video_url.startswith("http"):
            vid_path = work_dir / f"video_{data.get('id', 'tiktok')}.mp4"
            async with httpx.AsyncClient(timeout=30.0, headers=headers, follow_redirects=True) as client:
                if await _download_media_file(client, video_url, vid_path, image=False):
                    artifacts.append(
                        DownloadArtifact(
                            path=vid_path,
                            file_name=vid_path.name,
                            send_type="video",
                            caption=caption,
                        )
                    )

    if not artifacts:
        raise RuntimeError("No media artifacts could be extracted from TikTok API response")

    return artifacts


async def download_with_gallery_dl(
    parsed_input: ParsedInput,
    settings: Settings,
    work_dir: Path,
    progress_callback: Callable[[dict], Awaitable[None]] | None = None,
) -> list[DownloadArtifact]:
    if not settings.gallery_dl_enabled:
        raise RuntimeError("gallery-dl is disabled")

    work_dir = work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    link = parsed_input.source_url or ""
    if "x.com" in link:
        link = link.replace("x.com", "twitter.com", 1)

    command = _command_base(parsed_input, settings)
    command.extend([
        "-D",
        str(work_dir),
        link,
    ])

    logger.info(
        "Starting gallery-dl download | source=%s work_dir=%s",
        safe_url_label(link),
        work_dir,
    )

    try:
        try:
            await _run_command(command, cwd=work_dir, progress_callback=progress_callback)
        finally:
            _cleanup_cookie_copy(command)
        _convert_webp_to_jpg(work_dir)
        file_paths = _pick_all_downloaded_files(work_dir)
    except Exception as exc:
        # gallery-dl exits non-zero when any single file fails; keep partial results.
        _convert_webp_to_jpg(work_dir)
        try:
            file_paths = _pick_all_downloaded_files(work_dir)
            logger.warning(
                "gallery-dl partial download kept | source=%s files=%s error=%s",
                safe_url_label(link),
                len(file_paths),
                str(exc).splitlines()[0],
            )
        except RuntimeError:
            is_tiktok = any(
                h in link.lower() for h in ("tiktok.com", "vt.tiktok.com", "vm.tiktok.com")
            )
            if is_tiktok:
                logger.warning(
                    "gallery-dl failed for TikTok, using TikTok API fallback | url=%s error=%s",
                    link,
                    exc,
                )
                return await download_tiktok_api(link, work_dir)
            raise

    artifacts: list[DownloadArtifact] = []
    for file_path in file_paths:
        ext = file_path.suffix.lower()

        if ext in {".mp4", ".mov", ".mkv", ".webm"}:
            send_type = "video"
        elif ext in {".gif"}:
            send_type = "animation"
        elif ext in {".jpg", ".jpeg", ".png"}:
            send_type = "photo"
        elif ext in {".mp3", ".m4a", ".aac", ".ogg", ".wav", ".flac"}:
            send_type = "audio"
        else:
            send_type = "document"

        artifacts.append(
            DownloadArtifact(
                path=file_path,
                file_name=file_path.name,
                send_type=send_type,
                caption=file_path.stem,
            )
        )

    logger.info("gallery-dl complete | total_files=%s", len(artifacts))
    return artifacts