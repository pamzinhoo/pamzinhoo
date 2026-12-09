"""Generate self-hosted GitHub stats SVGs for the profile README.

Runs in GitHub Actions with the default GITHUB_TOKEN (read-only public data),
so the profile does not depend on third-party stats services that rate-limit
or go down. Standard library only.

Outputs:
    assets/stats.svg     totals, streaks and top languages
    assets/activity.svg  contributions over the last 60 days
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import date, timedelta
from html import escape
from pathlib import Path

USER = os.environ.get("GH_USER", "pamzinhoo")
TOKEN = os.environ.get("GITHUB_TOKEN")
OUT = Path(__file__).resolve().parent.parent / "assets"

BG = "#0d1117"
BORDER = "#30363d"
TEXT = "#f0f6fc"
MUTED = "#8b949e"
ACCENT = "#7c72ff"
FONT = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace'

QUERY = """
query($login: String!) {
  user(login: $login) {
    createdAt
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""


def fetch() -> dict:
    if not TOKEN:
        sys.exit("GITHUB_TOKEN is not set")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": USER}}).encode(),
        headers={
            "Authorization": f"bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": f"{USER}-profile-stats",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        sys.exit(f"GraphQL error: {payload['errors']}")
    return payload["data"]["user"]


def streaks(days: list[tuple[date, int]]) -> tuple[int, int]:
    """Return (current, longest). Today with zero does not break the streak."""
    longest = run = 0
    for _, count in days:
        run = run + 1 if count > 0 else 0
        longest = max(longest, run)

    current = 0
    rev = list(reversed(days))
    if rev and rev[0][1] == 0:
        rev = rev[1:]
    for _, count in rev:
        if count == 0:
            break
        current += 1
    return current, longest


def top_languages(repos: list[dict], limit: int = 5) -> list[tuple[str, str, float]]:
    sizes: dict[str, int] = {}
    colors: dict[str, str] = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            sizes[name] = sizes.get(name, 0) + edge["size"]
            colors[name] = edge["node"]["color"] or MUTED
    total = sum(sizes.values()) or 1
    ranked = sorted(sizes.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return [(name, colors[name], size / total) for name, size in ranked]


def card(width: int, height: int, body: str, label: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label)}">'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" '
        f'fill="{BG}" stroke="{BORDER}"/>'
        f'<g font-family="{FONT}">{body}</g></svg>\n'
    )


def stats_svg(total: int, current: int, longest: int, repos: int, stars: int,
              langs: list[tuple[str, str, float]]) -> str:
    w, h = 820, 230
    parts = [
        f'<text x="28" y="40" fill="{MUTED}" font-size="13" letter-spacing="2">'
        f'GITHUB · ÚLTIMOS 12 MESES</text>'
    ]
    metrics = [
        (f"{total}", "contribuições"),
        (f"{current}d", "streak atual"),
        (f"{longest}d", "maior streak"),
        (f"{repos}", "repos públicos"),
    ]
    for i, (value, label) in enumerate(metrics):
        x = 28 + i * 105
        parts.append(f'<text x="{x}" y="92" fill="{TEXT}" font-size="30" font-weight="700">'
                     f'{escape(value)}</text>')
        parts.append(f'<text x="{x}" y="116" fill="{MUTED}" font-size="12">{escape(label)}</text>')

    parts.append(f'<line x1="460" y1="30" x2="460" y2="200" stroke="{BORDER}"/>')
    parts.append(f'<text x="488" y="40" fill="{MUTED}" font-size="13" letter-spacing="2">'
                 f'LINGUAGENS</text>')

    # stacked bar
    x, bar_w = 488, 304
    for name, color, share in langs:
        seg = max(share * bar_w, 2)
        parts.append(f'<rect x="{x:.1f}" y="58" width="{seg:.1f}" height="8" fill="{color}"/>')
        x += seg
    for i, (name, color, share) in enumerate(langs):
        y = 92 + i * 22
        parts.append(f'<circle cx="494" cy="{y - 4}" r="5" fill="{color}"/>')
        parts.append(f'<text x="508" y="{y}" fill="{TEXT}" font-size="13">{escape(name)}</text>')
        parts.append(f'<text x="792" y="{y}" fill="{MUTED}" font-size="13" text-anchor="end">'
                     f'{share * 100:.1f}%</text>')

    # streak hint row
    parts.append(f'<text x="28" y="170" fill="{MUTED}" font-size="12">'
                 f'★ {stars} estrelas nos repositórios públicos</text>')
    parts.append(f'<text x="28" y="196" fill="{BORDER}" font-size="11">'
                 f'atualizado em {date.today().isoformat()}</text>')
    return card(w, h, "".join(parts), f"Estatísticas do GitHub de {USER}")


def activity_svg(days: list[tuple[date, int]]) -> str:
    w, h = 820, 220
    left, right, top, bottom = 48, 24, 52, 40
    pw, ph = w - left - right, h - top - bottom
    recent = days[-60:]
    peak = max((c for _, c in recent), default=0) or 1
    step = pw / max(len(recent) - 1, 1)

    pts = [(left + i * step, top + ph - (c / peak) * ph) for i, (_, c) in enumerate(recent)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{left},{top + ph} {line} {left + pw},{top + ph}"

    parts = [
        '<defs><linearGradient id="a" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{ACCENT}" stop-opacity=".35"/>'
        f'<stop offset="1" stop-color="{ACCENT}" stop-opacity="0"/></linearGradient></defs>',
        f'<text x="28" y="34" fill="{MUTED}" font-size="13" letter-spacing="2">'
        f'ATIVIDADE · ÚLTIMOS 60 DIAS</text>',
    ]
    for frac in (0, 0.5, 1):
        y = top + ph - frac * ph
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + pw}" y2="{y:.1f}" '
                     f'stroke="{BORDER}" stroke-dasharray="3 5"/>')
        parts.append(f'<text x="{left - 10}" y="{y + 4:.1f}" fill="{MUTED}" font-size="11" '
                     f'text-anchor="end">{round(peak * frac)}</text>')
    parts.append(f'<polygon points="{area}" fill="url(#a)"/>')
    parts.append(f'<polyline points="{line}" fill="none" stroke="{ACCENT}" stroke-width="2" '
                 f'stroke-linejoin="round" stroke-linecap="round"/>')
    if recent:
        for idx in (0, len(recent) // 2, len(recent) - 1):
            x = left + idx * step
            label = recent[idx][0].strftime("%d/%m")
            parts.append(f'<text x="{x:.1f}" y="{h - 14}" fill="{MUTED}" font-size="11" '
                         f'text-anchor="middle">{label}</text>')
    return card(w, h, "".join(parts), f"Gráfico de contribuições de {USER}")


def main() -> None:
    user = fetch()
    cal = user["contributionsCollection"]["contributionCalendar"]
    days = [
        (date.fromisoformat(d["date"]), d["contributionCount"])
        for week in cal["weeks"]
        for d in week["contributionDays"]
        if date.fromisoformat(d["date"]) <= date.today() + timedelta(days=1)
    ]
    repos = user["repositories"]["nodes"]
    current, longest = streaks(days)
    stars = sum(r["stargazerCount"] for r in repos)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "stats.svg").write_text(
        stats_svg(cal["totalContributions"], current, longest,
                  user["repositories"]["totalCount"], stars, top_languages(repos)),
        encoding="utf-8",
    )
    (OUT / "activity.svg").write_text(activity_svg(days), encoding="utf-8")
    print(f"ok: {cal['totalContributions']} contributions, streak {current}/{longest}")


if __name__ == "__main__":
    main()
