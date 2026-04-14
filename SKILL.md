---
name: threads-scraper
description: "Scrape public Threads posts (thread + replies) with text, images, and metadata. No login required. Extracts from Instagram's embedded JSON via Playwright. Use when: (1) user asks to scrape/clip/save a Threads post, (2) user shares a threads.net or threads.com URL and wants content extracted, (3) user wants to download images from a Threads thread, (4) keywords like 'threads scraper', 'threads clipper', '쓰레드 긁어', '쓰레드 클리퍼', '쓰레드 스크래퍼', 'threads에 있는 내용 가져와'. NOT for: (a) posting to Threads (use threads-uploader), (b) private/restricted posts, (c) scraping user profiles (only individual post threads)."
---

# Threads Scraper

CLI tool to scrape public Threads post threads — main post + all replies — including text, images, videos, and engagement metadata. No login required for public posts.

## Prerequisites

```bash
pip install playwright
playwright install chromium
```

## Usage

Run the scraper script directly:

```bash
python3 $SKILL/scripts/threads_scraper.py "<URL>" [--output DIR] [--download-images] [--timeout SECS]
```

### Arguments

| Arg | Default | Description |
|-----|---------|-------------|
| `<URL>` | (required) | Threads post URL (threads.com or threads.net) |
| `--output`, `-o` | `.` | Output directory for .md and .json files |
| `--download-images` | off | Download images locally into a subdirectory |
| `--timeout` | `30` | Page load timeout in seconds |

### Examples

```bash
# Basic scrape (text + metadata only)
python3 $SKILL/scripts/threads_scraper.py "https://www.threads.com/@user/post/ABC123"

# With images
python3 $SKILL/scripts/threads_scraper.py "https://www.threads.com/@user/post/ABC123" --download-images

# Custom output directory
python3 $SKILL/scripts/threads_scraper.py "https://www.threads.com/@user/post/ABC123" -o /tmp/output
```

## Output

Two files are always generated:

- `threads_<CODE>.md` — Full thread as readable markdown (text + image links + engagement)
- `threads_<CODE>.json` — Structured JSON with all metadata

When `--download-images` is used, images are saved to `threads_<CODE>/` subdirectory.

## How It Works

1. Launches headless Chromium via Playwright
2. Navigates to the Threads URL
3. Extracts the largest `thread_items` array from embedded `<script>` tags (Instagram's server-side JSON)
4. Deduplicates by post code
5. Parses each item: username, text, images (carousel + single), videos, timestamps, likes, reposts
6. Generates markdown and JSON output

## Limitations

- **Public posts only** — private/restricted posts cannot be scraped without login
- **Single thread** — scrapes one post thread (main + replies), not user profiles
- **Instagram CDN images** — downloaded images are CDN-hosted; URLs may expire
