#!/usr/bin/env python3
"""Batch-download a sample of videos from a fetch_user_videos.py output file.

Picks the top-N videos by digg_count (skips 图文/image posts which have no
real play_addr), downloads the MP4s, and writes a manifest + a small
sample.json (subset of the original video objects) for downstream steps
(ASR, Excel building) to consume.

Usage:
  python3 batch_download.py --videos-json outputs/<project>/02-works/videos.json \
      --out-dir outputs/<project>/03-videos --sample-size 5
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from _common import get_client, redact_text, response_payload

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
    ),
    "Referer": "https://www.douyin.com/",
}


def get_play_addr(item: dict) -> str | None:
    video = item.get("video") or {}
    for key in ("play_addr_265", "play_addr_h264", "play_addr"):
        addr = video.get(key) or {}
        url_list = addr.get("url_list") or []
        if url_list:
            return url_list[0]
    return None


def pick_sample(videos: list[dict], sample_size: int, allow_missing_play_addr: bool = False) -> list[dict]:
    candidates = []
    for v in videos:
        if v.get("images"):
            continue  # 图文/image post, no narration to transcribe
        if not allow_missing_play_addr and not get_play_addr(v):
            continue
        candidates.append(v)
    candidates.sort(key=lambda v: (v.get("statistics") or {}).get("digg_count") or 0, reverse=True)
    return candidates[:sample_size]


def public_sample_metadata(item: dict) -> dict:
    """Keep durable public metadata only; CDN URL queries are temporary credentials."""
    author = item.get("author") or {}
    return {
        "aweme_id": item.get("aweme_id"),
        "desc": item.get("desc"),
        "create_time": item.get("create_time"),
        "duration": item.get("duration"),
        "statistics": item.get("statistics") or {},
        "author": {
            "nickname": author.get("nickname"),
            "sec_uid": author.get("sec_uid"),
            "unique_id": author.get("unique_id"),
        },
    }


def refresh_play_addr(client, item: dict, index: int, total: int) -> dict:
    """Fetch one fresh item before download because Douyin CDN URLs expire quickly."""
    aweme_id = str(item.get("aweme_id") or "")
    try:
        response = client.douyin_app_v3.fetch_one_video(aweme_id=aweme_id)
        detail = response_payload(response).get("aweme_detail") or {}
    except Exception as exc:
        print(f"[刷新 {index}/{total}] {aweme_id} 失败，保留原链接: {redact_text(str(exc))}", flush=True)
        return item
    if not isinstance(detail, dict) or not get_play_addr(detail):
        print(f"[刷新 {index}/{total}] {aweme_id} 未返回可下载地址，保留原链接", flush=True)
        return item
    print(f"[刷新 {index}/{total}] {aweme_id} 已获取新播放地址", flush=True)
    return detail


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--videos-json", required=True)
    parser.add_argument("--out-dir", required=True, help="视频MP4保存目录")
    parser.add_argument("--sample-json-out", default=None, help="选中样本的videos.json子集保存路径，默认out-dir同级sample.json")
    parser.add_argument("--sample-size", type=int, default=5)
    parser.add_argument(
        "--aweme-ids",
        default=None,
        help="逗号分隔的指定作品ID；提供后按此顺序下载，不再按点赞数选样本",
    )
    parser.add_argument("--max-workers", type=int, default=4, help="并发下载数，参考TikHub官方下载器默认值")
    parser.add_argument(
        "--refresh-play-addr",
        action="store_true",
        help="下载前逐条调用TikHub刷新临时播放地址；适合使用旧元数据或列表接口暂时不可用时",
    )
    args = parser.parse_args()

    videos = json.loads(Path(args.videos_json).read_text(encoding="utf-8"))
    if args.aweme_ids:
        by_id = {str(item.get("aweme_id")): item for item in videos}
        requested_ids = [item.strip() for item in args.aweme_ids.split(",") if item.strip()]
        sample = []
        for aweme_id in requested_ids:
            item = by_id.get(aweme_id)
            if item is None:
                print(f"跳过 {aweme_id}：不在输入元数据中", flush=True)
            elif item.get("images") or (not get_play_addr(item) and not args.refresh_play_addr):
                print(f"跳过 {aweme_id}：不是可下载的视频作品", flush=True)
            else:
                sample.append(item)
    else:
        sample = pick_sample(videos, args.sample_size, allow_missing_play_addr=args.refresh_play_addr)
    if not sample:
        sys.exit("没有找到可下载的视频（可能全是图文作品）")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.refresh_play_addr:
        refresh_client = get_client()
        refreshed_sample = []
        for index, item in enumerate(sample, start=1):
            out_file = out_dir / f"{item.get('aweme_id')}.mp4"
            if out_file.exists() and out_file.stat().st_size > 0:
                print(f"[刷新 {index}/{len(sample)}] {item.get('aweme_id')} 已有视频，跳过刷新", flush=True)
                refreshed_sample.append(item)
                continue
            refreshed_sample.append(refresh_play_addr(refresh_client, item, index, len(sample)))
        sample = refreshed_sample

    sample_json_path = Path(args.sample_json_out) if args.sample_json_out else out_dir.parent / "sample.json"

    def download_one(i: int, item: dict, http_client: httpx.Client) -> dict:
        aweme_id = item.get("aweme_id")
        play_addr = get_play_addr(item)
        out_file = out_dir / f"{aweme_id}.mp4"
        stats = item.get("statistics") or {}
        entry = {
            "aweme_id": aweme_id,
            "desc": item.get("desc"),
            "digg_count": stats.get("digg_count"),
            "comment_count": stats.get("comment_count"),
            "share_count": stats.get("share_count"),
            "play_count": stats.get("play_count"),
            "duration_ms": item.get("duration"),
            "create_time": item.get("create_time"),
        }
        if out_file.exists() and out_file.stat().st_size > 0:
            entry["status"] = "existing"
            entry["video_file"] = str(out_file)
            print(f"[{i}/{len(sample)}] {aweme_id} 已存在，跳过下载", flush=True)
            return entry
        last_exc = None
        for attempt in range(1, 4):
            try:
                with http_client.stream("GET", play_addr) as resp:
                    resp.raise_for_status()
                    with out_file.open("wb") as f:
                        for chunk in resp.iter_bytes():
                            f.write(chunk)
                entry["status"] = "ok"
                entry["video_file"] = str(out_file)
                print(f"[{i}/{len(sample)}] {aweme_id} 下载完成 ({out_file.stat().st_size} bytes, attempt {attempt})", flush=True)
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                print(f"[{i}/{len(sample)}] {aweme_id} 第{attempt}次尝试失败: {redact_text(str(exc))}", flush=True)
                time.sleep(1.5 * attempt)
        if last_exc is not None:
            entry["status"] = "failed"
            # 异常文本可能内嵌 play_addr 这类带签名token的CDN URL query串，写入manifest前脱敏。
            entry["error"] = redact_text(str(last_exc))
        return entry

    results = [None] * len(sample)
    with httpx.Client(follow_redirects=True, timeout=60, headers=HEADERS) as http_client:
        with ThreadPoolExecutor(max_workers=min(args.max_workers, len(sample))) as executor:
            future_to_idx = {
                executor.submit(download_one, i + 1, item, http_client): i
                for i, item in enumerate(sample)
            }
            for future in as_completed(future_to_idx):
                idx = future_to_idx[future]
                results[idx] = future.result()
    manifest = results

    manifest_path = out_dir / "download_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    sample_json_path.write_text(
        json.dumps([public_sample_metadata(item) for item in sample], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n清单已保存: {manifest_path}")
    print(f"样本子集已保存: {sample_json_path}")


if __name__ == "__main__":
    main()
