#!/usr/bin/env python3
"""mitmweb のキャプチャから pscube_uid を抽出し、店舗候補を検証する。"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
UID_RE = re.compile(r"/dedamajyoho[^/]*/(c[a-z0-9]{6,7})/", re.I)
TOKEN_RE = re.compile(r"token=([a-f0-9]{32})")

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))
SCRIPTS_ROOT = PROJECT_ROOT / "scripts"
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))

from slot_analyzer.config import load_config

# activate_pscube と同じ検証ロジックを再利用
from activate_pscube import min_slot_models, verify_uid  # noqa: E402


def discover_token_from_mitmweb(host: str = "127.0.0.1", port: int = 8081) -> str | None:
    """mitmweb UI から token を取得する（ログ未書き込み時のフォールバック）。"""
    for path in ("/", "/?flow_detail"):
        try:
            with urlopen(f"http://{host}:{port}{path}", timeout=3) as resp:
                body = resp.read().decode("utf-8", errors="ignore")
        except (HTTPError, URLError, TimeoutError, OSError):
            continue
        match = TOKEN_RE.search(body)
        if match:
            return match.group(1)
        # mitmweb は HTML 内の JS やリダイレクト URL に token を埋め込む
        for alt in re.finditer(r'["\']/?\?token=([a-f0-9]{32})', body):
            return alt.group(1)
    return None


def find_token(terminals_dir: Path) -> str | None:
    token_file = PROJECT_ROOT / "data" / "logs" / "mitmweb_token.txt"
    if token_file.is_file():
        token = token_file.read_text(encoding="utf-8").strip()
        if token:
            return token

    token = discover_token_from_mitmweb()
    if token:
        token_file.parent.mkdir(parents=True, exist_ok=True)
        token_file.write_text(token, encoding="utf-8")
        return token

    token_paths = [
        PROJECT_ROOT / "data" / "logs" / "mitmweb_token.txt",
        PROJECT_ROOT / "data" / "logs" / "mitmweb_latest.log",
    ]
    search_dirs = [
        terminals_dir,
        PROJECT_ROOT / "data" / "logs",
    ]
    candidates: list[Path] = list(token_paths)
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        candidates.extend(directory.glob("*.txt"))
        candidates.extend(directory.glob("*.log"))

    seen: set[Path] = set()
    for path in sorted(candidates, key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
        path = path.resolve()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "mitmweb" not in text and "Web server listening" not in text and "token=" not in text:
            if path.name != "mitmweb_token.txt":
                continue
        match = TOKEN_RE.search(text)
        if match:
            return match.group(1)
    return None


def fetch_flows(token: str, host: str = "127.0.0.1", port: int = 8081) -> list[dict]:
    url = f"http://{host}:{port}/flows?token={token}"
    req = Request(url, headers={"Authorization": f"Bearer {token}"})
    with urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "flows" in data:
        return data["flows"]
    raise ValueError(f"unexpected flows payload: {type(data)}")


def extract_uids(flows: list[dict]) -> Counter[str]:
    counts: Counter[str] = Counter()
    for flow in flows:
        req = flow.get("request") or {}
        host = req.get("pretty_host") or req.get("host") or ""
        path = req.get("path") or ""
        url = req.get("pretty_url") or req.get("url") or ""
        if not url and host:
            url = f"https://{host}{path}"
        if "pscube" not in host.lower() and "pscube" not in path.lower() and "pscube" not in url.lower():
            continue
        for target in (path, url):
            for match in UID_RE.finditer(target):
                counts[match.group(1).lower()] += 1
            for match in re.finditer(r"(c[a-z0-9]{6,7})", target, re.I):
                uid = match.group(1).lower()
                if "dedamajyoho" in target.lower() or "nc-m03" in target.lower():
                    counts[uid] += 1
    return counts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="mitm キャプチャから pscube_uid を抽出する")
    parser.add_argument(
        "--shop",
        default="entertainment_omega_teramachi",
        help="検証対象店舗キー (default: entertainment_omega_teramachi)",
    )
    parser.add_argument("--token", help="mitmweb token (省略時は自動検出)")
    parser.add_argument(
        "--terminals-dir",
        default=str(Path.home() / ".cursor" / "projects" / "c-Users-fortn" / "terminals"),
    )
    parser.add_argument(
        "--auto-activate",
        action="store_true",
        help="BEST MATCH が見つかったら activate スクリプトを実行する",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = load_config()
    shop = config.shops.get(args.shop)
    if shop is None:
        print(f"Unknown shop: {args.shop}", file=sys.stderr)
        return 1

    token = args.token or find_token(Path(args.terminals_dir))
    if not token:
        print("ERROR: mitmweb token not found. Is mitmweb running?", file=sys.stderr)
        print("  1) .\\scripts\\start_mitm_capture.ps1 -Shop omega", file=sys.stderr)
        print("  2) ぱちタウンで店舗の台データを開く", file=sys.stderr)
        print("  3) このスクリプトを再実行", file=sys.stderr)
        return 1

    print(f"店舗: {shop.name} ({shop.key})")
    print(f"Fetching flows (token ...{token[-6:]})")
    try:
        flows = fetch_flows(token)
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        print(f"ERROR: cannot read mitmweb flows: {exc}", file=sys.stderr)
        return 1

    print(f"Total flows: {len(flows)}")
    uid_counts = extract_uids(flows)
    if not uid_counts:
        print("No pscube UIDs in captured flows.", file=sys.stderr)
        print("mitmweb (http://127.0.0.1:8081) で 'pscube' を検索してください。", file=sys.stderr)
        return 1

    print("\nUIDs seen in mitm capture:")
    for uid, count in uid_counts.most_common(20):
        print(f"  {uid}: {count} hits")

    threshold = min_slot_models(shop)
    allowed = shop.ptown.allowed_bai if shop.ptown else (21.7,)
    print(
        f"\nVerifying candidates for {shop.name} "
        f"(allowed_bai={list(allowed)}, min_models>={threshold})..."
    )
    best: dict | None = None
    for uid, _ in uid_counts.most_common():
        try:
            info = verify_uid(uid, shop)
        except Exception as exc:
            print(f"  {uid}: API check failed ({exc})")
            continue
        print(
            f"  {uid}: total={info['total']} slot_match={info['slot_count']} "
            f"bais={info['bais']} sample={info['sample_names']}"
        )
        if info["slot_count"] >= threshold and best is None:
            best = info

    if not best:
        print(f"\nNo {shop.name}-like UID verified.", file=sys.stderr)
        print("次のコマンドで手動検証できます:", file=sys.stderr)
        print(
            f"  python scripts/activate_pscube.py --shop {shop.key} --verify-only cXXXXXX",
            file=sys.stderr,
        )
        return 1

    print(f"\nBEST MATCH: {best['uid']}")
    print(json.dumps(best, ensure_ascii=False, indent=2))
    print("\n反映コマンド:")
    print(f"  python scripts/activate_pscube.py --shop {shop.key} {best['uid']}")
    print("または:")
    if shop.key == "entertainment_omega_teramachi":
        activate_cmd = [sys.executable, str(PROJECT_ROOT / "scripts" / "activate_omega_pscube.py"), best["uid"]]
        print(f"  python scripts/activate_omega_pscube.py {best['uid']}")
    elif shop.key == "f1_kyoto_kawaramachi":
        activate_cmd = [sys.executable, str(PROJECT_ROOT / "scripts" / "activate_f1_pscube.py"), best["uid"]]
        print(f"  python scripts/activate_f1_pscube.py {best['uid']}")
    else:
        activate_cmd = [
            sys.executable,
            str(PROJECT_ROOT / "scripts" / "activate_pscube.py"),
            "--shop",
            shop.key,
            best["uid"],
        ]

    if args.auto_activate:
        print("\n=== auto-activate ===", flush=True)
        completed = subprocess.run(activate_cmd, cwd=PROJECT_ROOT, check=False)
        return completed.returncode

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
