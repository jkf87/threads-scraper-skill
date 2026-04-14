# Threads Scraper — OpenClaw Skill

CLI tool to scrape public Threads posts (thread + replies) with text, images, videos, and metadata. No login required.

## Features

- ✅ Full thread extraction (main post + all replies)
- ✅ Image download support (carousel + single)
- ✅ No login required for public posts
- ✅ Markdown + JSON output
- ✅ Engagement metadata (likes, reposts, quotes)

## Install

As OpenClaw skill:
```bash
clawhub install threads-scraper
# or manually: cp -r threads-scraper ~/.openclaw/skills/
```

Standalone usage:
```bash
pip install playwright
playwright install chromium
```

## Usage

```bash
# Basic scrape
python3 scripts/threads_scraper.py "https://www.threads.com/@user/post/CODE"

# With image download
python3 scripts/threads_scraper.py "https://www.threads.com/@user/post/CODE" --download-images

# Custom output
python3 scripts/threads_scraper.py "https://www.threads.com/@user/post/CODE" -o ./output
```

## Output

- `threads_<CODE>.md` — Readable markdown
- `threads_<CODE>.json` — Structured JSON
- `threads_<CODE>/` — Downloaded images (with `--download-images`)

## How It Works

Uses Playwright (headless Chromium) to load the Threads page, then extracts embedded JSON data from Instagram's `<script>` tags. Finds the largest `thread_items` array containing the full thread, deduplicates by post code, and parses all metadata.

## Requirements

- Python 3.10+
- playwright (`pip install playwright`)
- Chromium browser (`playwright install chromium`)

## License

MIT
