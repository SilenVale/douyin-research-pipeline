#!/usr/bin/env python3
"""Fetch a Douyin user's recent posts via TikHub.

Usage:
  python3 fetch_user_videos.py --sec-uid <sec_uid> --max-videos 5 --out outputs/<project>/02-works/videos.json
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import get_client, redact_text, response_payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sec-uid", required=True)
    parser.add_argument("--max-videos", type=int, default=5)
    parser.add_argument("--out", required=True)
    parser.add_argument("--start-cursor", type=int, default=0, help="从指定游标续抓（默认从最新作品开始）")
    parser.add_argument("--web-only", action="store_true", help="直接使用 Web 列表接口")
    parser.add_argument("--append", action="store_true", help="追加到已有 JSON，并按 aweme_id 去重")
    args = parser.parse_args()

    client = get_client()

    all_videos = []
    seen_ids = set()
    out_path = Path(args.out)
    if args.append and out_path.exists():
        try:
            all_videos = json.loads(out_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            sys.exit(f"无法追加：输出文件不是有效 JSON：{redact_text(str(exc))}")
        seen_ids = {item.get("aweme_id") for item in all_videos if item.get("aweme_id")}

    max_cursor = args.start_cursor
    endpoint = "web" if args.web_only else "app"
    new_count = 0
    web_cursor_retry_used = False
    while new_count < args.max_videos:
        try:
            if endpoint == "app":
                resp = client.douyin_app_v3.fetch_user_post_videos(
                    sec_user_id=args.sec_uid, max_cursor=max_cursor, count=20, sort_type=0
                )
            else:
                resp = client.douyin_web.fetch_user_post_videos(
                    sec_user_id=args.sec_uid, max_cursor=str(max_cursor), count=20
                )
        except Exception as exc:
            if endpoint == "app":
                # 部分图文账号的 App 列表接口会返回 400；同一 sec_uid 可由 Web
                # 列表接口正常读取。只在 App 请求失败时切换，普通视频账号不受影响。
                print(
                    f"App 列表接口失败，改用 Web 接口继续：{redact_text(str(exc))}",
                    file=sys.stderr,
                )
                endpoint = "web"
                continue
            sys.exit(f"调用失败: {redact_text(str(exc))}")
        data = response_payload(resp)
        aweme_list = data.get("aweme_list") or []
        if not aweme_list:
            break

        for item in aweme_list:
            aweme_id = item.get("aweme_id")
            if aweme_id and aweme_id in seen_ids:
                continue
            if aweme_id:
                seen_ids.add(aweme_id)
            all_videos.append(item)
            new_count += 1

        if not data.get("has_more"):
            break

        next_cursor = data.get("max_cursor", max_cursor)
        if next_cursor == max_cursor:
            if endpoint == "web" and not web_cursor_retry_used:
                # Web 接口偶发重复一次游标；只重试一次，仍不前进才终止，避免无限循环。
                print(f"警告：Web cursor未前进（{next_cursor}），重试一次", file=sys.stderr)
                web_cursor_retry_used = True
                continue
            print(
                f"警告：cursor未前进（{next_cursor}），提前终止翻页",
                file=sys.stderr,
            )
            break
        max_cursor = next_cursor
        web_cursor_retry_used = False

    if not args.append:
        all_videos = all_videos[: args.max_videos]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(all_videos, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"抓到 {len(all_videos)} 条作品，已保存到 {out_path}")
    for i, item in enumerate(all_videos):
        stats = item.get("statistics") or {}
        print(
            f"[{i}] aweme_id={item.get('aweme_id')} "
            f"desc={item.get('desc', '')[:40]!r} "
            f"digg={stats.get('digg_count')} comment={stats.get('comment_count')} "
            f"share={stats.get('share_count')} play={stats.get('play_count')} "
            f"create_time={item.get('create_time')}"
        )


if __name__ == "__main__":
    main()
