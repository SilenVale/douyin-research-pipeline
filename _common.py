"""Shared TikHub client helper. Loads the API key from macOS Keychain — never prints or logs it."""
import re
import subprocess
import sys

# Best-effort scrub of credential-looking substrings from free-form text (exception
# messages, raw response bodies, signed CDN URLs). This is defense in depth for cases
# where a credential or signed URL shows up embedded inside a plain string value
# rather than under a clearly-named dict key (see log.md 2026-07-15
# tikhub-403-resolved-and-second-key-exposure for why key-name-only redaction isn't enough).
_CRED_PATTERNS = [
    re.compile(r'(Bearer[;\s]+)[^\s"\']+', re.IGNORECASE),
    re.compile(r'("?[Aa]uthorization"?\s*[:=]\s*"?)[^\s"\',}]+'),
    re.compile(
        r'("?(?:x-api-(?:access|app)-key|access_key|access_token|tenant_access_token|secret_key|app_secret|api_key|apikey|appid)"?\s*[:=]\s*"?)[^,\s"\'}]+',
        re.IGNORECASE,
    ),
    re.compile(r'([?&](?:token|access_key|access_token|secret_key|api_key|apikey|appid|sign|x-bogus|_signature)=)[^&\s"\']+', re.IGNORECASE),
    # Any signed/query-string URL: keep the path, drop the query (often carries CDN auth tokens).
    re.compile(r'(https?://[^\s"\']+?)\?[^\s"\']+'),
]


def redact_text(value):
    """Scrub credential-looking substrings from a string. Non-strings pass through unchanged."""
    if not isinstance(value, str):
        return value
    out = value
    for pat in _CRED_PATTERNS:
        out = pat.sub(lambda m: m.group(1) + "[REDACTED]", out)
    return out


def response_payload(response):
    """兼容 TikHub 当前的外层 data 包装，返回业务数据层。"""
    data = (response or {}).get("data") or {}
    if isinstance(data, dict) and isinstance(data.get("data"), dict) and "code" in data:
        return data["data"]
    return data


def get_client():
    from tikhub import TikHub

    try:
        result = subprocess.run(
            ["security", "find-generic-password", "-s", "tikhub-api", "-a", "tikhub", "-w"],
            capture_output=True, text=True, check=True,
        )
    except subprocess.CalledProcessError:
        sys.exit(
            "TikHub API key not found in Keychain (service=tikhub-api, account=tikhub). "
            'Run: security add-generic-password -s tikhub-api -a tikhub -w "<key>" -U'
        )

    api_key = result.stdout.strip()
    return TikHub(api_key=api_key)
