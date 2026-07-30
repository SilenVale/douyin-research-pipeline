#!/usr/bin/env python3
"""从抖音分享链接反查账号sec_uid。第一步用httpx解析短链接跳转（不耗TikHub额度），
第二步用拿到的作品ID查TikHub获取完整作品数据（含作者sec_uid）。

Usage:
  python3 resolve_share_link.py --link "https://v.douyin.com/xxxxxxx/"
"""
import argparse
import json
import re
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from _common import get_client, redact_text, response_payload


def extract_aweme_id(url: str) -> str:
    m = re.search(r"/(?:video|note)/(\d+)", url)
    if m:
        return m.group(1)
    m = re.search(r"[?&]modal_id=(\d+)", url)
    if m:
        return m.group(1)
    raise ValueError("没能从跳转后的链接里提取出作品ID，请检查链接是否有效")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--link", required=True)
    args = parser.parse_args()

    try:
        with httpx.Client(follow_redirects=True, timeout=15) as http_client:
            resp = http_client.get(args.link)
            resp.raise_for_status()
            final_url = str(resp.url)
        aweme_id = extract_aweme_id(final_url)
    except (httpx.HTTPError, ValueError) as exc:
        sys.exit(f"分享链接解析失败: {redact_text(str(exc))}")

    print(f"提取到作品ID: {aweme_id}")

    client = get_client()
    try:
        detail = client.douyin_web.fetch_one_video(aweme_id=aweme_id)
    except Exception as exc:
        sys.exit(f"调用失败: {redact_text(str(exc))}")
    # 同样用外层data兼容解包，跟search_user.py/fetch_user_videos.py/fetch_comments.py一致。
    author = (response_payload(detail).get("aweme_detail") or {}).get("author") or {}
    print("账号信息：")
    print(json.dumps({
        "nickname": author.get("nickname"),
        "sec_uid": author.get("sec_uid"),
        "unique_id": author.get("unique_id"),
        "follower_count": author.get("follower_count"),
        "signature": author.get("signature"),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
