<div align="center">

**English** · [Русский](README.ru.md)

# Hapuga

**Music, videos, and photo galleries delivered to Telegram**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![aiogram 3.29](https://img.shields.io/badge/aiogram-3.29-2CA5E0?logo=telegram&logoColor=white)
![yt-dlp](https://img.shields.io/badge/yt--dlp-media-FF0000?logo=youtube&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![MIT License](https://img.shields.io/badge/License-MIT-green)

Send a song title or a link. Choose a track or video quality when prompted,
and get the file directly in your chat.
Built with aiogram, ytmusicapi, yt-dlp, and gallery-dl.

[Features](#features) · [Quick start](#quick-start) · [Usage](#usage) · [Configuration](#configuration)

</div>

---

## Features

| Feature | Description |
| --- | --- |
| 🔎 **Music search** | Search YouTube Music by title or artist and choose from up to 10 songs |
| 🎧 **MP3 audio** | Extract audio and add track metadata and cover art when available |
| 🎬 **YouTube quality selection** | Choose an available video resolution or audio only |
| 🖼️ **TikTok photo galleries** | Receive photos in media groups of up to 10 images |
| ⚡ **Inline sharing** | Send supported media into other chats with `@your_bot <URL>` |
| 🍪 **Optional cookies** | Use a cookie file for yt-dlp downloads and YouTube format lookup |
| 🌐 **Separate proxies** | Configure media downloads and Telegram connections independently |
| 🐳 **Docker Compose** | Python, FFmpeg, ffprobe, and Deno included in the image |

Each search button points to a specific YouTube Music recording. For a Spotify
track link, the bot reads the public Spotify embed and compares up to 10 YouTube
Music results by title, artists, duration, and version. If it finds no match,
send the song title to choose a recording yourself.

## Quick start

You need Docker Compose and a Telegram bot token from BotFather.
No Spotify subscription or API credentials are required.

1. Copy [`.env.example`](.env.example) to `.env`.
2. Set the bot token in `.env`:

   ```dotenv
   BOT_TOKEN=your-telegram-bot-token
   ```

3. Start the bot from the project root:

   ```bash
   docker compose up -d --build
   ```

Open the bot, send `/start`, then try `Daft Punk Get Lucky` or a supported link.

The bot uses long polling; no public webhook endpoint is needed.
Compose mounts `./data` at `/app/data` for optional cookie files.

**Upgrading from Spotify search?** Keep your existing `.env`. You can remove
the Spotify client ID and secret. Run `docker compose up -d --build` to install
the new dependencies. Track buttons in older messages still work as Spotify links.

## Usage

| Send to the bot | Result |
| --- | --- |
| A song title or artist | YouTube Music results with track selection buttons |
| A Spotify track link | MP3 audio with Spotify metadata and cover art when available; `spotify.link` short links are resolved |
| A regular YouTube video link | Available resolutions and an audio-only option |
| A YouTube Shorts link | Video download |
| A YouTube Music link | MP3 of the linked recording with artist, title, album, and artwork when available |
| A TikTok video or photo-post link | Video or photo gallery; short links are resolved automatically |
| An Instagram or Pinterest video link | Video download, subject to extractor support and access |
| A VK / VK Video link | A single video or clip; `/video…`, `/clip…`, `z=video…` / `z=clip…`, and `/video_ext.php` links are supported |
| `/help` | Usage instructions in Telegram |

Support is limited to the sources handled by
the [`URL rules`](app/core/urls.py), even though yt-dlp itself
supports more sites. Spotify albums and playlists are not supported.
Profiles, feeds, and collections are rejected before downloading.
Spotify and TikTok short links use `MEDIA_PROXY` when configured.
The bot's Telegram interface is currently in Russian.

### Inline mode

In BotFather, enable `/setinline` and set `/setinlinefeedback` to **100%**.
The bot needs selection feedback to replace its placeholder with the file.

In any chat, type:

```text
@your_bot https://www.youtube.com/shorts/VIDEO_ID
```

Select **«Скачать»**. The bot posts **«Готовлю файл...»**, prepares the media,
and replaces that message with the result.

- Inline mode accepts links. Send song titles and regular YouTube links directly
  to the bot to choose a track or video quality.
- For a TikTok photo gallery, inline mode sends only the first image.
  Send the link directly to the bot to receive the full gallery.
- Without `INLINE_CACHE_CHAT_ID`, each user must first start a private chat
  with the bot. Media is uploaded there temporarily to obtain a Telegram file ID.
- With `INLINE_CACHE_CHAT_ID`, temporary uploads go to the specified chat
  or channel instead. Give the bot permission to send media there.
  The bot attempts to delete each temporary upload after use.

## Configuration

Settings are loaded from environment variables and `.env` by
[`app/core/config.py`](app/core/config.py).

| Variable | Required | Default | Purpose |
| --- | :---: | --- | --- |
| `BOT_TOKEN` | yes | — | Telegram bot token |
| `COOKIES_FILE` | no | — | Netscape cookie filename inside `data/` |
| `MEDIA_PROXY` | no | — | Proxy for YouTube Music, Spotify, short links, yt-dlp, gallery-dl, and cover downloads |
| `TELEGRAM_PROXY` | no | — | Proxy for Telegram Bot API connections |
| `LOG_LEVEL` | no | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |
| `SEARCH_LIMIT` | no | `5` | Maximum number of YouTube Music results shown in chat (1–10) |
| `MAX_UPLOAD_SIZE_MB` | no | `49` | Maximum size of each media file; at least 1 MB |
| `INLINE_CACHE_CHAT_ID` | no | — | Chat or channel ID for temporary inline uploads |

Leave unused proxies empty.

### YouTube cookies

1. Place a Netscape-format cookie file at `data/youtube.cookies.txt`.
2. Set `COOKIES_FILE=youtube.cookies.txt` in `.env`.
3. Recreate the container to apply the environment change:

   ```bash
   docker compose up -d
   ```

For direct media links and YouTube format lookup, yt-dlp starts without cookies
and can retry with them if extraction fails. YouTube Music search does not use
this file. Leave `COOKIES_FILE` empty to run without cookies.
If a filename is configured but the file is missing, settings validation
prevents startup. Cookies do not guarantee access to restricted content.

## Local development

Use Python 3.13. Install FFmpeg and ffprobe for audio conversion, video merging,
and stream inspection, and Deno for yt-dlp's YouTube JavaScript challenges.
These tools must be available on `PATH`; the Docker image already includes them.

<details>
<summary>Linux / macOS</summary>

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
mkdir -p data
# Fill in .env before starting.
python main.py
```

</details>

<details>
<summary>Windows PowerShell</summary>

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
New-Item -ItemType Directory -Force data
# Fill in .env before starting.
.\.venv\Scripts\python.exe main.py
```

</details>

Run commands from the project root so `.env` is found.

## Operations and troubleshooting

```bash
# Follow bot logs
docker compose logs -f --tail=100 hapuga

# Rebuild after source or dependency changes
docker compose up -d --build

# Stop the bot
docker compose down
```

Loguru writes to stderr. `INFO` shows request and download progress;
`DEBUG` adds extraction and format details. Standard-library logs from
dependencies are forwarded at `WARNING` and above.

<details>
<summary>A download fails or Telegram rejects the file</summary>

Check the bot logs for the failing provider. For YouTube extraction errors,
check Deno availability, cookies, and connectivity. For TikTok videos,
the bot falls back from yt-dlp to gallery-dl after a download error.

For large YouTube videos, choose a lower resolution. Increasing
`MAX_UPLOAD_SIZE_MB` does not change Telegram's upload limits.
Private, deleted, or region-restricted content may remain unavailable.

</details>

<details>
<summary>An inline message stays at «Готовлю файл...»</summary>

Check that inline feedback is set to 100% and inspect the bot logs.
Start a private chat with the bot, or configure an accessible
`INLINE_CACHE_CHAT_ID`. Use the private chat for links that require
track or quality selection.

</details>

## Project structure

Telegram handlers receive requests and deliver files. Services parse input
and coordinate providers; providers talk to external platforms and process media.

```text
app/
├── bot/          # Telegram handlers, router, and selection keyboards
├── core/         # Settings and logging
├── errors/       # Application errors and user-facing messages
├── models/       # Input kinds, track metadata, and video formats
├── providers/    # YouTube Music, Spotify, yt-dlp, gallery-dl, covers, and MP3 tags
└── services/     # Input routing, search, and download coordination

data/             # Optional cookies; mounted by Compose
main.py           # Application entry point
docker-compose.yml
Dockerfile
```

Downloaded files live in temporary directories and are removed when request
processing finishes. The bot does not maintain a permanent media library.

## Privacy and limitations

- The bot sends search terms to YouTube Music. For Spotify links, it requests
  the public track page from Spotify and sends the artist and title to YouTube Music.
- Spotify and YouTube Music catalogues differ. Automatic matching can select
  a different recording. To specify an exact version, send its YouTube Music link.
- Platform changes may require dependency updates. The bot does not support
  arbitrary URLs, Spotify playlists, or Instagram photo galleries.
- Files must satisfy both the configured size limit and Telegram's limits.
- Download and share only content you have permission to use.

---

<div align="center">

Search · choose · download · share

[MIT License](LICENSE)

</div>
