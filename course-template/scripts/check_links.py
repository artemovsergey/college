#!/usr/bin/env python3
"""Проверяет ссылки: локальные в собранном сайте и Markdown, внешние — по флагу.

Запуск из корня репозитория предмета:
    python3 scripts/check_links.py            # только локальные ссылки
    python3 scripts/check_links.py --online   # плюс внешние URL

Локальная проверка отвечает на вопрос «сайт не врёт»: каждая ссылка и каждая
картинка ведут на существующий файл. Внешняя — на вопрос «источник жив»;
каталожные записи ЭБС исключены так же, как в .lychee.toml.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "dist" / "site"
DEFAULT_EXCLUDE = (
    r"^https://book\.ru/",
    r"^https://e\.lanbook\.com/",
    r"^http://prep\.scc/",
    r"^http://127\.0\.0\.1",
    r"^http://localhost",
)

HREF = re.compile(r'(?:href|src)="([^"]+)"')
BARE_URL = re.compile(r'https?://[^\s<>()`"\]]+')
MD_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def excludes() -> tuple[str, ...]:
    cfg = ROOT / ".lychee.toml"
    if not cfg.exists():
        return DEFAULT_EXCLUDE
    found = re.findall(r"'(\^[^']+)'", cfg.read_text(encoding="utf-8"))
    return tuple(found) or DEFAULT_EXCLUDE


def check_site() -> tuple[int, list[str]]:
    checked = 0
    bad: list[str] = []
    if not SITE.exists():
        print("dist/site не собран — проверка сайта пропущена")
        return 0, []
    for page in SITE.rglob("*.html"):
        for link in HREF.findall(page.read_text(encoding="utf-8")):
            if link.startswith(("http://", "https://", "#", "mailto:", "data:")):
                continue
            checked += 1
            target = (page.parent / link.split("#")[0]).resolve()
            if not target.exists():
                bad.append(f"{page.relative_to(ROOT)} → {link}")
    return checked, bad


def check_markdown() -> tuple[int, list[str]]:
    checked = 0
    bad: list[str] = []
    for md in ROOT.rglob("*.md"):
        if any(part in {".git", "dist", "node_modules", "bin", "obj", ".agents", ".opencode"}
               for part in md.parts):
            continue
        for link in MD_LINK.findall(md.read_text(encoding="utf-8", errors="ignore")):
            if link.startswith(("http://", "https://", "#", "mailto:")):
                continue
            anchor = link.split("#")[0]
            if not anchor:
                continue
            checked += 1
            if not (md.parent / anchor).resolve().exists():
                bad.append(f"{md.relative_to(ROOT)} → {link}")
    return checked, bad


def check_online(limit: int = 120) -> tuple[int, list[str]]:
    patterns = [re.compile(p) for p in excludes()]
    urls: set[str] = set()
    for md in ROOT.rglob("*.md"):
        if any(part in {".git", "dist", "node_modules", "bin", "obj"} for part in md.parts):
            continue
        body = re.sub(r"```.*?```", "", md.read_text(encoding="utf-8", errors="ignore"), flags=re.S)
        for link in set(MD_LINK.findall(body)) | set(BARE_URL.findall(body)):
            if not link.startswith(("http://", "https://")):
                continue
            if link.startswith(("http://127.", "http://localhost")):
                continue
            if any(p.search(link) for p in patterns):
                continue
            urls.add(link)
    bad: list[str] = []
    checked = 0
    for url in sorted(urls)[:limit]:
        checked += 1
        request = urllib.request.Request(url, method="HEAD",
                                         headers={"User-Agent": "course-link-check/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                if response.status >= 400:
                    bad.append(f"{url} → HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 405, 429):
                continue  # сайт жив, но запрещает HEAD или ограничивает частоту
            bad.append(f"{url} → HTTP {exc.code}")
        except Exception as exc:  # noqa: BLE001
            bad.append(f"{url} → {type(exc).__name__}")
    return checked, bad


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--online", action="store_true", help="проверить внешние URL")
    args = ap.parse_args()

    site_checked, site_bad = check_site()
    md_checked, md_bad = check_markdown()
    bad = site_bad + md_bad
    print(f"Локальные ссылки: проверено {site_checked + md_checked}, битых {len(bad)}")
    for line in bad:
        print(f"  ERROR: {line}")

    if args.online:
        online_checked, online_bad = check_online()
        print(f"Внешние ссылки: проверено {online_checked}, недоступно {len(online_bad)}")
        for line in online_bad:
            print(f"  WARN: {line}")
        bad += online_bad

    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
