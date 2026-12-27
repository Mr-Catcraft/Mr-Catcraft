import datetime as dt
import html
import json
import os
import sys
import textwrap
import urllib.request
from collections import defaultdict

SVG_W = 780
PAD = 18
MAX_LANGS = 50

ABOUT_TEXT = (
    "I develop backend systems and gameplay extensions for Minecraft. My work is primarily "
    "server-side: plugin architecture, mod compatibility, event handling, and data integrity "
    "under high load. Java is my primary programming language for Spigot, Paper, and Fabric. "
    "I use Python for developing tools, automation, and building backends.\n\n"
    "In addition to Minecraft, I write utility programs, experiment with system-level tools "
    "in Linux, and study rendering and resource processing in Blender."
)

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
    bio
    location
    company
    websiteUrl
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
      commitContributionsByRepository(maxRepositories: 6) {
        repository { name url }
        contributions { totalCount }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        name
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


def cut(value, limit):
    text = str(value or "").strip().replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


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
    weekday_totals = [0] * 7
    for week in weeks:
        for day in week["contributionDays"]:
            day_date = dt.date.fromisoformat(day["date"])
            count = day["contributionCount"]
            all_days.append((day_date, count))
            weekday_totals[day_date.weekday()] += count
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

    contrib_repos = []
    for item in (
        user["contributionsCollection"].get("commitContributionsByRepository") or []
    ):
        repo = item.get("repository") or {}
        count = (item.get("contributions") or {}).get("totalCount", 0)
        if repo.get("name") and count > 0:
            contrib_repos.append({"name": repo["name"], "count": count})
    contrib_repos.sort(key=lambda x: x["count"], reverse=True)
    contrib_repos = contrib_repos[:6]

    first_month = today.replace(day=1)
    months = []
    for offset in range(11, -1, -1):
        y = first_month.year
        m = first_month.month - offset
        while m <= 0:
            m += 12
            y -= 1
        months.append((y, m))

    month_totals = []
    for y, m in months:
        total = sum(c for d, c in all_days if d.year == y and d.month == m)
        month_totals.append(
            {
                "label": dt.date(y, m, 1).strftime("%b"),
                "title": dt.date(y, m, 1).strftime("%b %Y"),
                "count": total,
            }
        )

    peak_day = max(all_days, key=lambda x: x[1]) if all_days else (today, 0)

    iso_weeks = defaultdict(int)
    for day, count in all_days:
        y, w, _ = day.isocalendar()
        iso_weeks[(y, w)] += count

    best_week_key = max(iso_weeks, key=lambda k: iso_weeks[k]) if iso_weeks else None
    if best_week_key:
        year, week_num = best_week_key
        week_start = dt.date.fromisocalendar(year, week_num, 1)
        week_end = week_start + dt.timedelta(days=6)
        best_week_label = (
            f"{week_start.strftime('%b %d')} - {week_end.strftime('%b %d')}"
            f" ({iso_weeks[best_week_key]})"
        )
    else:
        best_week_label = "- (0)"

    best_month = max(month_totals, key=lambda x: x["count"]) if month_totals else {"title": "-", "count": 0}
    total_days = len(all_days) or 1
    active_pct = round(active_days / total_days * 100)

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
        "weekday_totals": weekday_totals,
        "streaks": {
            "current": current_streak,
            "longest": longest,
            "active_days": active_days,
        },
        "langs": langs,
        "contrib_repos": contrib_repos,
        "month_totals": month_totals,
        "records": {
            "peak_day": f"{peak_day[0].strftime('%b %d')} ({peak_day[1]})",
            "best_week": best_week_label,
            "best_month": f"{best_month['title']} ({best_month['count']})",
            "active_days": f"{active_days} / {total_days} ({active_pct}%)",
            "peak_month_count": best_month["count"],
            "peak_month_title": best_month["title"],
        },
    }


def render_svg(data):
    weeks = data["weeks"][-53:]
    weeks_count = len(weeks)
    today = dt.date.today()
    inner_w = SVG_W - PAD * 2

    about_lines = []
    for para in ABOUT_TEXT.split("\n\n"):
        about_lines.extend(textwrap.wrap(para, width=86))
        about_lines.append("")
    if about_lines and about_lines[-1] == "":
        about_lines.pop()

    cursor = 16
    header_h = 50
    header_y = cursor
    cursor += header_h

    about_y = cursor
    about_h = 44 + len(about_lines) * 23 + 14
    cursor += about_h + 12

    stat_y = cursor
    stat_h = 70
    cursor += stat_h + 12

    mid_y = cursor
    mid_h = 200
    cursor += mid_h + 12

    row3_y = cursor
    row3_h = 194
    cursor += row3_h + 12

    creative_y = cursor
    creative_h = 194
    cursor += creative_h + 12

    langs = data["langs"]
    lang_rows = (len(langs) + 3) // 4 if langs else 0
    langs_y = cursor
    langs_h = 78 + max(1, lang_rows) * 25 + 12
    cursor += langs_h + 12

    footer_y = cursor
    svg_h = footer_y + 28

    stat_gap = 8
    stat_w = (inner_w - stat_gap * 5) / 6

    streak_w = 170
    act_x = PAD + streak_w + 10
    act_w = SVG_W - PAD - act_x
    hm_cell = 8.6
    hm_gap = 1.4
    hm_x0 = act_x + 18
    hm_y0 = mid_y + 86
    hm_w = weeks_count * (hm_cell + hm_gap) - hm_gap
    hm_h = 7 * hm_cell + 6 * hm_gap

    chart_y0 = mid_y + 42
    chart_h = 30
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

    latest_active = None
    for col, week in enumerate(weeks):
        for day in week["contributionDays"]:
            if day["contributionCount"] > 0 and day["date"] <= today.isoformat():
                latest_active = (col, day["weekday"])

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
            delay = ((col + wd) % 20) * 0.03
            cls = "hm-cell"
            if latest_active and (col, wd) == latest_active:
                cls += " latest-cell"
            heatmap.append(
                f'<rect class="{cls}" style="animation-delay:{delay:.2f}s" '
                f'x="{x:.1f}" y="{y:.1f}" width="{hm_cell}" height="{hm_cell}" rx="1.8" '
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
                    f'<text x="{hm_x0 + col * (hm_cell + hm_gap):.1f}" y="{hm_y0 + hm_h + 17:.1f}" '
                    f'font-size="11.5" fill="var(--muted)">{label}</text>'
                )
            last_month = month

    wd_w = 356
    weekday_totals = data["weekday_totals"]
    total_wd = sum(weekday_totals) or 1
    max_wd = max(weekday_totals) or 1
    wd_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    wd_rows = []
    bar_track_x = PAD + 96
    bar_track_w = 184
    for i, total in enumerate(weekday_totals):
        y = row3_y + 54 + i * 20
        ratio = total / max_wd if max_wd else 0
        share = total / total_wd * 100
        bw = max(6, ratio * bar_track_w) if total > 0 else 6
        wd_rows.append(
            f'<text x="{PAD + 16}" y="{y + 4}" font-size="13" fill="var(--text)">{wd_names[i]}</text>'
            f'<rect x="{bar_track_x}" y="{y - 5}" width="{bar_track_w}" height="10" rx="5" fill="var(--empty)"/>'
            f'<rect class="h-bar" style="animation-delay:{i * 0.06:.2f}s" x="{bar_track_x}" y="{y - 5}" '
            f'width="{bw:.1f}" height="10" rx="5" fill="var(--green)" opacity="{0.55 + 0.45 * ratio:.2f}"/>'
            f'<text x="{PAD + wd_w - 52}" y="{y + 4}" font-size="13" font-weight="700" fill="var(--text)" text-anchor="end">{total}</text>'
            f'<text x="{PAD + wd_w - 16}" y="{y + 4}" font-size="12" fill="var(--muted)" text-anchor="end">{share:.0f}%</text>'
        )

    cr_x = PAD + wd_w + 10
    cr_w = SVG_W - PAD - cr_x
    contrib_repos = data["contrib_repos"]
    max_cr = max((r["count"] for r in contrib_repos), default=1) or 1
    cr_rows = []
    if contrib_repos:
        for i, repo in enumerate(contrib_repos):
            y = row3_y + 54 + i * 22
            track_x = cr_x + 134
            track_w = cr_w - 134 - 44
            bw = max(8, (repo["count"] / max_cr) * track_w)
            cr_rows.append(
                f'<text x="{cr_x + 16}" y="{y + 4}" font-size="13" fill="var(--text)">{esc(cut(repo["name"], 17))}</text>'
                f'<rect x="{track_x}" y="{y - 5}" width="{track_w}" height="10" rx="5" fill="var(--empty)"/>'
                f'<rect class="h-bar" style="animation-delay:{i * 0.06:.2f}s" x="{track_x}" y="{y - 5}" '
                f'width="{bw:.1f}" height="10" rx="5" fill="var(--accent)" opacity="0.85"/>'
                f'<text x="{cr_x + cr_w - 16}" y="{y + 4}" font-size="13" font-weight="700" fill="var(--muted)" text-anchor="end">{repo["count"]}</text>'
            )
    else:
        cr_rows.append(
            f'<text x="{cr_x + 16}" y="{row3_y + 64}" font-size="13" fill="var(--muted)">No repository contributions yet</text>'
        )

    month_totals = data["month_totals"]
    max_month = max((m["count"] for m in month_totals), default=1) or 1
    left_w = 376
    m_x0 = PAD + 17
    m_base_y = creative_y + 148
    m_max_h = 74
    m_step = 29
    m_bar_w = 18
    m_bars = []
    for i, m in enumerate(month_totals):
        h = max(4, (m["count"] / max_month) * m_max_h) if m["count"] > 0 else 4
        x = m_x0 + i * m_step
        y = m_base_y - h
        is_peak = m["count"] == max_month and m["count"] > 0
        fill = "var(--green)" if is_peak else "var(--accent)"
        m_bars.append(
            f'<rect class="m-bar" style="animation-delay:{i * 0.05:.2f}s" x="{x:.1f}" y="{y:.1f}" '
            f'width="{m_bar_w}" height="{h:.1f}" rx="4" fill="{fill}" opacity="{0.92 if is_peak else 0.55 + 0.35 * (m["count"] / max_month):.2f}">'
            f'<title>{m["title"]}: {m["count"]}</title></rect>'
            f'<text x="{x + m_bar_w / 2:.1f}" y="{m_base_y + 18}" font-size="11.5" fill="var(--muted)" text-anchor="middle">{m["label"]}</text>'
        )

    right_x = PAD + left_w + 10
    right_w = SVG_W - PAD - right_x
    rec_x0 = right_x + 16
    rec_w = right_w - 32
    gap = 10
    cw = (rec_w - gap) / 2
    recs = data["records"]
    rec_cards = [
        ("PEAK DAY", recs["peak_day"], "var(--green)"),
        ("BEST WEEK", recs["best_week"], "var(--accent)"),
        ("PEAK MONTH", recs["best_month"], "var(--gold)"),
        ("ACTIVE DAYS", recs["active_days"], "var(--orange)"),
    ]
    rec_svg = []
    for idx, (label, value, color) in enumerate(rec_cards):
        col = idx % 2
        row = idx // 2
        x = rec_x0 + col * (cw + gap)
        y = creative_y + 48 + row * 68
        rec_svg.append(
            f'<rect x="{x:.1f}" y="{y}" width="{cw:.1f}" height="56" rx="10" fill="var(--card)" stroke="var(--border)"/>'
            f'<text x="{x + 12:.1f}" y="{y + 18}" font-size="10.5" fill="var(--muted)" letter-spacing="0.7">{label}</text>'
            f'<text x="{x + 12:.1f}" y="{y + 42}" font-size="13.5" font-weight="700" fill="{color}">{esc(value)}</text>'
        )

    bar_x = PAD + 18
    bar_y = langs_y + 42
    bar_w = inner_w - 36
    bar_h = 15

    bar_segments = []
    cx = bar_x
    for lang in langs:
        width = bar_w * (lang["percent"] / 100.0)
        if width > 0:
            bar_segments.append(
                f'<rect x="{cx:.2f}" y="{bar_y}" width="{width:.2f}" height="{bar_h}" fill="{lang["color"]}"/>'
            )
        cx += width

    col_w = bar_w / 4.0
    grid_y0 = langs_y + 84
    lang_items = []
    for idx, lang in enumerate(langs):
        col = idx % 4
        row = idx // 4
        x = bar_x + col * col_w
        y = grid_y0 + row * 25
        name = esc(cut(lang["name"], 15))
        pct = f'{lang["percent"]:.2f}%' if lang["percent"] >= 0.01 else "<0.01%"
        lang_items.append(
            f'<circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{lang["color"]}"/>'
            f'<text x="{x + 16}" y="{y}" font-size="14" fill="var(--text)">{name}</text>'
            f'<text x="{x + col_w - 12}" y="{y}" font-size="13.5" fill="var(--muted)" text-anchor="end">{pct}</text>'
        )

    def stat_card(idx, label, value, color_var):
        x = PAD + idx * (stat_w + stat_gap)
        return (
            f'<rect x="{x:.1f}" y="{stat_y}" width="{stat_w:.1f}" height="{stat_h}" rx="10" '
            f'fill="var(--panel)" stroke="var(--border)"/>'
            f'<rect x="{x + 10:.1f}" y="{stat_y + 12}" width="26" height="2.5" rx="1.2" fill="{color_var}"/>'
            f'<text x="{x + 10:.1f}" y="{stat_y + 31}" font-size="11.5" fill="var(--muted)">{esc(label)}</text>'
            f'<text x="{x + 10:.1f}" y="{stat_y + 57}" font-size="22" font-weight="800" fill="{color_var}">{esc(value)}</text>'
        )

    cards = "".join([
        stat_card(0, "Contributions", data["contributions"], "var(--green)"),
        stat_card(1, "Commits", data["commits"], "var(--accent)"),
        stat_card(2, "Total Stars", data["stars"], "var(--gold)"),
        stat_card(3, "Public Repos", data["repos"], "var(--orange)"),
        stat_card(4, "Pull Requests", data["prs"], "var(--text)"),
        stat_card(5, "Issues", data["issues"], "var(--text)"),
    ])

    about_svg_lines = []
    for i, line in enumerate(about_lines):
        if line == "":
            continue
        y = about_y + 52 + i * 23
        about_svg_lines.append(
            f'<text x="{PAD + 26}" y="{y}" font-size="14" fill="var(--text)">{esc(line)}</text>'
        )

    lang_content = (
        "".join(lang_items)
        if langs
        else f'<text x="{bar_x}" y="{langs_y + 88}" font-size="14" fill="var(--muted)">No public language data</text>'
    )

    shimmer_from = bar_x - 150
    shimmer_to = bar_x + bar_w

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{SVG_W}" height="{svg_h}" viewBox="0 0 {SVG_W} {svg_h}" fill="none" role="img" aria-label="GitHub Showcase for {esc(data["login"])}">
  <defs>
    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#39d353" stop-opacity="0.40"/>
      <stop offset="100%" stop-color="#39d353" stop-opacity="0.02"/>
    </linearGradient>
    <linearGradient id="shimmerGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="orbGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#58a6ff" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#58a6ff" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="barClip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="7.5"/></clipPath>
    <style>
      :root {{
        --text: #e6edf3;
        --muted: #8b949e;
        --accent: #58a6ff;
        --green: #39d353;
        --orange: #f0883e;
        --gold: #e3b341;
        --border: #30363d;
        --panel: rgba(13,17,23,0.62);
        --card: rgba(22,27,34,0.72);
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
          --panel: rgba(246,248,250,0.82);
          --card: rgba(255,255,255,0.86);
          --empty: #ebedf0;
        }}
      }}
      text {{
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif;
      }}
      @keyframes floatOrb {{
        0%, 100% {{ transform: translate(0, 0); }}
        50% {{ transform: translate(16px, -10px); }}
      }}
      @keyframes drawLine {{
        0% {{ stroke-dashoffset: 1400; }}
        100% {{ stroke-dashoffset: 0; }}
      }}
      @keyframes pulseCell {{
        0%, 100% {{ opacity: 0.55; }}
        50% {{ opacity: 1; }}
      }}
      @keyframes fadeCell {{
        0% {{ opacity: 0; }}
        100% {{ opacity: 1; }}
      }}
      @keyframes growBar {{
        0% {{ transform: scaleX(0.05); opacity: 0.2; }}
        100% {{ transform: scaleX(1); opacity: 1; }}
      }}
      @keyframes growUp {{
        0% {{ transform: scaleY(0.08); opacity: 0.2; }}
        100% {{ transform: scaleY(1); opacity: 1; }}
      }}
      .orb {{ animation: floatOrb 16s ease-in-out infinite; }}
      .area-line {{ stroke-dasharray: 1400; animation: drawLine 1.8s cubic-bezier(.22,1,.36,1) forwards; }}
      .hm-cell {{ animation: fadeCell 0.8s ease-out both; }}
      .latest-cell {{ animation: pulseCell 2.4s ease-in-out infinite; }}
      .h-bar {{ transform-box: fill-box; transform-origin: left center; animation: growBar 1s cubic-bezier(.22,1,.36,1) both; }}
      .m-bar {{ transform-box: fill-box; transform-origin: bottom center; animation: growUp 1s cubic-bezier(.22,1,.36,1) both; }}
      @media (prefers-reduced-motion: reduce) {{
        .orb, .area-line, .hm-cell, .latest-cell, .h-bar, .m-bar {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <circle class="orb" cx="{SVG_W - 110}" cy="80" r="140" fill="url(#orbGrad)"/>
  <circle class="orb" style="animation-delay:-7s" cx="120" cy="{svg_h - 90}" r="160" fill="url(#orbGrad)"/>

  <text x="{PAD}" y="{header_y + 32}" font-size="26" font-weight="800" fill="var(--accent)">{esc(data["name"])} <tspan font-size="16" font-weight="400" fill="var(--muted)">@{esc(data["login"])}</tspan></text>
  <text x="{SVG_W - PAD}" y="{header_y + 19}" font-size="13" fill="var(--text)" text-anchor="end">{data["followers"]} followers   {data["following"]} following</text>
  <text x="{SVG_W - PAD}" y="{header_y + 38}" font-size="12.5" fill="var(--muted)" text-anchor="end">Joined GitHub {data["years"]} year{"s" if data["years"] != 1 else ""} ago</text>

  <rect x="{PAD}" y="{about_y}" width="{inner_w}" height="{about_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <rect x="{PAD + 14}" y="{about_y + 16}" width="3.5" height="{about_h - 32}" rx="1.8" fill="var(--accent)"/>
  <text x="{PAD + 26}" y="{about_y + 28}" font-size="13" font-weight="700" fill="var(--muted)" letter-spacing="1.2">ABOUT</text>
  {"".join(about_svg_lines)}

  {cards}

  <rect x="{PAD}" y="{mid_y}" width="{streak_w}" height="{mid_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{PAD + 16}" y="{mid_y + 26}" font-size="13" font-weight="700" fill="var(--muted)" letter-spacing="1.2">STREAKS</text>
  <rect x="{PAD + 16}" y="{mid_y + 42}" width="3.5" height="46" rx="1.8" fill="var(--orange)"/>
  <text x="{PAD + 28}" y="{mid_y + 56}" font-size="12.5" fill="var(--muted)">Current streak</text>
  <text x="{PAD + 28}" y="{mid_y + 84}" font-size="24" font-weight="800" fill="var(--orange)">{data["streaks"]["current"]} <tspan font-size="14" font-weight="500" fill="var(--muted)">days</tspan></text>
  <rect x="{PAD + 16}" y="{mid_y + 98}" width="3.5" height="46" rx="1.8" fill="var(--gold)"/>
  <text x="{PAD + 28}" y="{mid_y + 112}" font-size="12.5" fill="var(--muted)">Longest streak</text>
  <text x="{PAD + 28}" y="{mid_y + 140}" font-size="24" font-weight="800" fill="var(--gold)">{data["streaks"]["longest"]} <tspan font-size="14" font-weight="500" fill="var(--muted)">days</tspan></text>
  <text x="{PAD + 16}" y="{mid_y + 180}" font-size="13" fill="var(--muted)">Active days: <tspan font-weight="700" fill="var(--text)">{data["streaks"]["active_days"]}</tspan></text>

  <rect x="{act_x}" y="{mid_y}" width="{act_w}" height="{mid_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{hm_x0}" y="{mid_y + 26}" font-size="13" font-weight="700" fill="var(--muted)" letter-spacing="1.2">ACTIVITY (LAST YEAR)</text>
  <text x="{act_x + act_w - 18}" y="{mid_y + 26}" font-size="13" font-weight="700" fill="var(--green)" text-anchor="end">{data["contributions"]} contributions</text>
  <polygon points="{area_points}" fill="url(#areaGrad)"/>
  <polyline class="area-line" points="{line_points}" fill="none" stroke="#39d353" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>
  {"".join(heatmap)}
  {"".join(month_labels)}

  <rect x="{PAD}" y="{row3_y}" width="{wd_w}" height="{row3_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{PAD + 16}" y="{row3_y + 28}" font-size="13" font-weight="700" fill="var(--muted)" letter-spacing="1.2">WEEKDAY RHYTHM</text>
  {"".join(wd_rows)}

  <rect x="{cr_x}" y="{row3_y}" width="{cr_w}" height="{row3_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{cr_x + 16}" y="{row3_y + 28}" font-size="13" font-weight="700" fill="var(--muted)" letter-spacing="1.2">TOP CONTRIBUTION REPOS</text>
  {"".join(cr_rows)}

  <rect x="{PAD}" y="{creative_y}" width="{left_w}" height="{creative_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{PAD + 17}" y="{creative_y + 28}" font-size="13" font-weight="700" fill="var(--muted)" letter-spacing="1.2">MONTHLY MOMENTUM</text>
  <text x="{PAD + left_w - 16}" y="{creative_y + 28}" font-size="12" font-weight="600" fill="var(--green)" text-anchor="end">Peak {esc(data["records"]["peak_month_title"])}</text>
  {"".join(m_bars)}

  <rect x="{right_x}" y="{creative_y}" width="{right_w}" height="{creative_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{rec_x0}" y="{creative_y + 28}" font-size="13" font-weight="700" fill="var(--accent)" letter-spacing="1.2">HIGHLIGHTS &amp; DOMAIN FOCUS</text>
  {"".join(rec_svg)}

  <rect x="{PAD}" y="{langs_y}" width="{inner_w}" height="{langs_h}" rx="12" fill="var(--panel)" stroke="var(--border)"/>
  <text x="{bar_x}" y="{langs_y + 30}" font-size="15" font-weight="700" fill="var(--accent)">Most Used Languages <tspan font-size="12.5" font-weight="500" fill="var(--muted)">top {len(langs)}</tspan></text>
  <g clip-path="url(#barClip)">
    {"".join(bar_segments)}
    <rect x="{shimmer_from}" y="{bar_y}" width="150" height="{bar_h}" fill="url(#shimmerGrad)">
      <animate attributeName="x" from="{shimmer_from}" to="{shimmer_to}" dur="3.2s" repeatCount="indefinite"/>
    </rect>
  </g>
  {lang_content}

  <text x="{SVG_W - PAD}" y="{footer_y + 14}" font-size="12" fill="var(--muted)" text-anchor="end">Updated {today.isoformat()}</text>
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
