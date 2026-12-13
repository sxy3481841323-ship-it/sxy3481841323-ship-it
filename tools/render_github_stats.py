import datetime as dt
import json
import os
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets" / "generated"

PALETTES = {
    "dark": {
        "bg": "#0d1117",
        "card": "#221f1d",
        "border": "#49413c",
        "text": "#f3ede3",
        "muted": "#c2b4a6",
        "rose": "#ef9081",
        "blue": "#a4bbce",
        "amber": "#e8ba85",
        "green": "#8dc5ad",
        "track": "#463d33",
    },
    "light": {
        "bg": "#ffffff",
        "card": "#faf7f1",
        "border": "#ded5ca",
        "text": "#382b25",
        "muted": "#6a5e55",
        "rose": "#a74439",
        "blue": "#465c70",
        "amber": "#945b24",
        "green": "#386653",
        "track": "#ece4d8",
    },
}


def api_get(url: str, headers: dict):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_github_metrics(owner: str) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-stats-builder"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    user = api_get(f"https://api.github.com/users/{owner}", headers)
    repos = api_get(f"https://api.github.com/users/{owner}/repos?per_page=100", headers)

    day_counts: dict[str, int] = {}
    total_commits = 0
    for rp in repos:
        rn = rp["name"]
        try:
            cms = api_get(f"https://api.github.com/repos/{owner}/{rn}/commits?per_page=100", headers)
            if isinstance(cms, list):
                for cm in cms:
                    d = cm["commit"]["author"]["date"][:10]
                    day_counts[d] = day_counts.get(d, 0) + 1
                    total_commits += 1
        except urllib.error.HTTPError:
            pass

    # Compute current & longest streak
    active_days = sorted(day_counts.keys())
    longest_streak = 0
    cur_run = 0
    prev_d = None
    best_end = None
    for ds in active_days:
        cur_d = dt.date.fromisoformat(ds)
        if prev_d and (cur_d - prev_d).days == 1:
            cur_run += 1
        else:
            cur_run = 1
        if cur_run > longest_streak:
            best_end = cur_d
            longest_streak = cur_run
        prev_d = cur_d

    # Build 48-day series ending at latest commit day (or today)
    end_d = dt.datetime.now(dt.timezone.utc).date()
    if prev_d is None or (end_d - prev_d).days > 1:
        cur_run = 0
    first_day = dt.date.fromisoformat(active_days[0]).strftime("%b %d") if active_days else None
    streak_dates = "—"
    if best_end:
        best_start = best_end - dt.timedelta(days=longest_streak - 1)
        streak_dates = f"{best_start:%b %d} – {best_end:%b %d}"
    series = []
    for i in range(47, -1, -1):
        d_str = (end_d - dt.timedelta(days=i)).isoformat()
        series.append((d_str, day_counts.get(d_str, 0)))

    return {
        "public_repos": int(user.get("public_repos", len(repos))),
        "total_commits": total_commits,
        "active_days": len(active_days),
        "longest_streak": longest_streak,
        "current_streak": cur_run,
        "commit_period": first_day + " – Present" if first_day else "—",
        "streak_dates": streak_dates,
        "series": series,
    }


def last_skill_count(theme: str) -> str:
    """The live feed step refreshes this count from registry.json after rendering."""
    badge=OUT_DIR/f"badge-skills-{theme}.svg"
    if not badge.exists():
        return "0"
    import re
    match=re.search(r"(\d+) 项共享技能", badge.read_text(encoding="utf-8"))
    return match[1] if match else "0"


def render_dual_stats_svg(m: dict, theme: str) -> str:
    c = PALETTES[theme]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="920" height="188" viewBox="0 0 920 188" role="img" aria-label="GitHub 统计与连续贡献">
  <!-- Left: GitHub Stats -->
  <rect x="0.5" y="0.5" width="449" height="187" rx="10" fill="{c['card']}" stroke="{c['border']}" />
  <text x="24" y="34" font-family="system-ui, -apple-system, 'Segoe UI', sans-serif" font-size="16" font-weight="700" fill="{c['rose']}">GitHub Stats</text>
  <g font-family="system-ui, -apple-system, 'Segoe UI', sans-serif" font-size="13">
    <circle cx="30" cy="64" r="4" fill="{c['amber']}" />
    <text x="44" y="68" fill="{c['muted']}">Public Commits</text>
    <text x="424" y="68" text-anchor="end" font-weight="700" fill="{c['text']}">{m['total_commits']}</text>

    <circle cx="30" cy="90" r="4" fill="{c['blue']}" />
    <text x="44" y="94" fill="{c['muted']}">Public Repositories</text>
    <text x="424" y="94" text-anchor="end" font-weight="700" fill="{c['text']}">{m['public_repos']}</text>

    <circle cx="30" cy="116" r="4" fill="{c['green']}" />
    <text x="44" y="120" fill="{c['muted']}">Active Commit Days</text>
    <text x="424" y="120" text-anchor="end" font-weight="700" fill="{c['text']}">{m['active_days']}</text>

    <circle cx="30" cy="142" r="4" fill="{c['rose']}" />
    <text x="44" y="146" fill="{c['muted']}">Shared Skills Published</text>
    <text x="424" y="146" text-anchor="end" font-weight="700" fill="{c['text']}">{last_skill_count(theme)}</text>
  </g>
  <rect x="24" y="162" width="180" height="7" rx="3" fill="#bd9b64" />
  <rect x="208" y="162" width="130" height="7" rx="3" fill="#b75a47" />
  <rect x="342" y="162" width="82" height="7" rx="3" fill="#59806a" />

  <!-- Right: Streak Stats -->
  <rect x="470.5" y="0.5" width="449" height="187" rx="10" fill="{c['card']}" stroke="{c['border']}" />
  <g font-family="system-ui, -apple-system, 'Segoe UI', sans-serif" text-anchor="middle">
    <text x="542" y="92" font-size="28" font-weight="800" fill="{c['text']}">{m['total_commits']}</text>
    <text x="542" y="116" font-size="12" font-weight="600" fill="{c['muted']}">Total Commits</text>
    <text x="542" y="136" font-size="11" fill="{c['muted']}">{m.get('commit_period','—')}</text>

    <line x1="615" y1="34" x2="615" y2="154" stroke="{c['border']}" stroke-width="1" />

    <circle cx="695" cy="84" r="42" fill="none" stroke="{c['track']}" stroke-width="6" />
    <circle cx="695" cy="84" r="42" fill="none" stroke="{c['rose']}" stroke-width="6" stroke-dasharray="220 44" stroke-linecap="round" transform="rotate(-90 695 84)" />
    <text x="695" y="95" font-size="30" font-weight="800" fill="{c['text']}">{m['current_streak']}</text>
    <text x="695" y="148" font-size="12" font-weight="700" fill="{c['amber']}">Current Streak (Days)</text>

    <line x1="775" y1="34" x2="775" y2="154" stroke="{c['border']}" stroke-width="1" />

    <text x="848" y="92" font-size="28" font-weight="800" fill="{c['text']}">{m['longest_streak']}</text>
    <text x="848" y="116" font-size="12" font-weight="600" fill="{c['muted']}">Longest Streak</text>
    <text x="848" y="136" font-size="11" fill="{c['muted']}">{m.get('streak_dates','—')}</text>
  </g>
</svg>
'''


def render_candlestick_svg(m: dict, theme: str) -> str:
    c = PALETTES[theme]
    # Build 24-bar 2-day rolling OHLCV series over the last 48 days
    day_map = {ds: val for ds, val in m["series"]}
    end_d = dt.date.fromisoformat(m["series"][-1][0]) if m["series"] else dt.date.today()

    bars = []
    price = 100.0
    for k in range(23, -1, -1):
        d0 = (end_d - dt.timedelta(days=k * 2 + 1)).isoformat()
        d1 = (end_d - dt.timedelta(days=k * 2)).isoformat()
        c0 = day_map.get(d0, 0)
        c1 = day_map.get(d1, 0)
        vol = c0 + c1
        open_p = price
        for cnt in (c0, c1):
            if cnt > 0:
                price += 1.6 * cnt - 0.6
            else:
                price -= 1.8
        close_p = price
        high_p = max(open_p, close_p) + 0.55 * max(c0, c1) + 0.45
        low_p = min(open_p, close_p) - (1.1 if min(c0, c1) == 0 else 0.45)
        bars.append((d1[5:], open_p, high_p, low_p, close_p, vol))

    closes = [b[4] for b in bars]
    ma5 = [sum(closes[max(0, i - 4) : i + 1]) / len(closes[max(0, i - 4) : i + 1]) for i in range(len(bars))]
    ma10 = [sum(closes[max(0, i - 9) : i + 1]) / len(closes[max(0, i - 9) : i + 1]) for i in range(len(bars))]

    x0, x1 = 52.0, 892.0
    py0, py1 = 46.0, 156.0
    vy0, vy1 = 170.0, 202.0
    p_min = min(b[3] for b in bars) - 1.5
    p_max = max(b[2] for b in bars) + 1.5
    v_max = max(3, max(b[5] for b in bars))

    def map_py(val: float) -> float:
        return py1 - ((val - p_min) / max(1e-6, p_max - p_min)) * (py1 - py0)

    n = len(bars)
    step = (x1 - x0) / n
    candles_svg = []
    vol_svg = []
    ma5_pts = []
    ma10_pts = []

    for i, (lbl, op, hi, lo, cl, vol) in enumerate(bars):
        cx = x0 + (i + 0.5) * step
        col = c["green"] if cl >= op else c["rose"]
        y_hi, y_lo = map_py(hi), map_py(lo)
        y_op, y_cl = map_py(op), map_py(cl)
        body_y = min(y_op, y_cl)
        body_h = max(2.5, abs(y_cl - y_op))

        candles_svg.append(
            f'<line x1="{cx:.1f}" y1="{y_hi:.1f}" x2="{cx:.1f}" y2="{y_lo:.1f}" stroke="{col}" stroke-width="1.6" />'
            f'<rect x="{cx - 9:.1f}" y="{body_y:.1f}" width="18" height="{body_h:.1f}" rx="1.5" fill="{col}" />'
        )
        vh = (vol / v_max) * (vy1 - vy0)
        if vol > 0:
            vol_svg.append(f'<rect x="{cx - 8:.1f}" y="{vy1 - vh:.1f}" width="16" height="{max(2.0, vh):.1f}" rx="1" fill="{col}" opacity="0.72" />')

        ma5_pts.append(f"{cx:.1f},{map_py(ma5[i]):.1f}")
        ma10_pts.append(f"{cx:.1f},{map_py(ma10[i]):.1f}")

    x_ticks = []
    for idx in (0, 6, 12, 18, 23):
        tx = x0 + (idx + 0.5) * step
        x_ticks.append(f'<text x="{tx:.1f}" y="218" text-anchor="middle">{bars[idx][0]}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="920" height="228" viewBox="0 0 920 228" role="img" aria-label="Contribution Candlestick Chart (OHLCV)">
  <rect x="0.5" y="0.5" width="919" height="227" rx="10" fill="{c['card']}" stroke="{c['border']}" />
  <text x="24" y="30" font-family="system-ui, -apple-system, 'Segoe UI', sans-serif" font-size="14" font-weight="700" fill="{c['blue']}">Contribution Candlestick Chart (OHLCV)</text>
  <text x="896" y="30" text-anchor="end" font-family="system-ui, -apple-system, 'Segoe UI', sans-serif" font-size="11" font-weight="600"><tspan fill="{c['amber']}">━ MA5</tspan>   <tspan fill="{c['blue']}">━ MA10</tspan></text>

  <line x1="{x0}" y1="{py0}" x2="{x1}" y2="{py0}" stroke="{c['border']}" stroke-dasharray="3 3" />
  <line x1="{x0}" y1="{(py0+py1)/2:.1f}" x2="{x1}" y2="{(py0+py1)/2:.1f}" stroke="{c['border']}" stroke-dasharray="3 3" />
  <line x1="{x0}" y1="{py1}" x2="{x1}" y2="{py1}" stroke="{c['border']}" />
  <line x1="{x0}" y1="164" x2="{x1}" y2="164" stroke="{c['border']}" />

  {''.join(candles_svg)}
  <polyline fill="none" stroke="{c['amber']}" stroke-width="1.8" points="{' '.join(ma5_pts)}" />
  <polyline fill="none" stroke="{c['blue']}" stroke-width="1.8" points="{' '.join(ma10_pts)}" />
  {''.join(vol_svg)}

  <g font-family="system-ui, -apple-system, 'Segoe UI', sans-serif" font-size="10.5" fill="{c['muted']}">
    <text x="44" y="{py0+4}" text-anchor="end">{p_max:.0f}</text>
    <text x="44" y="{py1+4}" text-anchor="end">{p_min:.0f}</text>
    {''.join(x_ticks)}
  </g>
</svg>
'''


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "sxy3481841323-ship-it")
    m = fetch_github_metrics(owner)
    for theme in ("dark", "light"):
        s_svg = render_dual_stats_svg(m, theme)
        c_svg = render_candlestick_svg(m, theme)
        ET.fromstring(s_svg)
        ET.fromstring(c_svg)
        (OUT_DIR / f"github-stats-{theme}.svg").write_text(s_svg, encoding="utf-8")
        (OUT_DIR / f"github-candles-{theme}.svg").write_text(c_svg, encoding="utf-8")
    print(f"STATS & CANDLES SVG OK: commits={m['total_commits']}, streak={m['current_streak']}d")


if __name__ == "__main__":
    main()
