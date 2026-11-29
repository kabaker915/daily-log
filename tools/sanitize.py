"""把采集到的日志脱敏后写入归档目录。

为什么要有这一步，而不是手动改：
1. 手工替换一定会漏。漏一个主机名，等于把资产拓扑挂在公网上。
2. 脱敏规则应该是可复现的——同一批日志，谁跑结果都一样。
3. 写完要自检：扫一遍高危特征（密钥、私钥头、口令字段），有残留就拒绝写盘。

用法：
    python tools/sanitize.py --src <原始日志目录> --dst collected/<日期>

默认替换规则写在 DEFAULTS 里；临时加规则用 --replace 旧=新（可重复）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# 脱敏规则不写死在代码里。
# 原因很直接：这个仓库是公开的，把真实主机名和本人 IP 写进源码，
# 等于用"脱敏工具"本身把要脱敏的东西公布了一遍。
# 规则放 tools/rules.json（已在 .gitignore 里），或用 --replace 临时传。
RULES_FILE = Path(__file__).resolve().parent / "rules.json"

# 命中即拒绝写盘的痕迹。这些一旦进了公开仓库，撤不回来。
RISKY = [
    (re.compile(r"sk-[A-Za-z0-9]{16,}"), "疑似 API Key"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "疑似 AWS AccessKey"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "私钥"),
    (re.compile(r"(?i)passw(or)?d\s*[:=]\s*\S+"), "明文口令字段"),
    (re.compile(r"(?i)authorization:\s*bearer\s+\S+"), "Bearer Token"),
]


def sanitize(text: str, rules: dict[str, str]) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    for old, new in rules.items():
        n = text.count(old)
        if n:
            counts[old] = n
            text = text.replace(old, new)
    return text, counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="日志脱敏归档")
    ap.add_argument("--src", required=True, help="原始日志目录")
    ap.add_argument("--dst", required=True, help="归档目录")
    ap.add_argument("--replace", action="append", default=[], help="临时规则，格式 旧=新")
    ap.add_argument("--force", action="store_true", help="高危特征残留时仍然写盘（不建议）")
    args = ap.parse_args(argv)

    src, dst = Path(args.src), Path(args.dst)
    if not src.is_dir():
        print(f"源目录不存在：{src}", file=sys.stderr)
        return 2

    rules: dict[str, str] = {}
    if RULES_FILE.exists():
        try:
            rules.update(json.loads(RULES_FILE.read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            print(f"规则文件格式错误：{RULES_FILE}（{exc}）", file=sys.stderr)
            return 2

    for item in args.replace:
        if "=" not in item:
            print(f"规则格式错误：{item}（应为 旧=新）", file=sys.stderr)
            return 2
        old, new = item.split("=", 1)
        rules[old] = new

    if not rules and not args.force:
        print(
            "没有脱敏规则。请二选一：\n"
            f"  1) 写 {RULES_FILE.name}：{{\"原主机名\": \"honeypot\", \"运维IP\": \"198.51.100.7\"}}\n"
            "  2) 用 --replace 旧=新 逐条传\n"
            "确认这批日志确实不需要脱敏，再加 --force。",
            file=sys.stderr,
        )
        return 2

    dst.mkdir(parents=True, exist_ok=True)
    total_files = 0
    risky_hits: list[str] = []

    for path in sorted(src.iterdir()):
        if not path.is_file():
            continue
        raw = path.read_text(encoding="utf-8", errors="replace")
        clean, counts = sanitize(raw, rules)
        for rx, label in RISKY:
            m = rx.search(clean)
            if m:
                risky_hits.append(f"{path.name}: {label} -> {m.group(0)[:24]}…")
        (dst / path.name).write_text(clean, encoding="utf-8")
        total_files += 1
        detail = "，".join(f"{k}×{v}" for k, v in counts.items()) or "无命中"
        print(f"  {path.name}: {len(raw.splitlines())} 行，替换 {detail}")

    print(f"\n已写入 {total_files} 个文件到 {dst}")

    if risky_hits:
        print("\n[!] 检测到高危特征，请先人工确认：")
        for line in risky_hits:
            print("   ", line)
        if not args.force:
            print("\n已阻止：确认无误后可加 --force 强制写出。")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
