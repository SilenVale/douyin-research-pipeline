#!/usr/bin/env python3
"""Search Douyin users by keyword via TikHub (/api/v1/douyin/search/fetch_user_search_v2).

Usage:
  python3 search_user.py --keyword "关键词" --out outputs/<project>/01-discovery/search.json
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import get_client, redact_text, response_payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keyword", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    client = get_client()
    try:
        resp = client.douyin_search.fetch_user_search_v2(keyword=args.keyword, cursor=0)
    except Exception as exc:
        sys.exit(f"调用失败: {redact_text(str(exc))}")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(resp, ensure_ascii=False, indent=2), encoding="utf-8")

    user_list = response_payload(resp).get("user_list") or []
    print(f"共找到 {len(user_list)} 个候选账号，原始数据已保存到 {out_path}")
    for i, item in enumerate(user_list[:10]):
        # 旧版响应使用 user_info/nickname/sec_uid；当前响应使用
        # nick_name/user_id/fans_cnt。兼容两种结构，避免把有效候选误报为零条。
        info = item.get("user_info") or item
        print(
            f"[{i}] nickname={(info.get('nickname') or info.get('nick_name'))!r} "
            f"douyin_id={info.get('unique_id')} "
            f"sec_uid={(info.get('sec_uid') or info.get('user_id'))} "
            f"follower={(info.get('follower_count') or info.get('fans_cnt'))} "
            f"signature={info.get('signature')!r}"
        )


if __name__ == "__main__":
    main()
