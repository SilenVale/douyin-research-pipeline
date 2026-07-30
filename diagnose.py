#!/usr/bin/env python3
"""安全诊断脚本 v4：按字段名整体脱敏 + 对字符串叶子值再做一次模式扫描脱敏。
v3只按key名判断（authorization/token/api_key/apikey），如果凭证或Bearer token是
以字符串形式嵌在某个无关字段名的value里（比如某个SDK把完整response_body原样塞进
一个叫"detail"或"message"的字段），v3会漏掉。v4在v3基础上，对所有字符串叶子值
都额外跑一遍_common.redact_text()的正则扫描，双保险。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import get_client, redact_text

SENSITIVE_KEY_HINTS = ("authorization", "token", "api_key", "apikey")

def redact(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(k, str) and any(h in k.lower() for h in SENSITIVE_KEY_HINTS):
                out[k] = "[REDACTED]"
            else:
                out[k] = redact(v)
        return out
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj

client = get_client()
try:
    resp = client.douyin_search.fetch_user_search_v2(keyword="测试", cursor=0)
    print("✅ 调用成功，接口正常，返回条数：", len((resp.get("data") or {}).get("user_list") or []))
except Exception as e:
    print(f"❌ 报错类型: {type(e).__name__}")
    d = vars(e) if hasattr(e, "__dict__") else {}
    print("❌ 详情（已按字段名+字符串模式双重脱敏）:")
    print(json.dumps(redact(d), ensure_ascii=False, indent=2, default=str))
