from __future__ import annotations

import time

PROGRESS_BAR_LENGTH = 12

BAR_FILLED = "▰"
BAR_EMPTY = "▱"


def humanbytes(size: int | float | None) -> str:
    if not size:
        return "0 B"
    power = 2**10
    units = {0: "B", 1: "KB", 2: "MB", 3: "GB", 4: "TB"}
    n = 0
    value = float(size)
    while value >= power and n < 4:
        value /= power
        n += 1
    return f"{value:.2f} {units[n]}"


def format_duration(seconds: int) -> str:
    minutes, sec = divmod(max(seconds, 0), 60)
    hours, minutes = divmod(minutes, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    parts.append(f"{sec}s")
    return " ".join(parts)


def progress_bar(pct: float, length: int = PROGRESS_BAR_LENGTH) -> str:
    pct = min(max(pct, 0.0), 1.0)
    filled = round(pct * length)
    return f"{BAR_FILLED * filled}{BAR_EMPTY * (length - filled)}"


def format_download_progress(
    file_name: str,
    downloaded: int,
    total: int,
    started_at: float,
    percentage: float | None = None,
) -> str:
    elapsed = max(time.time() - started_at, 1e-6)

    # If percentage is explicitly provided (e.g., from gallery-dl), use it
    if percentage is not None:
        pct = min(max(percentage / 100, 0), 1)
        # Estimate downloaded from total if available
        if total:
            downloaded = int(total * pct)
    else:
        pct = min(downloaded / total, 1) if total else 0

    bar = progress_bar(pct)
    speed = downloaded / elapsed
    eta = int((total - downloaded) / speed) if speed and total else 0

    lines = [
        "⬇️ <b>Downloading</b>",
        "",
        f"<code>{file_name}</code>",
        "",
        f"{bar} <b>{pct * 100:.1f}%</b>",
    ]
    if total:
        lines.append(f"📦 {humanbytes(downloaded)} / {humanbytes(total)}")
    lines.append(f"🚀 Speed: <b>{humanbytes(speed)}/s</b>")
    lines.append(f"⏱ ETA: <b>{format_duration(eta)}</b>")
    return "\n".join(lines)
