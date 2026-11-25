#!/usr/bin/env python3
"""Human Trace: 从本机 Claude Code 与 Codex 的会话记录里,只取出「用户亲口说的话」。

纯本地、只读、仅用标准库。不联网,不写文件(除非 --out)。
输出里的密钥、令牌、邮箱、手机号已脱敏;粘贴内容、系统提示、工具结果一律剔除。
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
ENC_HOME = HOME.replace("/", "-").replace("_", "-")  # Claude Code 把项目路径里的 / 编成 -

# ---------- 脱敏 ----------
REDACT = [
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b"), "[JWT]"),
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b"), "[KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b"), "[KEY]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "[KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[KEY]"),
    (re.compile(r"(?i)\b(bearer|token|secret|password|passwd|pwd|api[_-]?key|access[_-]?key|authorization|cookie)\b\s*[:=]\s*\S+"), r"\1=[REDACTED]"),
    (re.compile(r"\b(?:z_c0|_xsrf|d_c0)=[^;\s]+"), "[COOKIE]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[PHONE]"),
    (re.compile(r"\b[A-Fa-f0-9]{32,}\b"), "[HEX]"),
    (re.compile(r"\b[A-Za-z0-9+/_-]{40,}={0,2}\b"), "[TOKEN]"),
]
PASTE = re.compile(r"<pasted_content\b[^>]*>(.*?)</pasted_content[^>]*>", re.S)
SYSTEM_BLOCKS = re.compile(
    r"<(system-reminder|local-command-caveat|local-command-stdout|command-name|command-message|command-args|"
    r"task-notification|browser_instruction|ide_[a-z_]+|user-prompt-submit-hook)\b[^>]*>.*?</\1>", re.S)
NOISE_START = ("<", "[Request interrupted", "Caveat:", "This session is being continued")


def redact(s: str) -> str:
    for pat, rep in REDACT:
        s = pat.sub(rep, s)
    return s


def clean(text: str) -> str:
    text = PASTE.sub(lambda m: f"[粘贴 {len(m.group(1))} 字]", text)
    text = SYSTEM_BLOCKS.sub("", text)
    text = re.sub(r"\[Image: source:[^\]]*\]", "", text)
    return redact(text).strip()


def human_text(content) -> str | None:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [x.get("text", "") for x in content if isinstance(x, dict) and x.get("type") == "text"]
        return "\n".join(parts) if parts else None
    return None


# ---------- 读取 ----------
def load_claude(since, until, project, exclude=()):
    turns, ai_chars = [], collections.Counter()
    for f in glob.glob(os.path.join(HOME, ".claude", "projects", "*", "*.jsonl")):
        proj = os.path.basename(os.path.dirname(f))
        if proj.startswith(ENC_HOME):
            proj = "~" + proj[len(ENC_HOME):]
        proj = proj.lstrip("-")
        if project and project.lower() not in proj.lower():
            continue
        if any(x.lower() in proj.lower() for x in exclude):
            continue
        try:
            fh = open(f, encoding="utf-8", errors="ignore")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                ts = o.get("timestamp")
                if not ts:
                    continue
                try:
                    t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
                except ValueError:
                    continue
                if t < since or t >= until:
                    continue
                kind = o.get("type")
                msg = o.get("message") or {}
                if kind == "assistant":
                    txt = human_text(msg.get("content")) or ""
                    ai_chars[proj] += len(txt)
                    continue
                if kind != "user" or o.get("isMeta") or o.get("isSidechain"):
                    continue
                origin = o.get("origin")
                if isinstance(origin, dict):
                    if origin.get("kind") != "human" or o.get("promptSource") not in ("typed", "queued"):
                        continue
                text = human_text(msg.get("content"))
                if not text:
                    continue
                if not isinstance(origin, dict) and text.lstrip().startswith(NOISE_START):
                    continue
                text = clean(text)
                if not text or text.startswith(NOISE_START):
                    continue
                turns.append({"ts": t, "source": "claude", "project": proj, "session": str(o.get("sessionId", ""))[:8], "text": text})
    return turns, sum(ai_chars.values())


def load_codex(since, until, project):
    turns = []
    path = os.path.join(HOME, ".codex", "history.jsonl")
    if not os.path.exists(path) or project:
        return turns
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                o = json.loads(line)
                t = datetime.fromtimestamp(int(o["ts"]), tz=timezone.utc).astimezone()
            except (ValueError, KeyError, TypeError):
                continue
            if t < since or t >= until:
                continue
            text = clean(str(o.get("text", "")))
            if text:
                turns.append({"ts": t, "source": "codex", "project": "(codex)", "session": str(o.get("session_id", ""))[:8], "text": text})
    return turns


# ---------- 统计 ----------
KEYWORDS = ["继续", "快点", "赶紧", "不对", "不是", "我不知道", "不太懂", "啥", "为什么", "能不能", "可以吗", "好的", "行", "对", "算了", "重来", "再来", "太丑", "不行", "怎么回事"]


def stats(turns, ai_chars):
    n = len(turns)
    human_chars = sum(len(t["text"]) for t in turns)
    lens = sorted(len(t["text"]) for t in turns)
    short = [t["text"] for t in turns if len(t["text"]) <= 12 and "\n" not in t["text"]]
    top_short = collections.Counter(short).most_common(10)
    hours = collections.Counter(t["ts"].hour for t in turns)
    days = collections.Counter(t["ts"].date().isoformat() for t in turns)
    kw = {k: sum(t["text"].count(k) for t in turns) for k in KEYWORDS}
    return {
        "turns": n,
        "human_chars": human_chars,
        "ai_chars_claude_only": ai_chars,
        "human_to_ai_ratio": round(human_chars / ai_chars, 4) if ai_chars else None,
        "median_len": lens[n // 2] if n else 0,
        "turns_le_4_chars": sum(1 for x in lens if x <= 4),
        "turns_le_12_chars": sum(1 for x in lens if x <= 12),
        "longest_len": lens[-1] if n else 0,
        "top_short_phrases": top_short,
        "by_hour": {h: hours[h] for h in sorted(hours)},
        "late_night_0_to_5": sum(hours[h] for h in range(0, 6)),
        "busiest_days": days.most_common(5),
        "keyword_counts": {k: v for k, v in sorted(kw.items(), key=lambda kv: -kv[1]) if v},
        "projects": collections.Counter(t["project"] for t in turns).most_common(8),
    }


def main():
    ap = argparse.ArgumentParser(description="提取本机会话里用户亲口说的话(只读、本地、已脱敏)")
    ap.add_argument("--days", type=int, default=30, help="最近 N 天,默认 30")
    ap.add_argument("--since", help="起始日期 YYYY-MM-DD(覆盖 --days)")
    ap.add_argument("--until", help="结束日期 YYYY-MM-DD(不含),默认明天")
    ap.add_argument("--source", choices=["all", "claude", "codex"], default="all")
    ap.add_argument("--project", help="只看项目名包含该子串的 Claude 会话")
    ap.add_argument("--exclude-project", action="append", default=[], help="排除项目名包含该子串的 Claude 会话,可重复")
    ap.add_argument("--mode", choices=["stats", "turns", "both"], default="both")
    ap.add_argument("--max-chars", type=int, default=300, help="单条话语最多输出多少字,默认 300")
    ap.add_argument("--limit", type=int, default=0, help="最多输出多少条话语,0 为不限(按时间取最近的)")
    ap.add_argument("--out", help="把输出写入该文件;默认只打印到终端")
    a = ap.parse_args()

    now = datetime.now().astimezone()
    until = (datetime.fromisoformat(a.until).astimezone() if a.until else now + timedelta(days=1))
    since = datetime.fromisoformat(a.since).astimezone() if a.since else now - timedelta(days=a.days)

    turns, ai = [], 0
    if a.source in ("all", "claude"):
        t, ai = load_claude(since, until, a.project, a.exclude_project)
        turns += t
    if a.source in ("all", "codex"):
        turns += load_codex(since, until, a.project)
    seen, uniq = set(), []
    for t in sorted(turns, key=lambda x: x["ts"]):
        k = (t["ts"].strftime("%Y-%m-%d %H:%M:%S"), t["text"])
        if k not in seen:
            seen.add(k)
            uniq.append(t)
    turns = uniq

    out = []
    if a.mode in ("stats", "both"):
        out.append("## STATS\n" + json.dumps(stats(turns, ai), ensure_ascii=False, indent=1, default=str))
    if a.mode in ("turns", "both"):
        sel = turns[-a.limit:] if a.limit else turns
        out.append("## TURNS (jsonl)")
        for t in sel:
            text = t["text"] if len(t["text"]) <= a.max_chars else t["text"][: a.max_chars] + "…"
            out.append(json.dumps({"ts": t["ts"].strftime("%Y-%m-%d %H:%M"), "src": t["source"], "proj": t["project"], "sid": t["session"], "text": text}, ensure_ascii=False))
    body = "\n".join(out) + "\n"
    if a.out:
        with open(os.path.expanduser(a.out), "w", encoding="utf-8") as fh:
            fh.write(body)
        print(f"已写入 {a.out}({len(turns)} 条)", file=sys.stderr)
    else:
        sys.stdout.write(body)


if __name__ == "__main__":
    main()
