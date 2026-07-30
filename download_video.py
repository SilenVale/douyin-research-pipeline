#!/usr/bin/env python3
"""[已废弃/DEPRECATED] Download one Douyin video from a fetch_user_videos.py output file.

2026-07-16标注废弃：这是batch_download.py出现之前的单视频下载脚本，缺少
batch_download.py后来加上的UA/Referer请求头（当时正是靠加这两个头解决CDN 403的）、
失败重试、以及异常信息脱敏。管道正常流程走的是batch_download.py，这个脚本不再是
推荐路径，只在临时需要补下载单条漏抓视频时才用，且已按最低限度补上安全加固
（headers + 异常脱敏），避免真的被人误用时出问题。

Usage:
  python3 download_video.py --videos-json videos.json --index 0 --out-dir outputs/<project>/03-videos
"""
import argparse
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from _common import redact_text

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
    ),
    "Referer": "https://www.douyin.com/",
}


def get_play_addr(item: dict) -> str:
    video = item.get("video") or {}
    for key in ("play_addr_265", "play_addr_h264", "play_addr"):
        addr = video.get(key) or {}
        url_list = addr.get("url_list") or []
        if url_list:
            return url_list[0]
    raise ValueError(
        "no play_addr found — this post may not be a video (could be an image set) or has been deleted"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--videos-json", required=True)
    parser.add_argument("--index", type=int, required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    videos = json.loads(Path(args.videos_json).read_text(encoding="utf-8"))
    item = videos[args.index]
    aweme_id = item.get("aweme_id")

    try:
        play_addr = get_play_addr(item)
    except ValueError as exc:
        sys.exit(str(exc))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{aweme_id}.mp4"

    try:
        with httpx.Client(follow_redirects=True, timeout=60, headers=HEADERS) as http_client:
            resp = http_client.get(play_addr)
            resp.raise_for_status()
            out_file.write_bytes(resp.content)
    except Exception as exc:
        # play_addr是带签名token的CDN URL，异常信息里可能原样带着它，脱敏后再抛。
        sys.exit(f"下载失败: {redact_text(str(exc))}")

    print(f"下载完成: {out_file} ({out_file.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
