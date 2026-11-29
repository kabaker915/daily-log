"""生成今天的记录：写文件 → 更新索引 → 提交 → 推送。

设计上的三个取舍：
1. 只接受"今天"。不做 --date 参数，是因为补历史这件事一旦开口子，
   绿点就会变成目的本身，记录反而成了幌子。
2. 内容缺省写「（未填）」而不是空着。空着看起来像模板没删干净，
   写「（未填）」是明确承认今天没写。
3. git 操作放在脚本里，但可以用 --no-git 跳过。
   有时候你想先写、攒两天一起提交（那就违背了第 1 条，自己权衡）。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "TEMPLATE.md"
README = ROOT / "README.md"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
MARK_START = "<!-- INDEX:START -->"
MARK_END = "<!-- INDEX:END -->"


def ask(label: str, value: str | None) -> str:
    if value:
        return value.strip()
    if not sys.stdin.isatty():
        return "（未填）"
    try:
        got = input(f"{label}（回车跳过）: ").strip()
    except EOFError:
        got = ""
    return got or "（未填）"


def build_entry(today: date, essence: str, signal: str, fix: str, did: str, block: str, nxt: str) -> str:
    tpl = TEMPLATE.read_text(encoding="utf-8")
    text = (
        tpl.replace("{{date}}", today.isoformat())
        .replace("{{weekday}}", WEEKDAYS[today.weekday()])
        .replace("- 本质：", f"- 本质：{essence}")
        .replace("- 判断信号：", f"- 判断信号：{signal}")
        .replace("- 修复 / 结论：", f"- 修复 / 结论：{fix}")
        .replace("## 今天做了什么（要能拿出证据）\n\n-", f"## 今天做了什么（要能拿出证据）\n\n- {did}")
        .replace("## 卡在哪\n\n-", f"## 卡在哪\n\n- {block}")
        .replace("## 明天第一件事\n\n-", f"## 明天第一件事\n\n- {nxt}")
    )
    return text if text.endswith("\n") else text + "\n"


def update_index(today: date, summary: str, rel: str) -> None:
    readme = README.read_text(encoding="utf-8")
    if MARK_START not in readme or MARK_END not in readme:
        print("[warn] README 里找不到索引标记，跳过索引更新")
        return
    before, rest = readme.split(MARK_START, 1)
    block, after = rest.split(MARK_END, 1)
    lines = block.strip("\n").split("\n")
    # 前两行是表头与分隔线，新行插在它们后面（最新在上）
    head, body = lines[:2], lines[2:]
    row = f"| {today.isoformat()} | {WEEKDAYS[today.weekday()]} | {summary} | [{today.isoformat()}]({rel}) |"
    # 同一天重复运行时先删掉旧行，否则索引会出现两条一样的
    body = [row] + [
        x for x in body if x.strip() and not x.startswith(f"| {today.isoformat()} ")
    ]
    new_block = "\n" + "\n".join(head + body) + "\n"
    README.write_text(before + MARK_START + new_block + MARK_END + after, encoding="utf-8")


def git(*args: str) -> None:
    subprocess.run(["git", *args], cwd=ROOT, check=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="写今天的记录并提交")
    ap.add_argument("--essence", help="本质（一句话）")
    ap.add_argument("--signal", help="判断信号：看到什么就该怀疑它")
    ap.add_argument("--fix", help="修复 / 结论")
    ap.add_argument("--did", help="今天做了什么（可验证）")
    ap.add_argument("--block", help="卡在哪")
    ap.add_argument("--next", dest="nxt", help="明天第一件事")
    ap.add_argument("--no-git", action="store_true", help="只写文件，不提交")
    args = ap.parse_args(argv)

    today = date.today()
    out = ROOT / "logs" / f"{today:%Y}" / f"{today:%m}" / f"{today.isoformat()}.md"
    if out.exists():
        print(f"今天已经写过：{out.relative_to(ROOT)}")
        print("要改就直接改那个文件，改完手动提交。")
        return 1

    essence = ask("本质（一句话）", args.essence)
    signal = ask("判断信号：看到什么就该怀疑它", args.signal)
    fix = ask("修复 / 结论", args.fix)
    did = ask("今天做了什么（能拿出证据的那种）", args.did)
    block = ask("卡在哪", args.block)
    nxt = ask("明天第一件事", args.nxt)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_entry(today, essence, signal, fix, did, block, nxt), encoding="utf-8")
    rel = out.relative_to(ROOT).as_posix()
    print(f"已写入 {rel}")

    summary = did if len(did) <= 40 else did[:40] + "…"
    update_index(today, summary.replace("|", "/"), rel)
    print("已更新 README 索引")

    if args.no_git:
        print("按 --no-git 跳过提交。")
        return 0

    git("add", "-A")
    git("commit", "-m", f"log: {today.isoformat()} {summary}")
    try:
        git("push")
        print("已推送。")
    except subprocess.CalledProcessError:
        print("[warn] 推送失败，先在本地提交好了，联网后手动 git push。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
