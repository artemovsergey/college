#!/usr/bin/env python3
"""Рендерер презентации: presentations/*.md -> PPTX (+ PDF через LibreOffice)."""

import argparse
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt
except ImportError:
    print("ERROR: python-pptx не установлен. pip install python-pptx", file=sys.stderr)
    sys.exit(2)

# Палитра из docs/visual-style.md
NAVY = RGBColor(0x0F, 0x27, 0x40)
ACCENT = RGBColor(0x14, 0xB8, 0xA6)
MUTED = RGBColor(0x64, 0x74, 0x8B)
INK = RGBColor(0x1F, 0x2D, 0x3D)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CODE_BG = RGBColor(0x0B, 0x12, 0x20)
CODE_INK = RGBColor(0xF8, 0xFA, 0xFC)
SUBTITLE = RGBColor(0xA7, 0xE8, 0xE0)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
FONT = "Inter"
MONO = "JetBrains Mono"


def split_slides(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"\n---\n", text) if s.strip()]


def parse_slide(raw: str) -> dict:
    title = None
    bullets: list[str] = []
    captions: list[str] = []
    images: list[str] = []
    code_blocks: list[tuple[str, str]] = []
    notes = None
    in_code = False
    in_comment = False
    lang = ""
    buf: list[str] = []
    for line in raw.splitlines():
        if line.startswith("```"):
            if in_code:
                code_blocks.append((lang, "\n".join(buf)))
                buf = []
                in_code = False
            else:
                in_code = True
                lang = line[3:].strip()
            continue
        if in_code:
            buf.append(line)
            continue
        if in_comment:
            if "-->" in line:
                in_comment = False
            continue
        if line.strip().startswith("<!--"):
            m = re.search(r"<!--\s*notes:\s*(.*?)\s*-->", line)
            if m:
                notes = m.group(1).strip()
            elif "-->" not in line:
                in_comment = True
            continue
        m = re.match(r"^#{1,2}\s+(.*)", line)
        if m:
            if title is None:
                title = m.group(1).strip()
            continue
        s = line.strip()
        if not s:
            continue
        img = re.match(r"^!\[(.*?)\]\((.*?)\)\s*$", s)
        if img:
            images.append(img.group(2).strip())
            continue
        if s.startswith("Схема "):
            captions.append(s)
            continue
        text = s.lstrip("-*").strip()
        text = text.replace("**", "").replace("`", "")
        if text:
            bullets.append(text)
    if in_code and buf:
        code_blocks.append((lang, "\n".join(buf)))
    return {"title": title or "Без заголовка", "bullets": bullets,
            "captions": captions, "images": images,
            "code": code_blocks, "notes": notes}


def _textbox(slide, x, y, w, h, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(int(x), int(y), int(w), int(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = Inches(0.05)
    tf.margin_right = Inches(0.05)
    tf.margin_top = Inches(0.03)
    tf.margin_bottom = Inches(0.03)
    return tf


def _rect(slide, x, y, w, h, color):
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, int(x), int(y), int(w), int(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def _para(tf, first: bool, text: str, size: float, color: RGBColor,
          bold=False, italic=False, font=FONT, spacing=1.0, after=0.0):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = PP_ALIGN.LEFT
    p.line_spacing = spacing
    p.space_after = Pt(after)
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.color.rgb = color
    r.font.bold = bold
    r.font.italic = italic
    r.font.name = font
    return p


def add_title_slide(prs, data: dict) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _rect(slide, 0, 0, SLIDE_W, SLIDE_H, NAVY)
    _rect(slide, Inches(0.9), Inches(4.35), Inches(2.2), Inches(0.08), ACCENT)
    tf = _textbox(slide, Inches(0.9), Inches(2.2), Inches(11.5), Inches(1.9),
                  anchor=MSO_ANCHOR.BOTTOM)
    _para(tf, True, data["title"], 36, WHITE, bold=True, spacing=0.95)
    if data["bullets"]:
        tf = _textbox(slide, Inches(0.9), Inches(4.7), Inches(11.5), Inches(1.2))
        _para(tf, True, data["bullets"][0], 18, SUBTITLE)
    if data["notes"]:
        slide.notes_slide.notes_text_frame.text = data["notes"]


def _svg_size(src: Path) -> tuple[int, int]:
    head = src.read_text(encoding="utf-8", errors="ignore")[:4000]
    m = re.search(r'\bwidth="([0-9.]+)"[^>]*\bheight="([0-9.]+)"', head)
    if m:
        return int(float(m.group(1))), int(float(m.group(2)))
    m = re.search(r'viewBox="([-\d.]+)[ ,]+([-\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)"', head)
    if m:
        return int(float(m.group(3))), int(float(m.group(4)))
    return 1600, 900


def _convert_to_png(src: Path, cache: Path) -> Path | None:
    if src.suffix.lower() != ".svg":
        return src
    out = cache / (src.stem + ".png")
    if out.exists():
        return out
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    try:
        if chrome:
            w, h = _svg_size(src)
            subprocess.run([chrome, "--headless", "--disable-gpu",
                            "--hide-scrollbars",
                            "--force-device-scale-factor=2",
                            f"--window-size={w},{h}",
                            f"--screenshot={out}", str(src)],
                           check=True, timeout=120,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("rsvg-convert"):
            subprocess.run(["rsvg-convert", "-w", "2200", "-o", str(out), str(src)],
                           check=True, timeout=60)
        else:
            subprocess.run(["soffice", "--headless", "--convert-to", "png",
                            "--outdir", str(cache), str(src)],
                           check=True, timeout=120,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            produced = cache / (src.stem + ".png")
            if produced.exists():
                produced.replace(out)
        return out if out.exists() and out.stat().st_size > 0 else None
    except Exception as exc:  # noqa: BLE001
        print(f"WARN: не удалось подготовить {src}: {exc}", file=sys.stderr)
        return None


def _resolve_image(raw: str, base_dir: Path, root: Path) -> Path | None:
    for candidate in (base_dir / raw, root / raw):
        if candidate.exists():
            return candidate
    return None


def add_content_slide(prs, data: dict, base_dir: Path, cache: Path,
                      root: Path, page: int, total: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tf = _textbox(slide, Inches(0.6), Inches(0.38), Inches(12.13), Inches(1.1),
                  anchor=MSO_ANCHOR.MIDDLE)
    _para(tf, True, data["title"], 26, NAVY, bold=True, spacing=0.95)
    _rect(slide, Inches(0.6), Inches(1.52), Inches(1.6), Inches(0.06), ACCENT)

    top = Inches(1.78)
    body_bottom = top
    if data["bullets"]:
        est_lines = sum(max(1, math.ceil(len(b) / 95)) for b in data["bullets"])
        height = Inches(min(3.9, 0.34 * est_lines + 0.15))
        body = _textbox(slide, Inches(0.6), top, Inches(12.13), height)
        for i, text in enumerate(data["bullets"]):
            p = _para(body, i == 0, "•  " + text, 18, INK, spacing=1.05, after=8)
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(int(Inches(0.32))))
            pPr.set("indent", str(int(-Inches(0.32))))
            run = p.runs[0]
            run.font.bold = True
            run.font.color.rgb = ACCENT
            tail = p.add_run()
            tail.text = text
            tail.font.size = Pt(18)
            tail.font.color.rgb = INK
            tail.font.name = FONT
            run.text = "•  "
        body_bottom = top + height

    if data["code"]:
        _, code = data["code"][0]
        lines = code.splitlines() or [""]
        height = Inches(0.28 + 0.235 * len(lines))
        space_top = body_bottom + Inches(0.2)
        space_bottom = SLIDE_H - Inches(0.5)
        if space_top + height > space_bottom:
            code_top = space_bottom - height
        else:
            code_top = space_top + (space_bottom - space_top - height) / 2
        _rect(slide, Inches(0.6), code_top, Inches(12.13), height, CODE_BG)
        box = _textbox(slide, Inches(0.8), code_top + Inches(0.1),
                       Inches(11.73), height - Inches(0.2))
        for i, line in enumerate(lines):
            _para(box, i == 0, line, 12.5, CODE_INK, font=MONO, spacing=1.0)

    if data["images"]:
        src = _resolve_image(data["images"][0], base_dir, root)
        png = _convert_to_png(src, cache) if src else None
        if png:
            caption_top = SLIDE_H - Inches(1.05)
            img_top = Inches(1.62) if not data["bullets"] else body_bottom + Inches(0.15)
            max_h = max(Inches(1.4), caption_top - Inches(0.1) - img_top)
            pic = slide.shapes.add_picture(str(png), int(Inches(0.6)), int(img_top))
            scale = min(Inches(11.8) / pic.width, max_h / pic.height)
            pic.width = int(pic.width * scale)
            pic.height = int(pic.height * scale)
            pic.left = int((SLIDE_W - pic.width) / 2)
            pic.top = int(img_top)
        else:
            print(f"WARN: схема не найдена: {data['images'][0]}", file=sys.stderr)

    if data["captions"]:
        tf = _textbox(slide, Inches(0.6), SLIDE_H - Inches(0.95), Inches(11.8), Inches(0.5))
        _para(tf, True, data["captions"][0], 12, MUTED, italic=True)

    tf = _textbox(slide, Inches(12.1), SLIDE_H - Inches(0.45), Inches(0.7), Inches(0.3))
    p = _para(tf, True, f"{page} / {total}", 10, MUTED)
    p.alignment = PP_ALIGN.RIGHT

    if data["notes"]:
        slide.notes_slide.notes_text_frame.text = data["notes"]


def build_pptx(md_path: Path, out_dir: Path, root: Path) -> Path:
    text = md_path.read_text(encoding="utf-8")
    slides = split_slides(text)
    data_list = [parse_slide(s) for s in slides]
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    total = len(data_list)
    cache = Path(tempfile.mkdtemp(prefix="presentation-img-"))
    add_title_slide(prs, data_list[0])
    for i, d in enumerate(data_list[1:], start=2):
        add_content_slide(prs, d, md_path.parent, cache, root, i, total)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / (md_path.stem + ".pptx")
    prs.save(out_path)
    return out_path


def to_pdf(pptx: Path, out_dir: Path) -> Path | None:
    try:
        subprocess.run(
            ["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180,
        )
    except Exception:
        return None
    pdf = out_dir / (pptx.stem + ".pdf")
    return pdf if pdf.exists() else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Markdown-презентация или каталог")
    ap.add_argument("--out", default="dist/presentations", help="Каталог вывода")
    args = ap.parse_args()
    inp = Path(args.input)
    out = Path(args.out)
    root = Path.cwd()
    files = [inp] if inp.is_file() else sorted(inp.rglob("presentation-*.md"))
    if not files:
        print("ERROR: не найдены файлы презентации", file=sys.stderr)
        sys.exit(1)
    for md in files:
        pptx = build_pptx(md, out, root)
        print(f"PPTX: {pptx}")
        pdf = to_pdf(pptx, out)
        if pdf:
            print(f"PDF:  {pdf}")
        else:
            print("PDF:  soffice недоступен, пропущено")


if __name__ == "__main__":
    main()
