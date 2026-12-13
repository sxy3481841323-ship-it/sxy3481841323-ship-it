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
    if not skills:
        raise ValueError("Empty skills registry. Previous version preserved.")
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


_BOT_LOGIN = re.compile(
    r"\[bot\]|(?:^|[-_ ])bot(?:$|[-_ ])|github-actions|dependabot|"
    r"renovate|semantic-release|web-flow\[bot\]|^automation$|^\w+bot$", re.I
)
_ROUTINE = re.compile(
    r"\[(?:skip ci|ci skip|no ci)\]|\b(?:auto[-_ ]?(?:update|sync|refresh|publish|generate)[a-z]*|"
    r"nightly|daily|dependenc(?:y|ies)|lockfile|typos?|readme(?:\.md)?|changelog|"
    r"(?:refresh|update|sync|publish|rebuild|regenerate)(?: the)? (?:ai[- ]?)?"
    r"(?:news|feed|radar|digest|snapshot|stats|registry|data|assets)|"
    r"(?:news|feed|radar|digest|snapshot|stats|data) (?:refresh|update|sync))\b|"
    r"每日(?:更新|同步|简报|快报|情报|晨报)|(?:今日|本期)(?:雷达|简报|快报|情报|晨报)|"
    r"自动(?:更新|同步|发布|抓取)|(?:更新|刷新|同步|发布|抓取)(?:今日|每日|本期|最新|雷达|AI|市场|全球|资讯|数据|快照|内容|行情|新闻|日报|晨报|情报)|"
    r"修正错别字|格式化代码|依赖升级|定时同步|例行维护", re.I
)
_FEATURE_TAG = re.compile(r"^(?:feat(?:ure)?|enhancement)(?:\([^)]*\))?!?\s*[:：]\s*", re.I)
_FEATURE_VERB = re.compile(
    r"^(?:add|enable|introduce|implement|support|launch|ship|integrate|build|create|"
    r"allow|extend|bring|redesign)\s+\S|^(?:新增|新加|增加|添加|引入|接入|上线|支持|实现|开放|推出|加入|集成|允许|提供|启用).", re.I
)
_MAINTENANCE = re.compile(
    r"^(?:merge|revert|initial commit|chore|ci|docs?|test(?:s)?|lint|refactor|"
    r"style|bump|release|maintenance|format|update|refresh|sync|fix(?:up)?|wip)\b|"
    r"^(?:add|enable|introduce|create) (?:a |the )?(?:docs?|tests?|comments?|badges?|workflow|"
    r"license|screenshots?|release notes?|ci|version|icons?)\b|"
    r"^(?:合并|回滚|修复|调整|清理|格式化|重构|维护|更新文档|版本升级|补充说明|同步)|"
    r"^(?:新增|增加|添加)(?:注释|文档|截图|单测|测试|徽章|说明)|"
    r"^(?:new feature|feature|changes?|updates?|minor changes?|done|新功能|更新|优化|小改|测试)[.。!！ ]*$", re.I
)


def _feature_title(item):
    if item.get("bot") or item.get("merge"):
        return ""
    for key in ("author", "login", "author/login"):
        name = item.get(key, "")
        if isinstance(name, dict):
            if str(name.get("type", "")).lower() == "bot":
                return ""
            name = name.get("login", "")
        if _BOT_LOGIN.search(str(name)):
            return ""
    raw = str(item.get("msg") or "").partition("\n")[0].strip()
    if not raw or _ROUTINE.search(raw):
        return ""
    title = _FEATURE_TAG.sub("", raw, count=1).strip()
    if _MAINTENANCE.search(title) or not re.search(r"\w", title):
        return ""
    return title if title != raw or _FEATURE_VERB.match(title) else ""


def _commit_time(iso_date):
    timestamp = dt.datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
    return timestamp.astimezone(dt.timezone.utc) if timestamp.tzinfo else timestamp.replace(tzinfo=dt.timezone.utc)


def select_updates(items, limit=3):
    """Return latest distinct feature titles as {repo,date,msg,url}, or fewer."""
    if limit <= 0:
        return []
    candidates = []
    for item in items:
        if not all(item.get(k) for k in ("repo", "date", "msg", "url")):
            continue
        title = _feature_title(item)
        if not title:
            continue
        try:
            timestamp = _commit_time(item["date"])
        except (AttributeError, ValueError, TypeError):
            continue
        candidates.append((timestamp, dict(repo=item["repo"], date=item["date"], msg=title, url=item["url"])))
    result, urls, subjects = [], set(), set()
    for _, row in sorted(candidates, key=lambda pair: pair[0], reverse=True):
        key = re.sub(r"[\s。.!！]+", " ", row["msg"].casefold()).strip()
        if row["url"] in urls or key in subjects:
            continue
        result.append(row)
        urls.add(row["url"])
        subjects.add(key)
        if len(result) == limit:
            break
    return result


def _feature_api(path):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-feed-sync"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request("https://api.github.com/" + path, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as response:
        rows = json.load(response)
    if not isinstance(rows, list):
        raise ValueError("Expected a list of public GitHub records")
    return rows


def _public_sources(owner):
    page = 1
    while True:
        repos = _feature_api(f"users/{owner}/repos?type=owner&per_page=100&page={page}")
        for repo in repos:
            name = repo.get("name", "")
            if (repo.get("private") is False and repo.get("fork") is False
                    and repo.get("visibility", "public") == "public"
                    and (repo.get("owner") or {}).get("login", "").casefold() == owner.casefold()
                    and re.fullmatch(r"[\w.-]+", name) and name.casefold() != owner.casefold()):
                yield name
        if len(repos) < 100:
            break
        page += 1


def fetch_real_commits(owner: str) -> tuple[list[dict], str]:
    """Read up to 100 default-branch commits per owned public nonfork repo."""
    if not re.fullmatch(r"[A-Za-z0-9-]+", owner):
        raise ValueError("Invalid GitHub owner")
    items = []
    for repo in _public_sources(owner):
        try:
            commits = _feature_api(f"repos/{owner}/{repo}/commits?per_page=100")
        except urllib.error.HTTPError as error:
            if error.code == 409:  # Empty Git repository.
                continue
            raise
        for entry in commits:
            authorship = entry.get("author") or {}
            commit = entry.get("commit") or {}
            author = commit.get("author") or {}
            items.append({
                "repo": repo, "date": author.get("date"), "msg": commit.get("message"),
                "url": entry.get("html_url"), "login": authorship.get("login"),
                "author": author.get("name"), "bot": authorship.get("type") == "Bot",
                "merge": len(entry.get("parents") or []) > 1,
            })
    # Compatibility slot only: no automated sync timestamp is displayed.
    return select_updates(items), ""


def feature_caption(row):
    """Keep the source title, with compact labels for lists of skill names."""
    captions = {
        "03042cffa7555b6170c519b3838b011b28c198aa": "新增 Blender、GLSL、WebGL 动效和安全审计技能",
        "eab1c8c95cf85d6c738afbdef95ee787eddca95d": "加入夜间任务、DeepSeek 协作与双风格界面设计",
        "755a7fcc5dfc45d158f9280d4af59234eb5f224f": "加入 3D 水面与材质、音频合成及插画技能",
    }
    key = row["url"].rsplit("/",1)[-1]
    if key in captions:
        return captions[key]
    text = row["msg"]
    if row["repo"] == "agent-skills":
        batch = re.fullmatch(r"add (\d+) GitHub skills \((.*)\)", text, re.I)
        if batch:
            return f"新增 {batch[1]} 项技能 · {batch[2]}"
        if text.lower().startswith("add "):
            text = "新增 " + text[4:]
    return text

def safe_link(url, caption):
    if not url.startswith("https://"):
        return html.escape(caption)
    return f'<a href="{html.escape(url, quote=True)}">{html.escape(caption)}</a>'

def build_live_feed_html(feed, skill, commits, latest_bot_sync=""):
    lines = []
    if commits:
        for row in commits[:3]:
            label = safe_link(row["url"], feature_caption(row))
            lines.append(f'<p><code>{html.escape(row["date"][5:10])}</code>　{html.escape(row["repo"])}　{label}</p>')
    lines.append('<p><strong>今日技能</strong>　'+safe_link(skill["url"],skill["name"])+'　·　'+html.escape(skill["category"])+'</p>')
    official = sorted(feed.get("official", []),key=lambda x:x.get("importance",0),reverse=True)[:2]
    news = official + feed.get("community", [])[:3]
    if news:
        lines += ['<details>', '<summary>野生 AI 雷达 · 本期选读</summary>', '<ul>']
        for item in news:
            title = item.get("title_zh") or item.get("title")
            if title:
                lines.append('<li>'+safe_link(item.get('url',''),title)+'</li>')
        lines += ['</ul>','<p><a href="https://sxy3481841323-ship-it.github.io/ai-pulse-radar/">打开完整雷达 →</a></p>','</details>']
    return "\n".join(lines)

def sync_count(count):
    """Update the rendered files staged by profile-assets.yml, leaving templates alone."""
    if type(count) is not int or count < 1:
        raise ValueError("Missing skills registry")
    generated=ROOT/"assets"/"generated"
    for theme in ("light","dark"):
        for name in ("skills-card","badge-skills","github-stats"):
            target=generated/f"{name}-{theme}.svg"
            if not target.is_file():
                raise FileNotFoundError(target)
            src=target.read_text(encoding="utf-8")
            if name=="github-stats":
                updated,n=re.subn(r'(<text x="424" y="146" [^>]*>)\d+(</text>)',lambda m:m[1]+str(count)+m[2],src)
            else:
                updated,n=re.subn(r'\d+(?= 项)',str(count),src)
            if n<1:
                raise ValueError(f"Missing skill count in {target.name}")
            if updated!=src:
                target.write_text(updated,encoding="utf-8")


def inject_block(path: Path, block: str) -> None:
    txt = path.read_text(encoding="utf-8")
    pattern = re.compile(r"<!-- live_feed starts -->.*?<!-- live_feed ends -->", re.S)
    replacement = f"<!-- live_feed starts -->\n{block}\n<!-- live_feed ends -->"
    if len(pattern.findall(txt)) != 1:
        raise ValueError("Expected one live feed marker pair in README")
    path.write_text(pattern.sub(lambda m: replacement, txt), encoding="utf-8")


def main() -> None:
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "sxy3481841323-ship-it")
    feed = fetch_json(RADAR_FEED_URL, RADAR_LOCAL_FALLBACK)
    reg = fetch_json(SKILLS_REG_URL, SKILLS_LOCAL_FALLBACK)
    skill = draw_daily_skill(reg)
    commits, latest_bot_sync = fetch_real_commits(owner)
    block = build_live_feed_html(feed, skill, commits, latest_bot_sync)
    sync_count(skill["total"])
    inject_block(ROOT / "README.md", block)
    print(f"LIVE FEED SYNCED: skill={skill['name']}, real_commits={len(commits)}, week={feed.get('week_label')}")


if __name__ == "__main__":
    main()
