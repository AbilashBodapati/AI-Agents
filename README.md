# YouTube Shorts AI Agent

An AI-powered agent that fetches trending YouTube videos and Shorts, analyzes what makes them successful, generates original short-form content scripts, creates videos, and uploads them to your YouTube channel.

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   Orchestrator                       │
│                  (main pipeline)                     │
├──────────┬──────────┬──────────┬────────────────────┤
│ YouTube  │ Content  │  Video   │    YouTube         │
│ Fetcher  │Generator │ Creator  │    Uploader        │
│          │ (Claude) │(moviepy) │   (OAuth 2.0)      │
└──────────┴──────────┴──────────┴────────────────────┘
```

### Pipeline

1. **Fetch** — Pulls trending videos and Shorts from YouTube Data API v3
2. **Analyze** — Claude AI identifies themes, formats, hooks, and content gaps
3. **Script** — Claude generates an original Short script (hook → scenes → CTA)
4. **Create** — Assembles an MP4 video with TTS narration and text overlays
5. **Upload** — Publishes the Short to your YouTube channel via OAuth 2.0

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Get API keys

| Key | Where to get it |
|-----|----------------|
| `YOUTUBE_API_KEY` | [Google Cloud Console](https://console.cloud.google.com/) → APIs & Services → Enable **YouTube Data API v3** → Create API Key |
| `ANTHROPIC_API_KEY` | [Anthropic Console](https://console.anthropic.com/) |
| OAuth `client_secrets.json` | Google Cloud Console → APIs & Services → Credentials → Create **OAuth 2.0 Client ID** (Desktop app) → Download JSON |

### 3. Configure environment

```bash
cp .env.example .env
# Edit .env with your API keys
```

Place your `client_secrets.json` in the project root (needed only for uploading).

## Usage

### Full pipeline (fetch → script → video → upload)

```bash
# Generate a video locally (no upload)
python main.py run

# Generate with a topic focus
python main.py run --topic "AI technology"

# Generate and upload as private
python main.py run --topic "cooking hacks" --upload

# Generate and upload as public
python main.py run --topic "fitness tips" --upload --privacy public
```

### Individual steps

```bash
# Just see what's trending
python main.py fetch

# Generate a script only (no video)
python main.py script --topic "space facts"
```

### Debug mode

```bash
python main.py -v run --topic "tech"
```

## Project Structure

```
AI-Agents/
├── main.py                  # CLI entry point
├── agent/
│   ├── __init__.py
│   ├── config.py            # Environment & settings
│   ├── youtube_fetcher.py   # Fetch trending videos/Shorts
│   ├── content_generator.py # AI script generation (Claude)
│   ├── video_creator.py     # Video assembly (moviepy + gTTS)
│   ├── youtube_uploader.py  # OAuth upload to YouTube
│   └── orchestrator.py      # Pipeline orchestration
├── output/                  # Generated videos & scripts
├── requirements.txt
├── .env.example
└── README.md
```

## Configuration

All settings can be configured via `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `YOUTUBE_API_KEY` | — | YouTube Data API v3 key (required) |
| `YOUTUBE_OAUTH_CLIENT_SECRETS` | `client_secrets.json` | Path to OAuth credentials |
| `ANTHROPIC_API_KEY` | — | Anthropic API key (required) |
| `YOUTUBE_REGION_CODE` | `US` | Region for trending videos |
| `TRENDING_FETCH_COUNT` | `10` | Number of trending videos to fetch |
| `SHORT_MAX_DURATION` | `59` | Max Short duration in seconds |
| `OUTPUT_DIR` | `./output` | Output directory for videos |

## How It Works

### Trend Analysis
The agent fetches currently trending videos and Shorts, then uses Claude to identify:
- **Top themes** — What topics are getting views
- **Popular formats** — Listicles, tutorials, reactions, etc.
- **Audience hooks** — What opening lines stop the scroll
- **Content gaps** — Opportunities where demand exceeds supply

### Script Generation
Claude generates a complete Short script with:
- A **hook** (first 1-3 seconds) designed to stop scrolling
- Multiple **scenes** with narration and visual descriptions
- A **call-to-action** to drive engagement
- SEO-optimized **title**, **description**, and **tags**

### Video Creation
The video creator:
- Converts narration to speech using Google Text-to-Speech
- Creates styled text overlays with Pillow (no ImageMagick needed)
- Composes scenes with color backgrounds and text
- Outputs a vertical (9:16) MP4 ready for YouTube Shorts

### Upload
Videos are uploaded via the YouTube Data API v3 with:
- Resumable uploads with retry logic
- Automatic `#Shorts` tagging
- Configurable privacy (private/unlisted/public)
