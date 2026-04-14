#!/usr/bin/env python3
"""Threads Thread Scraper - CLI tool to scrape public Threads posts.

Usage:
    python threads_scraper.py <url> [--download-images] [--output DIR]

Examples:
    python threads_scraper.py https://www.threads.com/@woong2v/post/DXEwBtXD_Dd
    python threads_scraper.py https://www.threads.net/@user/post/CODE --download-images
"""

import argparse
import json
import os
import re
import sys
import time
import ssl
import urllib.request
from datetime import datetime, timezone

# Fix SSL cert issue on macOS
_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE
from pathlib import Path
from urllib.parse import urlparse


def parse_args():
    p = argparse.ArgumentParser(description="Scrape a public Threads thread (text + images)")
    p.add_argument("url", help="Threads post URL")
    p.add_argument("--output", "-o", default=".", help="Output directory (default: .)")
    p.add_argument("--download-images", action="store_true", help="Download images locally")
    p.add_argument("--timeout", type=int, default=30, help="Page load timeout in seconds")
    return p.parse_args()


def extract_code_from_url(url):
    m = re.search(r'/post/([A-Za-z0-9_-]+)', url)
    return m.group(1) if m else None


def find_all_key_values(obj, key, depth=30):
    """Recursively find ALL values for a key in nested JSON."""
    results = []
    if depth <= 0:
        return results
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                results.append(v)
            results.extend(find_all_key_values(v, key, depth - 1))
    elif isinstance(obj, list):
        for item in obj:
            results.extend(find_all_key_values(item, key, depth - 1))
    return results


def find_main_media(scripts):
    """Find the main post's media data from BarcelonaPermalink query scripts."""
    for s in scripts:
        if 'ScheduledServerJS' not in s or 'BarcelonaPermalink' not in s:
            continue
        try:
            data = json.loads(s)
        except (json.JSONDecodeError, TypeError):
            continue
        # Look for the media object that has both pk and code
        media_list = find_all_key_values(data, 'media')
        for m in media_list:
            if isinstance(m, dict) and m.get('pk') and m.get('code') and m.get('user'):
                return m
    return None


def find_all_thread_items(scripts, main_code=None):
    """Find ALL thread_items from all scripts, deduplicated by pk."""
    all_items = {}  # pk -> item

    for s in scripts:
        if 'ScheduledServerJS' not in s:
            continue
        try:
            data = json.loads(s)
        except (json.JSONDecodeError, TypeError):
            continue

        groups = find_all_key_values(data, 'thread_items')
        for group in groups:
            if not isinstance(group, list):
                continue
            for items in group:
                if not isinstance(items, list):
                    items = [items]
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    post = item.get('post', {})
                    pk = post.get('pk', '')
                    code = post.get('code', '')
                    key = code or pk
                    if key and key not in all_items:
                        all_items[key] = item

    return list(all_items.values())


def extract_largest_thread_items(page):
    """Extract the largest thread_items array directly from page scripts via JS."""
    array_str = page.evaluate("""() => {
        const scripts = document.querySelectorAll('script');
        let best = null;
        let bestLen = 0;

        for (let i = 0; i < scripts.length; i++) {
            const text = scripts[i].textContent || '';
            if (!text.includes('thread_items')) continue;

            let searchFrom = 0;
            while (true) {
                const idx = text.indexOf('"thread_items"', searchFrom);
                if (idx === -1) break;

                const afterKey = idx + '"thread_items"'.length;
                const bracketStart = text.indexOf('[', afterKey);
                if (bracketStart === -1 || bracketStart - afterKey > 10) {
                    searchFrom = afterKey;
                    continue;
                }

                let depth = 0;
                let end = bracketStart;
                for (let j = bracketStart; j < text.length; j++) {
                    if (text[j] === '[') depth++;
                    else if (text[j] === ']') {
                        depth--;
                        if (depth === 0) {
                            end = j + 1;
                            break;
                        }
                    }
                }

                const candidate = text.substring(bracketStart, end);
                if (candidate.length > bestLen) {
                    bestLen = candidate.length;
                    best = candidate;
                }
                searchFrom = end;
            }
        }
        return best;
    }""")

    if not array_str:
        return []

    try:
        items = json.loads(array_str)
    except json.JSONDecodeError:
        return []

    deduped = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        post = item.get('post', {}) or {}
        pk = post.get('pk', '')
        code = post.get('code', '')
        key = code or pk
        if key and key not in deduped:
            deduped[key] = item

    return list(deduped.values())


def parse_post(item):
    """Parse a single thread_item dict."""
    post = item.get('post', {})
    user = post.get('user', {})
    caption = post.get('caption', {})
    app_info = post.get('text_post_app_info') or {}
    media_type = post.get('media_type', 0)

    # Images
    images = []
    carousel = post.get('carousel_media') or []
    for cm in carousel:
        candidates = (cm.get('image_versions2') or {}).get('candidates') or []
        if candidates:
            images.append(candidates[-1].get('url', ''))

    if not images:
        candidates = (post.get('image_versions2') or {}).get('candidates') or []
        if candidates:
            images.append(candidates[-1].get('url', ''))

    # Videos
    videos = []
    for v in (post.get('video_versions') or []):
        videos.append(v.get('url', ''))

    # Timestamp
    taken_at = post.get('taken_at', 0)
    time_str = ''
    if taken_at:
        try:
            dt = datetime.fromtimestamp(int(taken_at), tz=timezone.utc)
            time_str = dt.strftime('%Y-%m-%d %H:%M UTC')
        except (OSError, ValueError):
            time_str = str(taken_at)

    # Engagement
    like_count = post.get('like_count', 0) or 0
    direct_reply_count = app_info.get('direct_reply_count', 0) or 0
    repost_count = app_info.get('reshare_count') or app_info.get('repost_count', 0) or 0
    quote_count = app_info.get('quote_count', 0) or 0

    # Link preview (safely handle None)
    lp = app_info.get('link_preview_attachment') if isinstance(app_info, dict) else None

    return {
        'pk': post.get('pk', ''),
        'code': post.get('code', ''),
        'username': user.get('username', 'unknown'),
        'full_name': user.get('full_name', ''),
        'is_verified': user.get('is_verified', False),
        'text': (caption.get('text') or '').strip(),
        'images': images,
        'videos': videos,
        'like_count': like_count,
        'direct_reply_count': direct_reply_count,
        'repost_count': repost_count,
        'quote_count': quote_count,
        'timestamp': time_str,
        'media_type': media_type,
        'link_preview': lp if lp and isinstance(lp, dict) and lp.get('url') else None,
    }


def parse_main_media(media):
    """Parse the main post media object (from BarcelonaPermalink query)."""
    if not media:
        return None
    user = media.get('user', {})
    caption = media.get('caption', {})
    app_info = media.get('text_post_app_info') or {}

    images = []
    carousel = media.get('carousel_media') or []
    for cm in carousel:
        candidates = (cm.get('image_versions2') or {}).get('candidates') or []
        if candidates:
            images.append(candidates[-1].get('url', ''))

    if not images:
        candidates = (media.get('image_versions2') or {}).get('candidates') or []
        if candidates:
            images.append(candidates[-1].get('url', ''))

    videos = []
    for v in (media.get('video_versions') or []):
        videos.append(v.get('url', ''))

    taken_at = media.get('taken_at', 0)
    time_str = ''
    if taken_at:
        try:
            dt = datetime.fromtimestamp(int(taken_at), tz=timezone.utc)
            time_str = dt.strftime('%Y-%m-%d %H:%M UTC')
        except (OSError, ValueError):
            time_str = str(taken_at)

    lp = app_info.get('link_preview_attachment')
    return {
        'pk': media.get('pk', ''),
        'code': media.get('code', ''),
        'username': user.get('username', 'unknown'),
        'full_name': user.get('full_name', ''),
        'is_verified': user.get('is_verified', False),
        'text': (caption.get('text') or '').strip(),
        'images': images,
        'videos': videos,
        'like_count': media.get('like_count', 0) or 0,
        'direct_reply_count': app_info.get('direct_reply_count', 0) or 0,
        'repost_count': app_info.get('reshare_count') or app_info.get('repost_count', 0) or 0,
        'quote_count': app_info.get('quote_count', 0) or 0,
        'timestamp': time_str,
        'media_type': media.get('media_type', 0),
        'link_preview': lp if lp and lp.get('url') else None,
    }


def download_image(url, filepath):
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
    })
    try:
        with urllib.request.urlopen(req, timeout=30, context=_ctx) as resp:
            with open(filepath, 'wb') as f:
                f.write(resp.read())
        return True
    except Exception as e:
        print(f'  ⚠️ 다운로드 실패: {e}', file=sys.stderr)
        return False


def generate_markdown(main, replies, url, download_dir=None):
    lines = []
    verified = ' ✅' if main.get('is_verified') else ''
    lines.append(f'# @{main["username"]}{verified} 스레드\n')
    lines.append(f'**URL**: {url}')
    lines.append(f'**작성일**: {main["timestamp"]}')
    lines.append(f'**작성자**: @{main["username"]} ({main.get("full_name", "")})\n')

    # Main post
    lines.append('---\n')
    lines.append('## 메인글\n')
    if main['text']:
        lines.append(main['text'])
        lines.append('')

    # Images
    for i, img_url in enumerate(main['images']):
        if download_dir:
            ext = Path(urlparse(img_url).path).suffix or '.jpg'
            fname = f'img_main_{i+1}{ext}'
            fpath = os.path.join(download_dir, fname)
            download_image(img_url, fpath)
            lines.append(f'![이미지{i+1}]({fname})')
        else:
            lines.append(f'[이미지{i+1}]({img_url})')
        lines.append('')

    # Videos
    for i, vid_url in enumerate(main['videos']):
        lines.append(f'🎥 [비디오{i+1}]({vid_url})')
        lines.append('')

    # Link preview
    lp = main.get('link_preview')
    if lp:
        lines.append(f'🔗 [{lp.get("display_url", lp.get("title", "link"))}]({lp.get("url", "")})')
        if lp.get('description'):
            lines.append(f'> {lp["description"]}')
        lines.append('')

    # Stats
    likes = main['like_count']
    rcount = main.get('direct_reply_count', len(replies))
    reposts = main.get('repost_count', 0)
    quotes = main.get('quote_count', 0)
    stats = f'👍 {likes} 💬 {rcount} 🔄 {reposts}'
    if quotes:
        stats += f' 💬𝗤 {quotes}'
    lines.append(stats)
    lines.append('')

    # Replies
    if replies:
        lines.append('---\n')
        lines.append(f'## 답글 ({len(replies)}개)\n')
        for idx, reply in enumerate(replies, 1):
            v = ' ✅' if reply.get('is_verified') else ''
            lines.append(f'### 답글 {idx} — @{reply["username"]}{v}')
            if reply.get('timestamp'):
                lines.append(f'*{reply["timestamp"]}*')
            lines.append('')
            if reply['text']:
                lines.append(reply['text'])
                lines.append('')

            for j, img_url in enumerate(reply['images']):
                if download_dir:
                    ext = Path(urlparse(img_url).path).suffix or '.jpg'
                    fname = f'img_reply{idx}_{j+1}{ext}'
                    fpath = os.path.join(download_dir, fname)
                    download_image(img_url, fpath)
                    lines.append(f'![이미지{j+1}]({fname})')
                else:
                    lines.append(f'[이미지{j+1}]({img_url})')
                lines.append('')

            for j, vid_url in enumerate(reply['videos']):
                lines.append(f'🎥 [비디오{j+1}]({vid_url})')
                lines.append('')

            rl = reply.get('like_count', 0)
            if rl:
                lines.append(f'👍 {rl}')
            lines.append('')

    lines.append('---\n')
    lines.append(f'*스크랩 완료: {datetime.now().strftime("%Y-%m-%d %H:%M")}*')

    return '\n'.join(lines)


def main():
    args = parse_args()
    url = args.url.strip()
    if not url.startswith('http'):
        url = 'https://' + url

    post_code = extract_code_from_url(url)
    if not post_code:
        print(f'❌ URL에서 게시물 코드를 추출할 수 없습니다: {url}', file=sys.stderr)
        sys.exit(1)

    print(f'🔍 스크랩: {url}')
    print(f'📌 코드: {post_code}')

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('❌ playwright 미설치. 실행:', file=sys.stderr)
        print('   pip install playwright && playwright install chromium', file=sys.stderr)
        sys.exit(1)

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    download_dir = output_dir / f'threads_{post_code}' if args.download_images else None
    if download_dir:
        download_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={'width': 1280, 'height': 900},
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
        )
        page = context.new_page()

        print('🌐 페이지 로딩...')
        page.goto(url, timeout=args.timeout * 1000, wait_until='networkidle')

        try:
            page.wait_for_selector('[data-pressable-container=true]', timeout=args.timeout * 1000)
        except Exception:
            print('⚠️ data-pressable-container 미발견, 계속 진행...')
        time.sleep(2)

        # Extract script contents via JS (more reliable than regex on page.content())
        scripts = page.eval_on_selector_all(
            'script[type="application/json"][data-sjs]',
            'els => els.map(e => e.textContent || "")'
        )

        # Prefer direct extraction of the largest thread_items array from page scripts
        thread_items = extract_largest_thread_items(page)
        browser.close()

    if not scripts and not thread_items:
        print('❌ JSON 스크립트를 찾을 수 없습니다.', file=sys.stderr)
        sys.exit(1)

    # Strategy 1: direct largest-array extraction from scripts in page context
    if thread_items:
        all_parsed = [parse_post(item) for item in thread_items]
        main_post = all_parsed[0] if all_parsed else None
        replies = all_parsed[1:] if len(all_parsed) > 1 else []
    else:
        # Strategy 2: legacy JSON parsing fallback
        main_media = find_main_media(scripts)
        main_post = parse_main_media(main_media) if main_media else None
        fallback_items = find_all_thread_items(scripts, post_code)
        all_parsed = [parse_post(item) for item in fallback_items]

        if main_post:
            main_pk = main_post['pk']
            replies = [p for p in all_parsed if p['pk'] != main_pk]
        else:
            if not all_parsed:
                print('❌ 스레드 데이터를 찾을 수 없습니다. 로그인이 필요하거나 비공개 게시물일 수 있습니다.', file=sys.stderr)
                sys.exit(1)
            main_post = all_parsed[0]
            replies = all_parsed[1:]

    if not main_post:
        print('❌ 메인 게시물을 찾지 못했습니다.', file=sys.stderr)
        sys.exit(1)

    print(f'✅ {len(all_parsed)}개 게시물 발견 (메인 1 + 답글 {len(replies)}개)')

    # Generate markdown
    md = generate_markdown(main_post, replies, url, download_dir)

    # Save
    md_file = output_dir / f'threads_{post_code}.md'
    md_file.write_text(md, encoding='utf-8')
    print(f'📄 저장: {md_file}')

    # Save JSON
    json_file = output_dir / f'threads_{post_code}.json'
    json_file.write_text(json.dumps({
        'main': main_post,
        'replies': replies,
        'url': url,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'📦 저장: {json_file}')

    if download_dir:
        img_count = len([f for f in download_dir.iterdir() if f.is_file()])
        print(f'🖼 이미지 {img_count}개 다운로드: {download_dir}')

    print(f'\n✅ 완료!')


if __name__ == '__main__':
    main()
