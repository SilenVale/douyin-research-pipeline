#!/usr/bin/env python3
"""Assemble final.xlsx from a sample.json (subset of videos.json), download
manifest, transcripts folder, and (optionally) fetch_comments.py output —
mirroring the wechat-channels-research-kit deliverable structure
(总览 / 作品明细 / 评论明细 / ASR状态 / 字段说明).

Usage:
  python3 build_excel.py \
      --sample-json outputs/<project>/03-videos/../sample.json \
      --download-manifest outputs/<project>/03-videos/download_manifest.json \
      --transcripts-dir outputs/<project>/05-transcripts \
      --comments-dir outputs/<project>/03-comments \
      --account "张张sally🦋讲高考" \
      --out outputs/<project>/final.xlsx

--comments-dir 是可选的；不传就跟以前一样，评论明细留空表。
"""
import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd

FIELD_NOTES = [
    ("sheet", "字段", "说明"),
    ("总览", "账号名称", "调研目标账号昵称"),
    ("总览", "平台", "数据来源平台"),
    ("总览", "采集时间", "本次数据采集时间"),
    ("总览", "样本数", "本次纳入下载/转写的作品数量（非全量）"),
    ("总览", "下载成功数", "视频文件下载成功的数量"),
    ("总览", "转写成功数", "ASR逐字稿生成成功的数量"),
    ("总览", "备注", "已知缺失项或异常说明"),
    ("作品明细", "点赞数/评论数/转发数", "来自TikHub接口statistics字段，抓取时刻的快照值"),
    ("作品明细", "播放量", "接口本次未返回播放量（值为空），抖音很多时候不公开该字段"),
    ("作品明细", "互动率", "(点赞+评论+转发)/播放量；播放量缺失时该列留空"),
    ("作品明细", "ASR状态", "done=已转写成功，failed=转写失败，not_run=未纳入本次样本"),
    ("作品明细", "评论抓取状态/实际抓取评论数", "区分未抓、抓取失败、确实为空、评论文件损坏或成功载入，不能只看空评论表判断"),
    ("评论明细", "全局评论序号", "跨所有视频的评论顺序编号"),
    ("评论明细", "该视频评论序号", "同一条视频内部的评论顺序编号，从1开始"),
    (
        "评论明细",
        "字段来源说明",
        "comment_id/评论时间/评论昵称/IP属地/评论内容 这几列的取值键名是按TikHub评论接口的"
        "常见字段名（cid/text/create_time/user.nickname/ip_label等）多套候选去猜的，"
        "还没有拿到过一份真实的抓取结果核对过，第一次真跑出评论数据后要回来核对这几列是否取值正确，"
        "取错了就在get_comment_field()里补一个候选键名。",
    ),
]


def _first(d: dict, *keys, default=None):
    """按顺序尝试多个候选键名，返回第一个非空值。用于兼容还没验证过的接口字段名。"""
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return default


def load_comments_for_video(comments_dir: Path, aweme_id: str) -> tuple[list, str]:
    path = comments_dir / f"{aweme_id}.comments.json"
    if not path.exists():
        return [], "missing_file"
    try:
        comments = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], "invalid_json"
    if not isinstance(comments, list):
        return [], "invalid_structure"
    return comments, "ok"


def load_comments_manifest(comments_dir: Path) -> tuple[dict, str]:
    path = comments_dir / "comments_manifest.json"
    if not path.exists():
        return {}, "missing_manifest"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}, "invalid_manifest"
    if not isinstance(rows, list):
        return {}, "invalid_manifest"
    return {str(row.get("aweme_id")): row for row in rows if isinstance(row, dict)}, "ok"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fmt_time(ts):
    if not ts:
        return None
    try:
        dt = datetime.fromtimestamp(int(ts), tz=timezone(timedelta(hours=8)))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample-json", required=True)
    parser.add_argument("--download-manifest", required=True)
    parser.add_argument("--transcripts-dir", required=True)
    parser.add_argument("--comments-dir", default=None,
                         help="可选：fetch_comments.py的输出目录（包含{aweme_id}.comments.json）。不传则评论明细留空表。")
    parser.add_argument("--account", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    sample = load_json(args.sample_json)
    manifest = load_json(args.download_manifest)
    manifest_by_id = {str(m.get("aweme_id")): m for m in manifest}
    transcripts_dir = Path(args.transcripts_dir)
    comments_dir = Path(args.comments_dir) if args.comments_dir else None

    rows = []
    for i, item in enumerate(sample, start=1):
        aweme_id = str(item.get("aweme_id"))
        stats = item.get("statistics") or {}
        m = manifest_by_id.get(aweme_id, {})
        digg = stats.get("digg_count") or 0
        comment = stats.get("comment_count") or 0
        share = stats.get("share_count") or 0
        play = stats.get("play_count") or 0
        engagement_rate = None
        if play:
            engagement_rate = round((digg + comment + share) / play, 4)

        txt_path = transcripts_dir / f"{aweme_id}.txt"
        asr_status = "not_run"
        transcript_text = ""
        if txt_path.exists():
            transcript_text = txt_path.read_text(encoding="utf-8").strip()
            asr_status = "done" if transcript_text else "failed"
        elif m.get("status") == "failed":
            asr_status = "download_failed"

        rows.append({
            "序号": i,
            "账号名称": args.account,
            "aweme_id": aweme_id,
            "标题": item.get("desc"),
            "发布时间": fmt_time(item.get("create_time")),
            "时长(秒)": round((item.get("duration") or 0) / 1000, 1),
            "点赞数": digg,
            "评论数": comment,
            "转发数": share,
            "播放量": play or None,
            "互动率": engagement_rate,
            "视频文件": m.get("video_file", ""),
            "ASR状态": asr_status,
            "逐字稿字数": len(transcript_text) if transcript_text else 0,
            "逐字稿": transcript_text,
        })

    comment_rows = []
    comment_statuses = {}
    if comments_dir is not None:
        comments_manifest, manifest_state = load_comments_manifest(comments_dir)
        global_idx = 0
        for r in rows:
            aweme_id = r["aweme_id"]
            manifest_row = comments_manifest.get(aweme_id, {})
            if manifest_row.get("status") == "failed":
                comments = []
                file_state = "fetch_failed"
            else:
                comments, file_state = load_comments_for_video(comments_dir, aweme_id)
            if file_state == "ok" and not comments:
                file_state = "fetched_empty"
            if file_state == "ok" and manifest_state != "ok":
                file_state = manifest_state
            valid_comments = [comment for comment in comments if isinstance(comment, dict)]
            if file_state in {"ok", "fetched_empty"} and len(valid_comments) != len(comments):
                file_state = "invalid_comment_item"
            r["评论抓取状态"] = file_state
            r["实际抓取评论数"] = len(valid_comments)
            comment_statuses[aweme_id] = file_state
            for local_idx, c in enumerate(valid_comments, start=1):
                global_idx += 1
                user = c.get("user") or {}
                comment_rows.append({
                    "全局评论序号": global_idx,
                    "视频序号": r["序号"],
                    "aweme_id": aweme_id,
                    "视频发布时间": r["发布时间"],
                    "该视频评论序号": local_idx,
                    "comment_id": _first(c, "cid", "comment_id", "id"),
                    "评论时间": fmt_time(_first(c, "create_time", "comment_time")),
                    "评论昵称": _first(user, "nickname", "unique_id", default=_first(c, "nickname")),
                    "IP属地": _first(c, "ip_label", "region", default=_first(user, "ip_label")),
                    "评论内容": _first(c, "text", "comment_text", "content"),
                })
    else:
        for r in rows:
            r["评论抓取状态"] = "not_requested"
            r["实际抓取评论数"] = 0

    df_works = pd.DataFrame(rows)

    comments_note = "本轮为下载+转写+Excel骨架验证批次，评论区数据未纳入（延后单独抓取）；播放量字段接口未返回。"
    if comments_dir is not None:
        status_summary = ", ".join(
            f"{status}:{sum(1 for value in comment_statuses.values() if value == status)}"
            for status in sorted(set(comment_statuses.values()))
        )
        comments_note = (
            f"本轮已尝试从 {comments_dir} 读取评论文件，共载入 {len(comment_rows)} 条评论（{status_summary}）；"
            "字段取值键名未经真实数据核对过，如发现取值错位见字段说明表；播放量字段接口未返回。"
        )

    df_summary = pd.DataFrame([{
        "账号名称": args.account,
        "平台": "抖音",
        "采集时间": datetime.now(tz=timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S"),
        "样本数": len(sample),
        "下载成功数": sum(1 for m in manifest if m.get("status") == "ok"),
        "转写成功数": sum(1 for r in rows if r["ASR状态"] == "done"),
        "备注": comments_note,
    }])

    if comment_rows:
        df_comments = pd.DataFrame(comment_rows)
    else:
        df_comments = pd.DataFrame(columns=[
            "全局评论序号", "视频序号", "aweme_id", "视频发布时间",
            "该视频评论序号", "comment_id", "评论时间", "评论昵称", "IP属地", "评论内容",
        ])

    df_asr_status = pd.DataFrame([{
        "aweme_id": r["aweme_id"],
        "标题": r["标题"],
        "状态": r["ASR状态"],
        "逐字稿字数": r["逐字稿字数"],
    } for r in rows])

    df_fields = pd.DataFrame(FIELD_NOTES[1:], columns=FIELD_NOTES[0])

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df_summary.to_excel(writer, sheet_name="总览", index=False)
        df_works.to_excel(writer, sheet_name="作品明细", index=False)
        df_comments.to_excel(writer, sheet_name="评论明细", index=False)
        df_asr_status.to_excel(writer, sheet_name="ASR状态", index=False)
        df_fields.to_excel(writer, sheet_name="字段说明", index=False)

    print(f"已生成: {out_path}")
    print(f"作品明细: {len(df_works)} 行 | ASR完成: {sum(1 for r in rows if r['ASR状态']=='done')}/{len(rows)}")
    print(f"评论明细: {len(df_comments)} 行" + ("（未传--comments-dir，留空表）" if comments_dir is None else ""))


if __name__ == "__main__":
    main()
