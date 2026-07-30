#!/usr/bin/env python3
"""Fetch comments for videos listed in a fetch_user_videos.py output file,
via TikHub (/api/v1/douyin/web/fetch_video_comments).

Usage:
  python3 fetch_comments.py --videos-json outputs/<project>/02-works/videos.json \
      --out-dir outputs/<project>/03-comments --max-videos 10 --pages 1
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import get_client, redact_text, response_payload


def comment_key(comment: dict) -> str:
    """优先用平台评论ID去重；没有ID时以完整评论对象做保守兜底。"""
    for key in ("cid", "comment_id", "id"):
        value = comment.get(key)
        if value not in (None, ""):
            return f"id:{value}"
    return "raw:" + json.dumps(comment, ensure_ascii=False, sort_keys=True, default=str)


def fetch_one(client, aweme_id: str, pages: int, count: int):
    all_comments = []
    seen_comments = set()
    cursor = 0
    pages_fetched = 0
    duplicate_count = 0
    cursor_stalled = False
    for _ in range(pages):
        resp = client.douyin_web.fetch_video_comments(aweme_id=aweme_id, cursor=cursor, count=count)
        # 用跟search_user.py/fetch_user_videos.py一致的外层data兼容解包，
        # 避免TikHub这层包装变化时把有数据的响应误判成空评论。
        data = response_payload(resp)
        comments = data.get("comments") or []
        pages_fetched += 1
        if not comments:
            break
        for comment in comments:
            if not isinstance(comment, dict):
                continue
            key = comment_key(comment)
            if key in seen_comments:
                duplicate_count += 1
                continue
            seen_comments.add(key)
            all_comments.append(comment)
        if not data.get("has_more"):
            break
        next_cursor = data.get("cursor", cursor)
        if str(next_cursor) == str(cursor):
            cursor_stalled = True
            print(f"警告：{aweme_id} 评论cursor未前进（{next_cursor}），提前终止", file=sys.stderr)
            break
        cursor = next_cursor
    return all_comments, {
        "pages_fetched": pages_fetched,
        "duplicate_count": duplicate_count,
        "cursor_stalled": cursor_stalled,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--videos-json", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--max-videos", type=int, default=10, help="只抓评论最多的前N条作品，避免一次性抓太多花太多钱")
    parser.add_argument("--pages", type=int, default=1, help="每条作品抓几页评论，一页约20条")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--sleep", type=float, default=0.3)
    parser.add_argument("--order", choices=["comments", "list"], default="comments",
                         help="comments=按评论数从高到低选（默认，优先抓互动最丰富的视频）；list=按videos.json原始顺序取前N条")
    args = parser.parse_args()

    videos = json.loads(Path(args.videos_json).read_text(encoding="utf-8"))
    if args.order == "comments":
        def comment_count(v):
            stats = v.get("statistics") or {}
            return v.get("comment_count") or stats.get("comment_count") or 0
        videos = sorted(videos, key=comment_count, reverse=True)
    videos = videos[: args.max_videos]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    client = get_client()
    summary = []
    for idx, item in enumerate(videos, start=1):
        aweme_id = str(item.get("aweme_id") or "")
        if not aweme_id:
            continue
        try:
            comments, fetch_meta = fetch_one(client, aweme_id, args.pages, args.count)
        except Exception as exc:
            error = redact_text(str(exc))
            print(f"[{idx}/{len(videos)}] {aweme_id} 失败: {error}")
            summary.append({
                "aweme_id": aweme_id,
                "desc": (item.get("desc") or "")[:40],
                "status": "failed",
                "error": error,
            })
            continue

        out_path = out_dir / f"{aweme_id}.comments.json"
        out_path.write_text(json.dumps(comments, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{idx}/{len(videos)}] {aweme_id} 抓到 {len(comments)} 条评论，已保存到 {out_path}")
        summary.append({
            "aweme_id": aweme_id,
            "desc": (item.get("desc") or "")[:40],
            "status": "ok",
            "comment_count": len(comments),
            **fetch_meta,
        })

        if args.sleep > 0:
            time.sleep(args.sleep)

    manifest_path = out_dir / "comments_manifest.json"
    existing_summary = []
    if manifest_path.exists():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                existing_summary = [item for item in loaded if isinstance(item, dict)]
        except (OSError, json.JSONDecodeError):
            print("警告：已有评论清单无法读取，本次将只写入当前抓取结果", file=sys.stderr)

    merged = {
        str(item.get("aweme_id")): item
        for item in existing_summary
        if item.get("aweme_id")
    }
    for item in summary:
        merged[str(item.get("aweme_id"))] = item
    manifest_path.write_text(json.dumps(list(merged.values()), ensure_ascii=False, indent=2), encoding="utf-8")
    print("汇总：")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"评论抓取清单已保存到 {manifest_path}")


if __name__ == "__main__":
    main()
