#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Keep the Gitee profile (fanyue-z/fanyue-z) in step with Beijing season/time.

Runs hourly from GitHub Actions (cloud, no local computer required). The
workflow clones the Gitee repository, passes its path and the Gitee token via
environment variables, and this script regenerates the four Gitee-only
contribution snake cards, rewrites README.md for the current season/time slot,
commits changed files and pushes back to Gitee.

No third-party packages are required.
"""
from __future__ import annotations

import html
import os
import random
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE = Path(__file__).resolve().parent
REPO_DIR = Path(os.environ.get("GITEE_REPO_DIR", str(BASE / "gitee-repo")))
LOG_FILE = Path(os.environ.get("GITEE_LOG_FILE", str(BASE / "gitee-sync.log")))
TOKEN_FILE = Path(os.environ.get("GITEE_TOKEN_FILE", r"D:\Software\00_Backup\01_Tokens\gitee-token.txt"))
OWNER = "fanyue-z"
REPO = "fanyue-z"
BRANCH = "master"
PROFILE_URL = f"https://gitee.com/{OWNER}"
RAW_BASE = f"https://gitee.com/{OWNER}/{REPO}/raw/{BRANCH}"
CST = timezone(timedelta(hours=8))
COMMIT_NAME = "Fanyue"
# Deliberately not an email confirmed on Gitee: the hourly sync commit must not
# count as a contribution (otherwise every commit would change the count, which
# would trigger another commit next hour).
COMMIT_EMAIL = "gitee-profile-sync@localhost"
GIT_ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0")
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)


def log(message: str) -> None:
    stamp = datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] {message}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


SEASONS = {
    "spring": {
        "name": "春信", "en": "SPRING", "char": "春",
        "bg": ("#fdf7f0", "#f8e5dc", "#ecc8cf"),
        "accent": "#d25472", "ink": "#281a2c", "seal": ("#e75a5d", "#c53b47"),
        "specks": ["#6d4c5e", "#9a7185", "#ffffff", "#c9a4b6", "#4f3747"],
    },
    "summer": {
        "name": "夏雨", "en": "SUMMER", "char": "夏",
        "bg": ("#f7f8ed", "#e4f0e3", "#aacdca"),
        "accent": "#2e8f85", "ink": "#0f2c30", "seal": ("#e65b40", "#c44328"),
        "specks": ["#2e5956", "#5a8079", "#ffffff", "#a7c7be", "#214441"],
    },
    "autumn": {
        "name": "秋声", "en": "AUTUMN", "char": "秋",
        "bg": ("#fbf3e4", "#f5e1c7", "#e3bc99"),
        "accent": "#b84a2b", "ink": "#321d18", "seal": ("#d95033", "#b2331e"),
        "specks": ["#6d4530", "#a07658", "#fff8ec", "#cba37c", "#4d2a1d"],
    },
    "winter": {
        "name": "冬雪", "en": "WINTER", "char": "冬",
        "bg": ("#f2f7fa", "#dfeaf2", "#bcd4e4"),
        "accent": "#d25137", "ink": "#182534", "seal": ("#e55b40", "#c13b25"),
        "specks": ["#43586d", "#698097", "#ffffff", "#9bb1c4", "#2d4358"],
    },
}
SLOT_LABELS = {"dawn": "清晨", "forenoon": "上午", "noon": "午间", "afternoon": "午后", "evening": "夜晚", "late": "凌晨"}


def rgb(hex_color: str):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def blend(c1: str, c2: str, t: float) -> str:
    a, b = rgb(c1), rgb(c2)
    return "#" + "".join(f"{round(a[i] + (b[i] - a[i]) * t):02x}" for i in range(3))


def season_for(d: date) -> str:
    return {3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer",
            9: "autumn", 10: "autumn", 11: "autumn"}.get(d.month, "winter")


def slot_for(hour: int) -> str:
    if 5 <= hour < 9:
        return "dawn"
    if 9 <= hour < 12:
        return "forenoon"
    if 12 <= hour < 14:
        return "noon"
    if 14 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 23:
        return "evening"
    return "late"


def run(args, cwd=None, check=True, env=None):
    result = subprocess.run(
        args, cwd=str(cwd or REPO_DIR), capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=env or GIT_ENV,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[-900:]
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(args[:4])} :: {detail}")
    return result


def fetch_html() -> str:
    req = Request(PROFILE_URL, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 Edge/131.0",
        "Accept-Language": "zh-CN,zh;q=0.9",
    })
    with urlopen(req, timeout=40) as resp:
        return resp.read().decode("utf-8", "replace")


def parse_contributions(page: str):
    """Return sorted [(date, count), ...] from Gitee's public contribution grid."""
    matches = re.findall(r"data-content='(\d+)个贡献：[^']*'\s+date='(\d{8})'", page)
    if len(matches) < 300:
        matches = re.findall(r"data-content='(\d+)[^']*'\s+date='(\d{8})'", page)
    rows = []
    seen = set()
    for count, day in matches:
        d = datetime.strptime(day, "%Y%m%d").date()
        if d in seen:
            continue
        seen.add(d)
        rows.append((d, int(count)))
    rows.sort()
    if len(rows) < 300:
        raise RuntimeError(f"Gitee contribution data not found (only {len(rows)} points)")
    return rows


def build_snake_svg(season: str, data) -> str:
    t = SEASONS[season]
    accent, ink = t["accent"], t["ink"]
    bg0, bg1, bg2 = t["bg"]
    by_date = dict(data)
    min_d, max_d = data[0][0], data[-1][0]
    first_monday = min_d - timedelta(days=min_d.weekday())
    last_monday = max_d - timedelta(days=max_d.weekday())
    ncols = ((last_monday - first_monday).days // 7) + 1
    cell, gap = 15.0, 4.0
    pitch = cell + gap
    x0 = round((1200 - (ncols * pitch - gap)) / 2, 1)
    y0 = 86.0
    total = sum(v for _, v in data)

    rng = random.Random(20261220 + sum(ord(ch) for ch in season))
    grains = []
    for _ in range(52):
        gx, gy = rng.uniform(6, 1194), rng.uniform(6, 244)
        gr = rng.uniform(0.45, 1.3)
        col = rng.choice(t["specks"])
        op = rng.uniform(0.10, 0.27)
        grains.append(f'<circle cx="{gx:.1f}" cy="{gy:.1f}" r="{gr:.1f}" fill="{col}" opacity="{op:.2f}"/>')
    for _ in range(12):
        gx, gy = rng.uniform(8, 1170), rng.uniform(8, 242)
        gl = rng.uniform(7, 24)
        grains.append(f'<path d="M {gx:.1f} {gy:.1f} q {gl/2:.1f} {rng.uniform(-2,2):.1f} {gl:.1f} 0" fill="none" '
                      f'stroke="{rng.choice(t["specks"])}" stroke-opacity="{rng.uniform(0.10,0.2):.2f}" stroke-width="0.8" stroke-linecap="round"/>')

    cells = []
    for col in range(ncols):
        for row in range(7):
            d = first_monday + timedelta(days=col * 7 + row)
            if d < min_d or d > max_d:
                continue
            n = by_date.get(d, 0)
            cx = x0 + col * pitch
            cy = y0 + row * pitch
            if n <= 0:
                cells.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell}" height="{cell}" rx="4.2" fill="#ffffff" fill-opacity="0.42" stroke="{accent}" stroke-opacity="0.24" stroke-width="1"/>')
            else:
                level = 0.30 if n == 1 else 0.48 if n == 2 else 0.66 if n <= 4 else 0.82 if n <= 7 else 0.98
                fill = blend(bg1, accent, level)
                cells.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell}" height="{cell}" rx="4.2" fill="{fill}" stroke="#ffffff" stroke-opacity="0.36" stroke-width="1"/>')

    points = []
    for col in range(ncols):
        for row in (range(7) if col % 2 == 0 else range(6, -1, -1)):
            points.append((x0 + col * pitch + cell / 2, y0 + row * pitch + cell / 2))
    path = "M " + " L ".join(f"{px:.1f} {py:.1f}" for px, py in points)
    path_len = sum(((points[i + 1][0] - points[i][0]) ** 2 + (points[i + 1][1] - points[i][1]) ** 2) ** 0.5
                   for i in range(len(points) - 1))
    body = 240.0
    seal0, seal1 = t["seal"]
    s_en, s_name, s_char = t["en"], t["name"], t["char"]
    css = f"""
    .trail{{fill:none;stroke:{ink};stroke-opacity:.92;stroke-width:9.5;stroke-linecap:round;stroke-linejoin:round;
      stroke-dasharray:{body:.1f} {path_len:.1f};animation:snakeMove 34s linear infinite;}}
    .trail-glow{{fill:none;stroke:{accent};stroke-opacity:.30;stroke-width:16;stroke-linecap:round;stroke-linejoin:round;
      stroke-dasharray:{body:.1f} {path_len:.1f};animation:snakeMove 34s linear infinite;}}
    @keyframes snakeMove{{to{{stroke-dashoffset:-{(path_len + body):.1f};}}}}
    @media (prefers-reduced-motion: reduce){{
      .trail,.trail-glow{{animation:none;stroke-dashoffset:-{(path_len * 0.54):.1f};}}
    }}
    """.strip()

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 250" width="1200" height="250" role="img" aria-labelledby="title desc">
  <title id="title">Gitee 足迹 · {s_name} — 近一年 {total} 次贡献</title>
  <desc id="desc">Gitee 贡献年历：{s_name}纸色为底，{total} 次贡献点亮格子；一条墨色小蛇沿年历缓缓游过。</desc>
  <defs>
    <linearGradient id="paper" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{bg0}"/><stop offset="0.56" stop-color="{bg1}"/><stop offset="1" stop-color="{bg2}"/>
    </linearGradient>
    <radialGradient id="wash" cx="86%" cy="12%" r="65%">
      <stop offset="0" stop-color="{accent}" stop-opacity="0.16"/><stop offset="0.62" stop-color="{accent}" stop-opacity="0.04"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="sealGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{seal0}"/><stop offset="1" stop-color="{seal1}"/>
    </linearGradient>
    <clipPath id="frame"><rect x="1" y="1" width="1198" height="248" rx="24"/></clipPath>
    <filter id="sealShadow" x="-80%" y="-80%" width="260%" height="260%">
      <feDropShadow dx="0" dy="2.4" stdDeviation="2.2" flood-color="#3a1f18" flood-opacity="0.26"/>
    </filter>
  </defs>
  <g clip-path="url(#frame)">
    <rect width="1200" height="250" fill="url(#paper)"/>
    <rect width="1200" height="250" fill="url(#wash)"/>
    <g>{"".join(grains)}</g>
  </g>
  <rect x="1" y="1" width="1198" height="248" rx="24" fill="none" stroke="{accent}" stroke-opacity="0.28" stroke-width="1.4"/>
  <g transform="translate(36 25) rotate(-4 19 19)">
    <rect x="0" y="0" width="38" height="38" rx="6.2" fill="url(#sealGrad)" filter="url(#sealShadow)"/>
    <rect x="3" y="3" width="32" height="32" rx="3.4" fill="none" stroke="#fff3e3" stroke-opacity="0.62" stroke-width="1"/>
    <text x="19" y="27.2" text-anchor="middle" font-family="STXingkai, KaiTi, STKaiti, Kaiti SC, serif" font-size="22" fill="#fff3e2">{s_char}</text>
  </g>
  <text x="88" y="52" font-family="STKaiti, KaiTi, STKaiti, Kaiti SC, Songti SC, serif" font-size="25" font-weight="600" letter-spacing="1.5" fill="{ink}" fill-opacity="0.92">Gitee 足迹 · {s_name}</text>
  <text x="90" y="68" font-family="Segoe UI, Arial, sans-serif" font-size="8.8" letter-spacing="2.8" fill="{ink}" fill-opacity="0.48">GITEE · {s_en}</text>
  <text x="1164" y="49" text-anchor="end" font-family="Segoe UI, Microsoft YaHei, sans-serif" font-size="14" letter-spacing="1.2" fill="{ink}" fill-opacity="0.62">近一年 {total} 次贡献</text>
  <g>{"".join(cells)}</g>
  <path d="{path}" class="trail-glow"/>
  <path d="{path}" class="trail"/>
  <style>{css}</style>
</svg>
'''


def build_readme(season: str, slot: str, total: int) -> str:
    t = SEASONS[season]
    s = season
    return f'''<div align="center">
  <img src="{RAW_BASE}/assets/cover/{s}.svg" alt="FANYUE ZENG · 翻阅的ID — {t["name"]}" width="100%" />
</div>

<br/>

<p align="center">
  <img src="{RAW_BASE}/assets/greeting/greeting-{s}-{slot}.svg" alt="时语签 · {t["name"]} · {SLOT_LABELS[slot]}" width="100%" />
</p>

<p align="center">
  <img src="{RAW_BASE}/assets/parts/almanac-{s}.svg" alt="四时行签 · 春夏秋冬 · {t["name"]}" width="100%" />
</p>

<p align="center">
  <img src="{RAW_BASE}/assets/snakes/{s}.svg" alt="Gitee 足迹 · {t["name"]} — 近一年 {total} 次贡献" width="100%" />
</p>

<p align="center">
  <img src="{RAW_BASE}/assets/parts/colophon-{s}.svg" alt="落款 · {t["name"]}" width="100%" />
</p>
<!-- 此页的四季题签、时语签、Gitee 贡献蛇与落款由 GitHub Actions 按北京时间自动同步。 -->
'''


def ensure_repo() -> None:
    if not (REPO_DIR / ".git").exists():
        raise RuntimeError(f"missing git workspace: {REPO_DIR}")
    for key, value in (("user.name", COMMIT_NAME), ("user.email", COMMIT_EMAIL)):
        run(["git", "-C", str(REPO_DIR), "config", key, value], check=True)
    run(["git", "-C", str(REPO_DIR), "fetch", "--quiet", "origin", BRANCH], check=True)
    run(["git", "-C", str(REPO_DIR), "reset", "--hard", f"origin/{BRANCH}"], check=True)


def redact(text: str, token: str) -> str:
    return text.replace(token, "***") if token else text


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    no_push = "--no-push" in argv
    no_sync = "--no-sync" in argv
    now = datetime.now(CST)
    season = season_for(now.date())
    slot = slot_for(now.hour)
    log(f"run start: Beijing {now:%Y-%m-%d %H:%M} -> {season}/{slot}")

    page = fetch_html()
    data = parse_contributions(page)
    total = sum(v for _, v in data)
    log(f"contributions parsed: {len(data)} days, {total} total, {sum(1 for _,v in data if v > 0)} active days")

    if no_sync:
        if not (REPO_DIR / ".git").exists():
            raise RuntimeError(f"missing git workspace: {REPO_DIR}")
        log("--no-sync: using existing working tree without fetch/reset")
    else:
        ensure_repo()
    snake_dir = REPO_DIR / "assets" / "snakes"
    snake_dir.mkdir(parents=True, exist_ok=True)
    snake_paths = []
    for s in ("spring", "summer", "autumn", "winter"):
        svg = build_snake_svg(s, data)
        target = snake_dir / f"{s}.svg"
        target.write_text(svg, encoding="utf-8", newline="\n")
        snake_paths.append(target)

    readme = REPO_DIR / "README.md"
    readme.write_text(build_readme(season, slot, total), encoding="utf-8", newline="\n")

    status = run(["git", "-C", str(REPO_DIR), "status", "--porcelain"]).stdout.strip()
    if not status:
        log("no changes; nothing to commit")
        return 0
    log("changes:\n" + status)

    token = ""
    if not no_push:
        token = os.environ.get("GITEE_TOKEN", "").strip()
        if not token:
            if not TOKEN_FILE.exists():
                raise RuntimeError("Gitee token not provided (set GITEE_TOKEN or GITEE_TOKEN_FILE)")
            token = TOKEN_FILE.read_text(encoding="utf-8-sig").strip()
        if len(token) < 20:
            raise RuntimeError("Gitee token appears empty or malformed")
        run(["git", "-C", str(REPO_DIR), "add", "-A"], check=True)
        msg = f"Refresh Gitee profile — {SEASONS[season]['name']} / {SLOT_LABELS[slot]}"
        run(["git", "-C", str(REPO_DIR), "commit", "-m", msg], check=True)
        push_url = f"https://{OWNER}:{quote(token, safe='')}@gitee.com/{OWNER}/{REPO}.git"
        res = run(["git", "-C", str(REPO_DIR), "push", "--quiet", push_url, f"HEAD:{BRANCH}"], check=False)
        if res.returncode != 0:
            detail = redact((res.stderr or res.stdout or "").strip()[-900:], token)
            raise RuntimeError(f"git push failed ({res.returncode}): {detail}")
        head = run(["git", "-C", str(REPO_DIR), "rev-parse", "--short", "HEAD"]).stdout.strip()
        log(f"pushed commit {head} ({msg})")
    else:
        log("--no-push: generated files written; commit/push skipped")
    log("run success")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        sys.exit(main())
    except Exception as exc:
        log("ERROR: " + str(exc))
        sys.exit(1)
