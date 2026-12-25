"""User-facing copy for the bot.

Style guide:
- short lines, emoji per section header, blank line between blocks
- HTML only (<b>, <i>, <code>, <a>), never Markdown
- every error message ends with one concrete next step
"""

from html import escape

DIVIDER = "━━━━━━━━━━━━━━━"

START_TEXT = """<b>All Url Uploader</b> · your link → your file

Hi, <b>{name}</b> 👋
Send any direct file link or supported media URL and I will download it and send the file back here.

━━━━━━━━━━━━━━━

<b>📎 What you can send</b>
• Direct file links
• YouTube &amp; other <i>yt-dlp</i> sources
• <code>url|filename</code> to rename
• <code>url|filename|user|pass</code> for login-protected files
• <code>url * filename</code> as an alternative

━━━━━━━━━━━━━━━

Tap a button below for a tour, or just paste a link to start."""

HELP_TEXT = """<b>📖 How to use this bot</b>

━━━━━━━━━━━━━━━

<b>1 · Direct link</b>
<code>https://example.com/file.mp4</code>

<b>2 · Direct link + custom name</b>
<code>https://example.com/file.mp4|my-video.mp4</code>

<b>3 · Login-protected file</b>
<code>https://example.com/file|my-file.mp4|username|password</code>

<b>4 · Alternate naming</b>
<code>https://example.com/file.mp4 * renamed.mp4</code>

━━━━━━━━━━━━━━━

<b>🎛️ Buttons</b>
• <b>Audio</b> / <b>Video</b>: quick pick for YouTube
• <b>Format buttons</b>: pick quality (e.g. <code>1080p</code>) or MP3
• <b>Send as media / document</b>: watch inline, or send as a file
• <b>Cancel</b>: stop and delete this menu
• <b>Home</b>, <b>Help</b>, <b>About</b>, <b>Close</b>: move around or hide the message

━━━━━━━━━━━━━━━

<b>🖼️ Thumbnails</b>
• Send a JPG/PNG photo to save it as your thumbnail
• <code>/thumb</code> shows your saved thumbnail
• <code>/delthumb</code> removes it

━━━━━━━━━━━━━━━

<b>⚙️ Good to know</b>
• If the source offers several formats, I show a menu first
• <code>/stats</code> shows server health
• A short cooldown applies between requests"""

ABOUT_TEXT = """<b>ℹ️ About this bot</b>

━━━━━━━━━━━━━━━

<b>All Url Uploader</b>
Downloads media from direct URLs and <i>yt-dlp</i> sources, then uploads it back to Telegram as video, audio, or document.

<b>🛠️ Built with</b>
• <a href="https://docs.aiogram.dev/">aiogram 3</a>
• <a href="https://github.com/yt-dlp/yt-dlp">yt-dlp</a>

<b>📦 Source code</b>
<a href="https://github.com/kalanakt/All-Url-Uploader">github.com/kalanakt/All-Url-Uploader</a>

<b>✨ Features</b>
• Format picker when a source offers multiple options
• Batch albums for multi-file posts
• Per-user custom thumbnails

Send a supported link whenever you are ready."""

THUMB_SAVED = """<b>✅ Thumbnail saved</b>

New uploads will use this image. Use <code>/thumb</code> to preview or <code>/delthumb</code> to remove it."""

THUMB_MISSING = """<b>🖼️ No thumbnail yet</b>

Send a JPG or PNG photo and I will save it as your upload thumbnail."""

THUMB_REMOVED = """<b>🗑️ Thumbnail removed</b>

Future uploads will use the default cover."""

THUMB_PREVIEW = "<b>🖼️ Your custom thumbnail</b>"

PROCESSING = "🔎 <b>Checking link</b>\n<i>Reading media info, this only takes a moment…</i>"

FORMAT_SELECTION = """<b>📦 Format ready</b>

Pick a format below and I will download and upload it right away.

<i>Tap Close to cancel.</i>"""

QUICK_CHOICE = """<b>▶️ YouTube link detected</b>

Choose the output type:

<i>Tap Close to cancel.</i>"""

FORMAT_PICKED = "Starting download…"
COOLDOWN_HIT = "Cooldown still running"
REQUEST_CANCELLED = "Cancelled"
STATS_LOADING = "Gathering stats…"
STATS_DONE = "Stats ready"
HOME = "Home"

YOUTUBE_AUDIO_LABEL = "Audio"
YOUTUBE_VIDEO_LABEL = "Video"
DEFAULT_COVER = "All Url Uploader"

RATE_LIMIT = """<b>⏳ Slow down a little</b>

Please wait about <b>{minutes} minute(s)</b> before starting another request."""

REQUEST_EXPIRED = """<b>⌛ This menu has expired</b>

Send the link again to start a new download."""

DOWNLOAD_FAILED = """<b>❌ Download failed</b>

Neither <i>yt-dlp</i> nor <i>gallery-dl</i> could fetch this media.

<b>Try:</b> make sure the link is public, still online, and does not need a login."""

YTDLP_DOWNLOAD_FAILED = """<b>❌ yt-dlp could not download this</b>

The link may be private, expired, deleted, or require valid cookies.

<b>Try:</b> open the link in a private browser window. If it asks for a login, the bot cannot fetch it."""

DOWNLOAD_BLOCKED = """<b>🔒 Download blocked (403 Forbidden)</b>

The post may be private, restricted, expired, or need a valid login.

<b>Try:</b> use a public link, or attach cookies if you control the source."""

MEDIA_NOT_FOUND = """<b>🔍 No media found</b>

That link does not point to a supported video or media post.

<b>Try:</b> a direct file URL, or a link to the post itself rather than a page around it."""

DIRECT_DOWNLOAD_FAILED = """<b>❌ Direct download failed</b>

The file link may be expired, inaccessible, or no longer available.

<b>Try:</b> refresh the link from the original source and send it again."""

UPLOAD_FAILED = """<b>⚠️ Download finished, upload failed</b>

Telegram rejected the upload. The file may exceed Telegram's size limit or the connection dropped.

<b>Try:</b> a smaller format if one is offered."""

FILE_TOO_LARGE = """<b>📦 File too large</b>

Downloaded in {seconds} seconds.
Detected size: <b>{size}</b>

Telegram will not accept files above its limit. <b>Try:</b> choose a smaller format."""

DONE = """<b>✅ Done</b>

📥 Downloaded in <b>{download_seconds}s</b>
📤 Uploaded in <b>{upload_seconds}s</b>

Send another link whenever you are ready."""

UPLOAD_START = """<b>📤 Uploading</b>

<code>{name}</code>

<i>Please wait, this depends on file size and connection speed.</i>"""

DOWNLOAD_START = """<b>📥 Downloading</b>

<code>{name}</code>

<i>I will update this message with live progress.</i>"""


def upload_caption(name: str) -> str:
    return UPLOAD_START.format(name=escape(name))


def download_caption(name: str) -> str:
    return DOWNLOAD_START.format(name=escape(name))
