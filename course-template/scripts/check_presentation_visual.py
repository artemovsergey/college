#!/usr/bin/env python3
"""Проверка собранной HTML-презентации в браузере: переполнение, кегль, контраст.

Зачем. `check_presentation_layout.py` считает геометрию PPTX по числам, но
HTML-колода живёт в браузере: другой шрифт, другой перенос, другой кегль.
Глазами PDF смотрят не всегда, а на проекторе видно ровно то, что отрендерилось.

Что проверяется на каждом слайде:

- переполнение: содержимое выходит за границы слайда (ошибка);
- мелкий текст: эффективный кегль меньше 14 px (предупреждение);
- контраст текста к фону ниже 4.5:1 (предупреждение), ниже 3:1 (ошибка).

Запуск:

    python3 scripts/check_presentation_visual.py presentations/built/1-l3
    python3 scripts/check_presentation_visual.py presentations/built/1-l3 --report docs/presentation-1-l3-visual.md

Без Playwright скрипт не падает: он честно пишет SKIP и подсказывает команду
установки. Это ворота с мягким стартом: пока браузера нет, проверяет человек.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from datetime import date
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME_CANDIDATES = (
    "/opt/google/chrome/chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)
MIN_FONT_PX = 14
CONTRAST_ERROR = 3.0
CONTRAST_WARN = 4.5

MEASURE_JS = """
() => {
  const slides = document.querySelectorAll('.reveal .slides > section, .slides > section');
  const out = [];
  const parseColor = (value) => {
    const m = value && value.match(/rgba?\\(([^)]+)\\)/);
    if (!m) return null;
    const parts = m[1].split(',').map((x) => parseFloat(x));
    return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
  };
  const luminance = (c) => {
    const f = (v) => {
      const x = v / 255;
      return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const ratio = (a, b) => {
    const la = luminance(a), lb = luminance(b);
    const [hi, lo] = la > lb ? [la, lb] : [lb, la];
    return (hi + 0.05) / (lo + 0.05);
  };
  const background = (el) => {
    let node = el;
    while (node) {
      const bg = parseColor(getComputedStyle(node).backgroundColor);
      if (bg && bg.a > 0.6) return bg;
      node = node.parentElement;
    }
    return { r: 255, g: 255, b: 255, a: 1 };
  };
  const hasImageBackground = (el) => {
    let node = el;
    while (node) {
      const image = getComputedStyle(node).backgroundImage;
      if (image && image !== 'none') return true;
      node = node.parentElement;
    }
    return false;
  };
  slides.forEach((slide, index) => {
    const rect = slide.getBoundingClientRect();
    const overflowY = slide.scrollHeight - Math.ceil(rect.height);
    const overflowX = slide.scrollWidth - Math.ceil(rect.width);
    const small = [];
    const lowContrast = [];
    slide.querySelectorAll('h1,h2,h3,h4,p,li,code,pre,td,th,figcaption').forEach((el) => {
      const text = (el.textContent || '').trim();
      if (!text) return;
      const style = getComputedStyle(el);
      const size = parseFloat(style.fontSize);
      if (size && size < MIN_FONT) small.push({ text: text.slice(0, 60), px: Math.round(size) });
      const fg = parseColor(style.color);
      if (fg && !hasImageBackground(el)) {
        const bg = background(el);
        const r = ratio(fg, bg);
        if (r < CONTRAST) lowContrast.push({ text: text.slice(0, 60), ratio: Math.round(r * 100) / 100 });
      }
    });
    out.push({
      index: index + 1,
      overflowY: Math.max(0, overflowY),
      overflowX: Math.max(0, overflowX),
      small: small.slice(0, 5),
      lowContrast: lowContrast.slice(0, 5),
      title: (slide.querySelector('h1,h2,h3') || {}).textContent || '',
    });
  });
  return out;
}
""".replace("MIN_FONT", str(MIN_FONT_PX)).replace("CONTRAST", str(CONTRAST_ERROR))


def find_entry(target: Path) -> Path | None:
    if target.is_file() and target.suffix == ".html":
        return target
    for name in ("index.html", "presentation.html", "slides.html"):
        candidate = target / name
        if candidate.exists():
            return candidate
    html = sorted(target.glob("*.html")) if target.is_dir() else []
    return html[0] if html else None


def find_chrome() -> str | None:
    """Системный Chrome: в CI Playwright ставит свой, локально часто только Chrome."""
    env = os.environ.get("CHROME_PATH")
    if env and Path(env).exists():
        return env
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def playwright_available() -> tuple[bool, str]:
    try:
        import playwright  # noqa: F401
    except ImportError:
        return False, (
            "нет python-пакета playwright. Установка:\n"
            "  pip install playwright && python3 -m playwright install chromium"
        )
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        return False, "playwright установлен частично — нужен пакет playwright целиком"
    return True, ""


def serve(entry: Path):
    """Собрать статику по HTTP: ES-модули Vite не грузятся по file://."""
    handler = partial(SimpleHTTPRequestHandler, directory=str(entry.parent))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}/{entry.name}"


def measure(entry: Path) -> list[dict]:
    from playwright.sync_api import sync_playwright

    server, url = serve(entry)
    try:
        with sync_playwright() as p:
            chrome = find_chrome()
            browser = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.goto(url)
            page.wait_for_timeout(500)
            slides = page.evaluate(MEASURE_JS)
            for slide in slides:
                if not slide.get("title"):
                    continue
            browser.close()
    finally:
        server.shutdown()
    return slides


def normalize_text(value: str) -> str:
    return " ".join(re.findall(r"[0-9A-Za-zА-Яа-яЁё]+", value or "")).lower()


def pdf_text_problems(pages: list[str], slides: list[dict]) -> list[str]:
    """Сверяет страницы PDF с заголовками слайдов: пустая страница — ошибка."""
    problems: list[str] = []
    if len(pages) != len(slides):
        problems.append(
            f"PDF: страниц {len(pages)}, слайдов {len(slides)} — число не совпадает"
        )
    for slide, page in zip(slides, pages):
        index = slide.get("index", "?")
        if not normalize_text(page):
            problems.append(f"PDF, слайд {index}: страница пустая")
            continue
        title = normalize_text(str(slide.get("title") or ""))
        page_text = normalize_text(page)
        if title and title not in page_text:
            # В PDF заголовок может быть разбит колонками схемы: проверяем,
            # что все значимые слова заголовка на странице есть.
            words = [word for word in title.split() if len(word) >= 3]
            missing = [word for word in words if word not in page_text]
            if missing:
                problems.append(
                    f"PDF, слайд {index}: потерян заголовок «{slide.get('title')}»"
                )
    return problems


def check_pdf(entry: Path, slides: list[dict]) -> list[str]:
    pdf = entry.parent / "course.pdf"
    if not pdf.exists():
        return [f"нет PDF: {pdf.name} — печать не выполнялась"]
    tool = shutil.which("pdftotext")
    if not tool:
        return ["нет pdftotext (poppler-utils) — PDF не с чем сверить"]
    result = subprocess.run(
        [tool, "-layout", str(pdf), "-"],
        text=True,
        capture_output=True,
    )
    if result.returncode != 0:
        return [f"pdftotext не прочитал {pdf.name}: {result.stderr.strip()[:200]}"]
    pages = result.stdout.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return pdf_text_problems(pages, slides)


def render_report(
    entry: Path, slides: list[dict], pdf_issues: list[str] | None = None
) -> tuple[str, int, int]:
    pdf_issues = pdf_issues or []
    lines = [
        f"# Визуальная проверка презентации: {entry.parent.name}",
        "",
        f"**Дата:** {date.today().isoformat()}",
        f"**Файл:** `{entry.relative_to(ROOT) if entry.is_relative_to(ROOT) else entry}`",
        f"**Вьюпорт:** 1280×720, Chromium через Playwright",
        "",
        "## Слайды",
        "",
        "| Слайд | Заголовок | Переполнение | Мелкий текст | Контраст |",
        "|---|---|---|---|---|",
    ]
    errors = warnings = 0
    for slide in slides:
        overflow = slide["overflowY"] or slide["overflowX"]
        if overflow:
            errors += 1
        small = slide["small"]
        if small:
            warnings += 1
        contrast_error = [c for c in slide["lowContrast"] if c["ratio"] < CONTRAST_ERROR]
        contrast_warn = [c for c in slide["lowContrast"] if CONTRAST_ERROR <= c["ratio"] < CONTRAST_WARN]
        if contrast_error:
            errors += 1
        elif contrast_warn:
            warnings += 1
        lines.append(
            f"| {slide['index']} | {(slide.get('title') or '—').strip()[:40]} | "
            f"{'да, ' + str(overflow) + 'px' if overflow else 'нет'} | "
            f"{', '.join(str(s['px']) + 'px' for s in small) or '—'} | "
            f"{', '.join(str(c['ratio']) + ':1' for c in slide['lowContrast']) or '—'} |"
        )
    lines += [
        "",
        "## PDF",
        "",
    ]
    if pdf_issues:
        errors += len(pdf_issues)
        lines.extend(f"- {issue}" for issue in pdf_issues)
    else:
        lines.append("Страницы PDF совпадают со слайдами, заголовки на месте.")
    lines += [
        "",
        "## Итог",
        "",
        f"Ошибок: {errors}, предупреждений: {warnings}.",
        "",
        "Ошибка — переполнение слайда, контраст ниже 3:1 или потеря текста в PDF.",
        "Предупреждение — мелкий кегль или контраст ниже 4.5:1: решает преподаватель.",
    ]
    return "\n".join(lines) + "\n", errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Визуальная проверка HTML-презентации")
    parser.add_argument("target", help="каталог презентации или путь к index.html")
    parser.add_argument("--report", help="куда записать отчёт (по умолчанию docs/)")
    parser.add_argument("--json", action="store_true", help="вывести замеры JSON")
    args = parser.parse_args()

    target = (ROOT / args.target) if not Path(args.target).is_absolute() else Path(args.target)
    if not target.exists():
        print(f"ERROR: нет такого пути: {target}")
        return 2
    entry = find_entry(target)
    if not entry:
        print(f"ERROR: в {target} нет HTML-файла презентации")
        return 2

    ok, hint = playwright_available()
    if not ok:
        print(f"SKIP: {hint}")
        print(f"Презентация: {entry}")
        return 0

    slides = measure(entry)
    if args.json:
        print(json.dumps(slides, ensure_ascii=False, indent=2))
        return 0

    pdf_issues = check_pdf(entry, slides)
    report, errors, warnings = render_report(entry, slides, pdf_issues)
    report_path = Path(args.report) if args.report else ROOT / "docs" / f"presentation-{entry.parent.name}-visual.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    print(f"Слайдов: {len(slides)}; ошибок: {errors}, предупреждений: {warnings}")
    print(f"Отчёт: {report_path}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
