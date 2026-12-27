import datetime as dt
import html
import json
import os
import sys
import urllib.request
from collections import defaultdict

SVG_W = 980
PAD = 24
MAX_LANGS = 50

FALLBACK_COLORS = {
    "C++": "#f34b7d", "Java": "#b07219", "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6", "Rust": "#dea584", "CSS": "#563d7c",
    "GLSL": "#5686a5", "HTML": "#e34c26", "CMake": "#DA3434",
    "Python": "#3572A5", "Shell": "#89e051", "Batchfile": "#C1F12E",
    "C": "#555555", "C#": "#178600", "Go": "#00ADD8", "Kotlin": "#A97BFF",
    "Lua": "#000080", "PHP": "#4F5D95", "Ruby": "#701516", "Swift": "#F05138",
}

GRAPHQL_URL = "https://api.github.com/graphql"
QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    createdAt
    followers { totalCount }
    following { totalCount }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            weekday
            contributionCount
          }
        }
      }
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 50, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
  }
}
"""


def esc(value):
    return html.escape(str(value), quote=True)


def fetch_github(login, token):
    body = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "github-showcase",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read().decode())
    if result.get("errors"):
        raise RuntimeError(f"GraphQL error: {result['errors']}")
    user = result.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"User '{login}' not found")
    return user


def normalize(user):
    cal = user["contributionsCollection"]["contributionCalendar"]
    weeks = cal["weeks"]

    lang_bytes = defaultdict(int)
    lang_color = {}
    stars = 0

    for repo in user["repositories"]["nodes"]:
        stars += repo.get("stargazerCount", 0)
        for edge in repo.get("languages", {}).get("edges", []):
            node = edge["node"]
            name = node["name"]
            lang_bytes[name] += edge["size"]
            if node.get("color"):
                lang_color[name] = node["color"]

    total_bytes = sum(lang_bytes.values()) or 1
    langs = []
    for name, size in sorted(lang_bytes.items(), key=lambda x: x[1], reverse=True)[:MAX_LANGS]:
        color = lang_color.get(name) or FALLBACK_COLORS.get(name) or "#8b949e"
        langs.append({"name": name, "percent": size / total_bytes * 100, "color": color})

    all_days = []
    for week in weeks:
        for day in week["contributionDays"]:
            all_days.append((dt.date.fromisoformat(day["date"]), day["contributionCount"]))
    all_days.sort()

    active_days = sum(1 for _, c in all_days if c > 0)

    longest = 0
    current = 0
    prev = None
    for day, count in all_days:
        if count > 0:
            current = current + 1 if prev and (day - prev).days == 1 else 1
            longest = max(longest, current)
            prev = day
        else:
            current = 0
            prev = None

    today = dt.date.today()
    current_streak = 0
    reversed_days = [(day, count) for day, count in all_days if day <= today]
    if reversed_days:
        idx = len(reversed_days) - 1
        if reversed_days[idx][0] == today and reversed_days[idx][1] == 0:
            idx -= 1
        expected = reversed_days[idx][0] if idx >= 0 else None
        while idx >= 0:
            day, count = reversed_days[idx]
            if count > 0 and (expected is None or day == expected):
                current_streak += 1
                expected = day - dt.timedelta(days=1)
                idx -= 1
            else:
                break

    created = dt.date.fromisoformat(user["createdAt"][:10])
    years = max(0, (today - created).days // 365)

    cc = user["contributionsCollection"]
    return {
        "login": user["login"],
        "name": user.get("name") or user["login"],
        "years": years,
        "followers": user.get("followers", {}).get("totalCount", 0),
        "following": user.get("following", {}).get("totalCount", 0),
        "contributions": cal["totalContributions"],
        "commits": cc["totalCommitContributions"],
        "prs": cc["totalPullRequestContributions"],
        "issues": cc["totalIssueContributions"],
        "repos": user["repositories"]["totalCount"],
        "stars": stars,
        "weeks": weeks,
        "streaks": {
            "current": current_streak,
            "longest": longest,
            "active_days": active_days,
        },
        "langs": langs,
    }


def render_svg(data):
    weeks = data["weeks"][-53:]
    weeks_count = len(weeks)

    stat_gap = 12
    stat_w = (SVG_W - PAD * 2 - stat_gap * 5) / 6

    act_x = PAD + 232 + 16
    act_y = 146
    act_w = 684
    act_h = 206

    hm_cell = 10
    hm_gap = 2
    hm_x0 = act_x + 25
    hm_y0 = act_y + 82
    hm_w = weeks_count * (hm_cell + hm_gap) - hm_gap
    hm_h = 7 * hm_cell + 6 * hm_gap

    chart_y0 = act_y + 40
    chart_h = 34

    week_totals = [
        sum(day["contributionCount"] for day in week["contributionDays"])
        for week in weeks
    ]
    max_week = max(week_totals) if week_totals and max(week_totals) > 0 else 1

    points = []
    for idx, val in enumerate(week_totals):
        x = hm_x0 + idx * (hm_cell + hm_gap) + hm_cell / 2
        y = chart_y0 + chart_h - (val / max_week) * chart_h
        points.append(f"{x:.1f},{y:.1f}")

    area_points = (
        f"{hm_x0:.1f},{chart_y0 + chart_h} "
        + " ".join(points)
        + f" {hm_x0 + hm_w:.1f},{chart_y0 + chart_h}"
    )
    line_points = " ".join(points)

    def cell_fill(count):
        if count == 0:
            return "var(--empty)"
        if count <= 2:
            return "#0e4429"
        if count <= 4:
            return "#006d32"
        if count <= 7:
            return "#26a641"
        return "#39d353"

    heatmap = []
    for col, week in enumerate(weeks):
        for day in week["contributionDays"]:
            wd = day["weekday"]
            x = hm_x0 + col * (hm_cell + hm_gap)
            y = hm_y0 + wd * (hm_cell + hm_gap)
            heatmap.append(
                f'<rect x="{x}" y="{y}" width="{hm_cell}" height="{hm_cell}" rx="2" '
                f'fill="{cell_fill(day["contributionCount"])}">'
                f'<title>{day["date"]}: {day["contributionCount"]}</title></rect>'
            )

    month_labels = []
    last_month = None
    for col, week in enumerate(weeks):
        days = week["contributionDays"]
        first_valid = next((d for d in days if d["date"]), None)
        if not first_valid:
            continue
        month = dt.date.fromisoformat(first_valid["date"]).month
        if month != last_month:
            if 0 < col < weeks_count - 1:
                label = dt.date.fromisoformat(first_valid["date"]).strftime("%b")
                month_labels.append(
                    f'<text x="{hm_x0 + col * (hm_cell + hm_gap)}" y="{hm_y0 + hm_h + 16}" '
                    f'font-size="10" fill="var(--muted)">{label}</text>'
                )
            last_month = month

    langs = data["langs"]
    lang_rows = (len(langs) + 4) // 5 if langs else 0
    lang_panel_h = 72 + max(1, lang_rows) * 22 + 8
    lang_y = 368
    svg_h = lang_y + lang_panel_h + 16

    bar_x = PAD + 18
    bar_y = lang_y + 42
    bar_w = SVG_W - bar_x * 2
    bar_h = 14

    bar_segments = []
    cx = bar_x
    for lang in langs:
        width = bar_w * (lang["percent"] / 100.0)
        if width > 0:
            bar_segments.append(
                f'<rect x="{cx:.2f}" y="{bar_y}" width="{width:.2f}" height="{bar_h}" fill="{lang["color"]}"/>'
            )
        cx += width

    col_w = (SVG_W - (PAD + 18) * 2) / 5.0
    grid_y0 = lang_y + 76
    lang_items = []

    for idx, lang in enumerate(langs):
        col = idx % 5
        row = idx // 5
        x = PAD + 18 + col * col_w
        y = grid_y0 + row * 22
        name = esc(lang["name"])
        if len(name) > 14:
            name = name[:13] + "…"
        pct = f'{lang["percent"]:.2f}%' if lang["percent"] >= 0.01 else "<0.01%"
        lang_items.append(
            f'<circle cx="{x + 5}" cy="{y - 4}" r="4.5" fill="{lang["color"]}"/>'
            f'<text x="{x + 16}" y="{y}" font-size="12" fill="var(--text)">{name}</text>'
            f'<text x="{x + col_w - 12}" y="{y}" font-size="12" fill="var(--muted)" text-anchor="end">{pct}</text>'
        )

    def stat_card(idx, label, value, color_var):
        x = PAD + idx * (stat_w + stat_gap)
        return (
            f'<rect x="{x:.1f}" y="68" width="{stat_w:.1f}" height="62" rx="10" '
            f'fill="var(--panel)" stroke="var(--border)"/>'
            f'<text x="{x + 12:.1f}" y="91" font-size="11" fill="var(--muted)">{esc(label)}</text>'
            f'<text x="{x + 12:.1f}" y="116" font-size="20" font-weight="700" fill="{color_var}">{esc(value)}</text>'
        )

    cards = "".join([
        stat_card(0, "Contributions", data["contributions"], "var(--green)"),
        stat_card(1, "Commits", data["commits"], "var(--accent)"),
        stat_card(2, "Total Stars", data["stars"], "var(--gold)"),
        stat_card(3, "Public Repos", data["repos"], "var(--orange)"),
        stat_card(4, "Pull Requests", data["prs"], "var(--text)"),
        stat_card(5, "Issues", data["issues"], "var(--text)"),
    ])

    langs_content = (
        "".join(lang_items)
        if langs
        else f'<text x="{PAD + 18}" y="{lang_y + 78}" font-size="12" fill="var(--muted)">No public language data</text>'
    )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{SVG_W}" height="{svg_h}" viewBox="0 0 {SVG_W} {svg_h}" fill="none" role="img" aria-label="GitHub Showcase">
  <defs>
    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#39d353" stop-opacity="0.40"/>
      <stop offset="100%" stop-color="#39d353" stop-opacity="0.02"/>
    </linearGradient>
    <clipPath id="barClip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="7"/></clipPath>
    <style>
      :root {{
        --text: #e6edf3;
        --muted: #8b949e;
        --accent: #58a6ff;
        --green: #39d353;
        --orange: #f0883e;
        --gold: #e3b341;
        --border: #30363d;
        --panel: rgba(13,17,23,0.55);
        --empty: #161b22;
      }}
      @media (prefers-color-scheme: light) {{
        :root {{
          --text: #1f2328;
          --muted: #59636e;
          --accent: #0969da;
          --green: #1a7f37;
          --orange: #bc4c00;
          --gold: #9a6700;
          --border: #d0d7de;
          --panel: rgba(246,248,250,0.75);
          --empty: #ebedf0;
        }}
      }}
      text {{
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif;
      }}
    </style>
  </defs>

  <text x="{PAD}" y="36" font-size="22" font-weight="700" fill="var(--accent)">{esc(data["name"])} <tspan fill="var(--muted)" font-weight="400">(@{esc(data["login"])})</tspan></text>
  <text x="{SVG_W - PAD}" y="36" font-size="12" fill="var(--muted)" text-anchor="end">Joined GitHub {data["years"]} year{"s" if data["years"] != 1 else ""} ago · {data["followers"]} followers</text>

  {cards}

  <rect x="{PAD}" y="146" width="232" height="206" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{PAD + 16}" y="174" font-size="12" font-weight="600" fill="var(--muted)">STREAKS</text>

  <rect x="{PAD + 16}" y="190" width="3" height="40" rx="1.5" fill="var(--orange)"/>
  <text x="{PAD + 28}" y="204" font-size="11" fill="var(--muted)">Current streak</text>
  <text x="{PAD + 28}" y="228" font-size="22" font-weight="700" fill="var(--orange)">{data["streaks"]["current"]} <tspan font-size="12" font-weight="400" fill="var(--muted)">days</tspan></text>

  <rect x="{PAD + 16}" y="248" width="3" height="40" rx="1.5" fill="var(--gold)"/>
  <text x="{PAD + 28}" y="262" font-size="11" fill="var(--muted)">Longest streak</text>
  <text x="{PAD + 28}" y="286" font-size="22" font-weight="700" fill="var(--gold)">{data["streaks"]["longest"]} <tspan font-size="12" font-weight="400" fill="var(--muted)">days</tspan></text>

  <text x="{PAD + 16}" y="328" font-size="11" fill="var(--muted)">Active days: <tspan fill="var(--text)">{data["streaks"]["active_days"]}</tspan> · Following: {data["following"]}</text>

  <rect x="{act_x}" y="{act_y}" width="{act_w}" height="{act_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{hm_x0}" y="{act_y + 24}" font-size="12" font-weight="600" fill="var(--muted)">ACTIVITY (LAST YEAR)</text>
  <text x="{act_x + act_w - 25}" y="{act_y + 24}" font-size="11" fill="var(--muted)" text-anchor="end">{data["contributions"]} contributions</text>

  <polygon points="{area_points}" fill="url(#areaGrad)"/>
  <polyline points="{line_points}" fill="none" stroke="#39d353" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>

  {"".join(heatmap)}
  {"".join(month_labels)}

  <rect x="{PAD}" y="{lang_y}" width="{SVG_W - PAD * 2}" height="{lang_panel_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{PAD + 18}" y="{lang_y + 28}" font-size="14" font-weight="600" fill="var(--accent)">Most Used Languages <tspan font-size="11" fill="var(--muted)">(top {len(langs)})</tspan></text>

  <g clip-path="url(#barClip)">{"".join(bar_segments)}</g>
  {langs_content}
</svg>'''


def main():
    token = os.environ.get("GITHUB_TOKEN")
    username = (
        os.environ.get("GITHUB_USER")
        or os.environ.get("GITHUB_REPOSITORY_OWNER")
        or "Mr-Catcraft"
    )
    out = os.environ.get("SHOWCASE_OUT") or "assets/github-showcase.svg"

    if not token:
        print("GITHUB_TOKEN is required", file=sys.stderr)
        sys.exit(1)

    user = fetch_github(username, token)
    data = normalize(user)
    svg = render_svg(data)

    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(svg)

    print(f"Generated {out}")


if __name__ == "__main__": main()
