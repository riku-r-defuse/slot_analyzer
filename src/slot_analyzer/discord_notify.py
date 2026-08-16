from __future__ import annotations

import os
from pathlib import Path

import requests

DEFAULT_ENV_PATH = Path(__file__).resolve().parents[2] / "config" / "discord.env"

# Keys in discord.env (and env vars) for each notification channel.
WEBHOOK_KEYS = {
    "morning": ("DISCORD_WEBHOOK_MORNING", "DISCORD_WEBHOOK_URL_MORNING"),
    # 設置狙いの研究メモ・批判（朝の本命予測とは別チャンネル）
    "setting": ("DISCORD_WEBHOOK_SETTING", "DISCORD_WEBHOOK_URL_SETTING"),
    "live": ("DISCORD_WEBHOOK_LIVE", "DISCORD_WEBHOOK_URL_LIVE"),
    "hyena": ("DISCORD_WEBHOOK_HYENA", "DISCORD_WEBHOOK_URL_HYENA"),
    "hyena_sao2": ("DISCORD_WEBHOOK_HYENA_SAO2", "DISCORD_WEBHOOK_URL_HYENA_SAO2"),
    "hyena_idle": ("DISCORD_WEBHOOK_HYENA_IDLE", "DISCORD_WEBHOOK_URL_HYENA_IDLE"),
    "hyena_idle_long": (
        "DISCORD_WEBHOOK_HYENA_IDLE_LONG",
        "DISCORD_WEBHOOK_URL_HYENA_IDLE_LONG",
    ),
}


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_webhook_url(channel: str = "morning", env_path: Path | None = None) -> str:
    """Load webhook URL for morning fetch or live watch."""
    path = env_path or DEFAULT_ENV_PATH
    env_values = _parse_env_file(path)

    keys = WEBHOOK_KEYS.get(channel)
    if keys:
        for key in keys:
            url = env_values.get(key, "").strip()
            if url:
                return url
            url = os.environ.get(key, "").strip()
            if url:
                return url

    # Backward compatibility: single shared webhook.
    for key in ("DISCORD_WEBHOOK_URL", "DISCORD_WEBHOOK"):
        url = env_values.get(key, "").strip() or os.environ.get(key, "").strip()
        if url:
            return url

    raise ValueError(
        f"Discord webhook URL for channel={channel!r} not found in {path} or env"
    )


def send_discord_message(
    content: str,
    *,
    channel: str = "morning",
    webhook_url: str | None = None,
    username: str = "slot_analyzer",
) -> None:
    url = webhook_url or load_webhook_url(channel)
    # Discord content limit is 2000 chars.
    if len(content) > 1900:
        content = content[:1900] + "\n…"
    response = requests.post(
        url,
        json={"content": content, "username": username},
        timeout=30,
    )
    response.raise_for_status()


def try_send_discord_message(
    content: str,
    *,
    channel: str = "morning",
    webhook_url: str | None = None,
    username: str = "slot_analyzer",
) -> bool:
    """通知失敗で本体処理を落とさないための soft send."""
    try:
        send_discord_message(
            content,
            channel=channel,
            webhook_url=webhook_url,
            username=username,
        )
        return True
    except Exception as exc:
        print(f"discord soft-fail ({channel}): {exc}", flush=True)
        return False


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Send a Discord webhook test message")
    parser.add_argument("message", nargs="*", help="Message body")
    parser.add_argument(
        "--channel",
        choices=(
            "morning",
            "setting",
            "live",
            "hyena",
            "hyena_sao2",
            "hyena_idle",
            "hyena_idle_long",
        ),
        default="morning",
        help=(
            "morning=朝取得+台別本命, setting=設置研究メモ, "
            "live=当日変化, hyena=空き条件/接近, hyena_idle=即空席+5分, hyena_idle_long=12分"
        ),
    )
    args = parser.parse_args()
    text = " ".join(args.message).strip() or f"slot_analyzer Discord通知テスト OK ({args.channel})"
    send_discord_message(text, channel=args.channel)
    print(f"sent ({args.channel})", flush=True)
