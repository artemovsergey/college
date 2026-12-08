#!/usr/bin/env python3
"""Собирает доску Excalidraw из markdown-презентации занятия.

Источник — `course/<раздел>/presentation-NN.md`: слайды разделены `---`,
заголовок слайда — `##`, тезисы — список `-`, код — блок ```csharp```,
схема — `![подпись](assets/...)`. Каждый слайд становится фреймом 1600×900.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import subprocess
import zlib
from pathlib import Path

import yaml

INK = "#0F2740"
MUTED = "#64748B"
TEAL = "#0F766E"
AMBER = "#B45309"
PAPER = "#FFFFFF"
BOARD = "#E2E8F0"
CODE_BG = "#0F172A"
CODE_FG = "#E2E8F0"
LINE = "#CBD5E1"

FONT_TEXT = 2   # Helvetica
FONT_CODE = 3   # Cascadia / monospace

SLIDE_W = 1600
SLIDE_H = 900
GAP = 96
MARGIN = 100
CONTENT_W = SLIDE_W - 2 * MARGIN


def uid(prefix: str, *parts: object) -> str:
    return "-".join([prefix, *(str(p) for p in parts)])


def base(
    ident: str,
    kind: str,
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    frame_id: str | None = None,
    **extra,
) -> dict:
    item = {
        "id": ident,
        "type": kind,
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "angle": 0,
        "strokeColor": INK,
        "backgroundColor": "transparent",
        "fillStyle": "solid",
        "strokeWidth": 2,
        "strokeStyle": "solid",
        "roughness": 0,
        "opacity": 100,
        "groupIds": [],
        "frameId": frame_id,
        "roundness": None,
        "seed": zlib.crc32(ident.encode("utf-8")) % 2_000_000_000,
        "version": 1,
        "versionNonce": zlib.crc32((ident + "v").encode("utf-8")) % 2_000_000_000,
        "isDeleted": False,
        "boundElements": None,
        "updated": 1,
        "link": None,
        "locked": False,
    }
    item.update(extra)
    return item


def wrap_line(line: str, width: float, size: float, first_prefix: str = "", next_prefix: str = "") -> list[str]:
    """Переносит строку по словам. Excalidraw не переносит текст сам при экспорте."""
    # Helvetica: средняя ширина кириллицы около 0.58 кегля.
    char_width = size * 0.58
    available = max(char_width * 4, width - len(first_prefix) * char_width)
    words = line.split()
    if not words:
        return [first_prefix.rstrip()] if first_prefix.strip() else [""]

    lines: list[str] = []
    current = first_prefix + words[0]
    limit = available
    for word in words[1:]:
        candidate = current + " " + word
        if len(candidate) * char_width <= limit:
            current = candidate
        else:
            lines.append(current)
            current = next_prefix + word
            limit = max(char_width * 4, width - len(next_prefix) * char_width)
    lines.append(current)
    return lines


def wrap_text(text: str, width: float, size: float, bullet: bool = False) -> str:
    result: list[str] = []
    for source_line in text.splitlines() or [""]:
        if bullet:
            result.extend(wrap_line(source_line, width, size, "•  ", "   "))
        else:
            result.extend(wrap_line(source_line, width, size))
    return "\n".join(result)


def text_element(
    ident: str,
    x: float,
    y: float,
    width: float,
    text: str,
    *,
    frame_id: str,
    size: float = 32,
    color: str = INK,
    font: int = FONT_TEXT,
    align: str = "left",
    line_height: float = 1.25,
    bullet: bool = False,
    wrap: bool = True,
) -> dict:
    if wrap:
        text = wrap_text(text, width, size, bullet=bullet)
    lines = max(1, len(text.splitlines()))
    height = lines * size * line_height
    return base(
        ident,
        "text",
        x,
        y,
        width,
        height,
        frame_id=frame_id,
        strokeColor=color,
        backgroundColor="transparent",
        text=text,
        originalText=text,
        fontSize=size,
        fontFamily=font,
        textAlign=align,
        verticalAlign="top",
        containerId=None,
        lineHeight=line_height,
        baseline=round(size * 0.8, 1),
    )


def rect(
    ident: str,
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    frame_id: str,
    fill: str,
    stroke: str = "transparent",
    radius: bool = True,
    opacity: int = 100,
) -> dict:
    return base(
        ident,
        "rectangle",
        x,
        y,
        width,
        height,
        frame_id=frame_id,
        strokeColor=stroke,
        backgroundColor=fill,
        fillStyle="solid",
        strokeWidth=2,
        opacity=opacity,
        roundness={"type": 3} if radius else None,
    )


def image_element(
    ident: str,
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    frame_id: str,
    file_id: str,
) -> dict:
    return base(
        ident,
        "image",
        x,
        y,
        width,
        height,
        frame_id=frame_id,
        fileId=file_id,
        status="saved",
        scale=[1, 1],
        crop=None,
    )


def clean_inline(value: str) -> str:
    value = value.replace("`", "")
    value = re.sub(r"\*\*(.+?)\*\*", r"\1", value)
    value = re.sub(r"\*(.+?)\*", r"\1", value)
    return value.strip()


def parse_slides(source: Path) -> list[dict]:
    raw = source.read_text(encoding="utf-8")
    chunks = re.split(r"\n\s*---\s*\n", raw)
    slides: list[dict] = []
    for chunk in chunks:
        lines = chunk.strip().splitlines()
        if not lines:
            continue
        title = ""
        body_lines: list[str] = []
        for index, line in enumerate(lines):
            if line.startswith("## "):
                title = clean_inline(line[3:])
                body_lines = lines[index + 1 :]
                break
        if not title:
            continue

        body = "\n".join(body_lines)
        body = re.sub(r"<!--.*?-->", "", body, flags=re.S)

        image = None
        image_match = re.search(r"!\[([^\]]*)\]\(([^)]+)\)", body)
        if image_match:
            image = {"alt": clean_inline(image_match.group(1)), "path": image_match.group(2).strip()}

        code = None
        code_match = re.search(r"```[a-zA-Z0-9+-]*\n(.*?)```", body, flags=re.S)
        if code_match:
            code = code_match.group(1).rstrip("\n")

        bullets: list[str] = []
        for line in body_lines:
            stripped = line.strip()
            if stripped.startswith("- "):
                bullets.append(clean_inline(stripped[2:]))
            elif stripped and not stripped.startswith("!") and not stripped.startswith("```") and not stripped.startswith("<!--"):
                # Абзац без маркера — тоже тезис, чтобы текст не потерялся.
                if not code or stripped not in code:
                    bullets.append(clean_inline(stripped))

        # Убираем строки, попавшие внутрь блока кода.
        if code:
            code_lines = {clean_inline(item) for item in code.splitlines() if item.strip()}
            bullets = [item for item in bullets if item not in code_lines]

        slides.append({"title": title, "bullets": bullets, "code": code, "image": image})
    return slides


def course_metadata(plan_path: Path | None) -> tuple[str, str]:
    """Возвращает код и подпись курса из plan.yml; без плана — нейтральные."""
    code, label = "Курс", "Курс"
    if plan_path and plan_path.exists():
        data = yaml.safe_load(plan_path.read_text(encoding="utf-8")) or {}
        course = data.get("course") or {}
        code = str(course.get("code") or code)
        parts = [code, str(course.get("title") or ""), str(course.get("group") or "")]
        label = " · ".join(part for part in parts if part)
    return code, label


def build(source: Path, output: Path, *, plan_path: Path | None = None, lesson_id: str = "") -> dict:
    slides = parse_slides(source)
    course_code, course_label = course_metadata(plan_path)
    if not slides:
        raise SystemExit(f"В {source} не найдено ни одного слайда с заголовком ##")

    elements: list[dict] = []
    files: dict[str, dict] = {}
    counters: dict[str, int] = {}

    def next_id(prefix: str) -> str:
        counters[prefix] = counters.get(prefix, 0) + 1
        return uid(prefix, counters[prefix])

    for number, slide in enumerate(slides, start=1):
        frame_id = f"frame-{number:02d}"
        top = (number - 1) * (SLIDE_H + GAP)
        is_title = number == 1

        elements.append(
            base(
                frame_id,
                "frame",
                0,
                top,
                SLIDE_W,
                SLIDE_H,
                strokeColor=LINE,
                backgroundColor="transparent",
                roughness=0,
                name=f"{number:02d} · {slide['title'][:70]}",
            )
        )
        elements.append(
            rect(
                next_id("bg"),
                0,
                top,
                SLIDE_W,
                SLIDE_H,
                frame_id=frame_id,
                fill=INK if is_title else PAPER,
                radius=False,
            )
        )

        # Верхняя акцентная полоса.
        elements.append(
            rect(
                next_id("accent"),
                MARGIN,
                top + 46,
                160,
                8,
                frame_id=frame_id,
                fill="#14B8A6" if not is_title else "#F59E0B",
                radius=False,
            )
        )

        if is_title:
            title_text = text_element(
                next_id("title"),
                MARGIN,
                top + 250,
                SLIDE_W - 2 * MARGIN,
                slide["title"],
                frame_id=frame_id,
                size=76,
                color="#F8FAFC",
                line_height=1.15,
            )
            elements.append(title_text)
            y = top + 250 + title_text["height"] + 48
            if slide["bullets"]:
                meta = "\n".join(slide["bullets"])
                elements.append(
                    text_element(
                        next_id("meta"),
                        MARGIN,
                        y,
                        SLIDE_W - 2 * MARGIN,
                        meta,
                        frame_id=frame_id,
                        size=32,
                        color="#CBD5E1",
                        line_height=1.45,
                    )
                )
            elements.append(
                text_element(
                    next_id("footer"),
                    MARGIN,
                    top + SLIDE_H - 70,
                    SLIDE_W - 2 * MARGIN,
                    course_label,
                    frame_id=frame_id,
                    size=24,
                    color="#94A3B8",
                )
            )
            continue

        title_element = text_element(
            next_id("title"),
            MARGIN,
            top + 78,
            CONTENT_W,
            slide["title"],
            frame_id=frame_id,
            size=54,
            line_height=1.18,
        )
        elements.append(title_element)
        content_y = top + 78 + title_element["height"] + 48

        if slide["image"]:
            image_path = (source.parent / slide["image"]["path"]).resolve()
            if not image_path.exists():
                raise SystemExit(f"Не найдена схема: {image_path}")

            # Схема занимает всю ширину под заголовком: на доске она должна
            # читаться без зума, поэтому текст внутрь не подмешиваем.
            free_height = 820 - (content_y - top)
            target_w = min(1040, int(free_height * 16 / 9))
            target_h = int(target_w * 9 / 16)
            target_x = (SLIDE_W - target_w) / 2

            file_id = f"file-{number:02d}"
            if image_path.suffix.lower() == ".svg":
                # Excalidraw не масштабирует вложенный SVG при экспорте, поэтому
                # растеризуем схему в PNG нужного размера (2x для печати).
                rsvg = shutil.which("rsvg-convert")
                if rsvg:
                    result = subprocess.run(
                        [rsvg, "-w", str(target_w * 2), "-h", str(target_h * 2), str(image_path)],
                        check=True,
                        capture_output=True,
                    )
                    data = result.stdout
                    mime = "image/png"
                else:
                    # Запасной путь для машин без librsvg: встраиваем SVG как есть.
                    print(
                        "Внимание: rsvg-convert не найден, SVG встроен без растеризации. "
                        "Для стабильного экспорта установите librsvg2-bin.",
                        flush=True,
                    )
                    data = image_path.read_bytes()
                    mime = "image/svg+xml"
            else:
                data = image_path.read_bytes()
                mime = "image/png"
            files[file_id] = {
                "id": file_id,
                "mimeType": mime,
                "dataURL": f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}",
                "created": 1760000000000 + number,
            }
            elements.append(
                image_element(
                    next_id("image"),
                    target_x,
                    content_y,
                    target_w,
                    target_h,
                    frame_id=frame_id,
                    file_id=file_id,
                )
            )
        elif slide["code"]:
            code_lines = slide["code"].splitlines()
            code_size = 27
            code_height = len(code_lines) * code_size * 1.45 + 56
            elements.append(
                rect(
                    next_id("code-bg"),
                    MARGIN,
                    content_y,
                    CONTENT_W,
                    code_height,
                    frame_id=frame_id,
                    fill=CODE_BG,
                    radius=True,
                )
            )
            elements.append(
                text_element(
                    next_id("code"),
                    MARGIN + 28,
                    content_y + 28,
                    CONTENT_W - 56,
                    slide["code"],
                    frame_id=frame_id,
                    size=code_size,
                    color=CODE_FG,
                    font=FONT_CODE,
                    line_height=1.45,
                    wrap=False,
                )
            )
            content_y += code_height + 42
            bullet_width = CONTENT_W
            bullet_size = 30
        else:
            bullet_width = CONTENT_W
            bullet_size = 34

        if slide["bullets"] and not slide["image"]:
            bullet_text = "\n".join(slide["bullets"])
            elements.append(
                text_element(
                    next_id("bullets"),
                    MARGIN,
                    content_y,
                    bullet_width,
                    bullet_text,
                    frame_id=frame_id,
                    size=bullet_size,
                    line_height=1.42,
                    bullet=True,
                )
            )

        elements.append(
            text_element(
                next_id("footer"),
                MARGIN,
                top + SLIDE_H - 64,
                CONTENT_W,
                f"{course_code} · занятие {lesson_id} · {number} / {len(slides)}"
                if lesson_id
                else f"{course_code} · {number} / {len(slides)}",
                frame_id=frame_id,
                size=22,
                color=MUTED,
            )
        )

    scene = {
        "type": "excalidraw",
        "version": 2,
        "source": "https://excalidraw.com",
        "elements": elements,
        "appState": {
            "gridSize": None,
            "viewBackgroundColor": BOARD,
            "currentItemFontFamily": FONT_TEXT,
        },
        "files": files,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(scene, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return scene


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="markdown-презентация занятия")
    parser.add_argument("--output", required=True, type=Path, help="куда записать .excalidraw")
    parser.add_argument("--plan", type=Path, default=None, help="plan.yml для названия курса")
    parser.add_argument("--lesson", default="", help="id занятия для подписи слайдов")
    args = parser.parse_args()

    scene = build(args.source, args.output, plan_path=args.plan, lesson_id=args.lesson)
    frames = sum(1 for item in scene["elements"] if item["type"] == "frame")
    print(f"Доска: {args.output} — {frames} слайдов, {len(scene['elements'])} элементов")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
