import datetime as dt
import hashlib
import html
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RADAR_FEED_URL = "https://sxy3481841323-ship-it.github.io/ai-pulse-radar/data/feed.json"
RADAR_LOCAL_FALLBACK = ROOT.parent / "ai-pulse-radar" / "data" / "feed.json"
SKILLS_REG_URL = "https://raw.githubusercontent.com/sxy3481841323-ship-it/agent-skills/main/registry.json"
SKILLS_LOCAL_FALLBACK = ROOT.parent / "agent-skills" / "registry.json"
BOT_PATTERNS = ("Auto-update", "[skip ci]", "refresh self-hosted", "Merge pull request", "Initial commit")


def fetch_json(url: str, fallback: Path) -> dict:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "profile-feed-sync"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        if fallback.exists():
            return json.loads(fallback.read_text(encoding="utf-8"))
        raise


def draw_daily_skill(reg: dict) -> dict:
    skills = reg.get("skills", [])
    today_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    idx = int(hashlib.sha256(today_utc.encode()).hexdigest(), 16) % len(skills)
    sk = skills[idx]
    desc = re.sub(r"\s+", " ", (sk.get("description") or "").strip())
    if len(desc) > 112:
        desc = desc[:110].rstrip() + "…"
    name = sk.get("name", "skill")
    return {
        "total": len(skills),
        "name": name,
        "category": sk.get("category") or "general",
        "file_count": int(sk.get("file_count", 1)),
        "url": sk.get("read_url") or f"https://github.com/sxy3481841323-ship-it/agent-skills/tree/main/skills/{name}",
        "desc": desc,
    }


def fetch_real_commits(owner: str) -> tuple[list[dict], str]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-feed-sync"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(f"https://api.github.com/users/{owner}/repos?per_page=100", headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        repos = json.loads(r.read().decode("utf-8"))

    commits = []
    seen = set()
    latest_bot_sync = ""
    for rp in repos:
        rn = rp["name"]
        try:
            creq = urllib.request.Request(f"https://api.github.com/repos/{owner}/{rn}/commits?per_page=30", headers=headers)
            with urllib.request.urlopen(creq, timeout=15) as cr:
                items = json.loads(cr.read().decode("utf-8"))
                if isinstance(items, list):
                    for cm in items:
                        msg = cm["commit"]["message"].splitlines()[0].strip()
                        d_iso = cm["commit"]["author"]["date"]
                        if "Auto-update" in msg and not latest_bot_sync:
                            latest_bot_sync = f"{d_iso[5:10]} {d_iso[11:16]} UTC"
                        if any(pat in msg for pat in BOT_PATTERNS):
                            continue
                        short_msg = msg[:44] + ("…" if len(msg) > 44 else "")
                        if (rn, short_msg) in seen:
                            continue
                        seen.add((rn, short_msg))
                        commits.append({"repo": rn, "date": d_iso, "msg": short_msg, "url": cm["html_url"]})
        except urllib.error.HTTPError:
            pass

    commits.sort(key=lambda x: x["date"], reverse=True)
    return commits[:4], (latest_bot_sync or "每日自动同步")


def build_live_feed_html(feed: dict, skill: dict, commits: list[dict], latest_bot_sync: str) -> str:
    official = sorted(feed.get("official", []), key=lambda x: x.get("importance", 0), reverse=True)[:2]
    community = feed.get("community", [])[:3]

    left_lines = []
    for item in official:
        org = str(item.get("org", "AI"))
        raw_title = str(item.get("title_zh") or item.get("title") or "")
        title = html.escape(raw_title)
        url = html.escape(str(item.get("url") or "#"))
        if org.lower() in raw_title.lower() or (org.lower() == "google" and "谷歌" in raw_title):
            left_lines.append(f'• <a href="{url}">{title}</a>')
        else:
            left_lines.append(f'• <strong>[{html.escape(org)}]</strong> <a href="{url}">{title}</a>')
    for item in community:
        title = html.escape(str(item.get("title_zh") or item.get("title") or ""))
        url = html.escape(str(item.get("url") or "#"))
        left_lines.append(f'• <a href="{url}">{title}</a>')

    left_html = "<br />\n      ".join(left_lines)

    right_lines = []
    for cm in commits:
        rn = html.escape(cm["repo"])
        msg = html.escape(cm["msg"])
        url = html.escape(cm["url"])
        mm_dd = html.escape(cm["date"][5:10])
        right_lines.append(f'• <code>{rn}</code> <a href="{url}">{msg}</a> <sub>{mm_dd}</sub>')
    right_html = "<br />\n      ".join(right_lines)

    sk_name = html.escape(skill["name"])
    sk_cat = html.escape(skill["category"])
    sk_url = html.escape(skill["url"])
    sk_desc = html.escape(skill["desc"])

    return f'''<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <strong>📡 野生 AI 雷达 · 最新一期情报</strong><br /><br />
      {left_html}<br /><br />
      <sub><a href="https://sxy3481841323-ship-it.github.io/ai-pulse-radar/">查看完整雷达 →</a></sub>
    </td>
    <td width="50%" valign="top">
      <strong>🎲 今日技能抽卡</strong> · <a href="{sk_url}"><code>{sk_name}</code></a><br />
      <sub>{sk_desc}</sub><br /><br />
      <strong>🔨 近期功能提交</strong><br />
      {right_html}
    </td>
  </tr>
</table>'''


def inject_block(path: Path, block: str) -> None:
    if not path.exists():
        return
    txt = path.read_text(encoding="utf-8")
    pattern = re.compile(r"<!-- live_feed starts -->.*?<!-- live_feed ends -->", re.S)
    replacement = f"<!-- live_feed starts -->\n{block}\n<!-- live_feed ends -->"
    if pattern.search(txt):
        path.write_text(pattern.sub(replacement, txt), encoding="utf-8")


def main() -> None:
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "sxy3481841323-ship-it")
    feed = fetch_json(RADAR_FEED_URL, RADAR_LOCAL_FALLBACK)
    reg = fetch_json(SKILLS_REG_URL, SKILLS_LOCAL_FALLBACK)
    skill = draw_daily_skill(reg)
    commits, latest_bot_sync = fetch_real_commits(owner)
    block = build_live_feed_html(feed, skill, commits, latest_bot_sync)
    inject_block(ROOT / "README.md", block)
    inject_block(ROOT / "preview.html", block)
    print(f"LIVE FEED SYNCED: skill={skill['name']}, real_commits={len(commits)}, week={feed.get('week_label')}")


if __name__ == "__main__":
    main()
