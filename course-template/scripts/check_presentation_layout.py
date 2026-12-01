#!/usr/bin/env python3
"""Проверка собранной презентации: переполнение, вылет за границы, мелкий кегль.

Зачем. Глазами PDF смотрят не всегда, а автоматическая сборка может поставить
текст так, что он наезжает на заголовок или уезжает за край слайда. Скрипт
читает PPTX через python-pptx и считает геометрию, не заглядывая в картинку.

Что проверяется:

- фигура выходит за пределы слайда (ошибка);
- текст не помещается в свою рамку с запасом (ошибка при явном переполнении,
  предупреждение при пограничном);
- кегль меньше 12 pt в основном тексте (предупреждение).

Грубая оценка строк: ширина рамки делится на среднюю ширину символа
(0,52 кегля), высота строки — 1,22 кегля. Это приближение, поэтому пограничные
случаи дают предупреждение, а не отказ.

Запуск:

    python3 scripts/check_presentation_layout.py dist/presentations
    python3 scripts/check_presentation_layout.py presentations/built
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Emu
except ImportError:  # pragma: no cover
    print('ERROR: нужен python-pptx: pip install python-pptx', file=sys.stderr)
    raise SystemExit(2)

CHAR_WIDTH = 0.52
LINE_HEIGHT = 1.22
MIN_FONT_PT = 12
TOLERANCE = 1.10


def to_pt(emu) -> float:
    return Emu(int(emu)).pt if emu is not None else 0.0


def text_demand(shape) -> tuple[float, float, float]:
    """Возвращает (требуемая высота, минимальный кегль, ширина) по тексту фигуры."""

    width_pt = to_pt(shape.width)
    demand = 0.0
    min_font = 999.0
    for paragraph in shape.text_frame.paragraphs:
        text = ''.join(run.text for run in paragraph.runs)
        if not text.strip():
            demand += 8
            continue
        font = max((run.font.size.pt for run in paragraph.runs
                    if run.font.size is not None), default=18.0)
        min_font = min(min_font, font)
        per_line = max(8.0, width_pt / (CHAR_WIDTH * font))
        lines = max(1, math.ceil(len(text) / per_line))
        demand += lines * font * LINE_HEIGHT
    return demand, min_font if min_font < 999 else 0.0, width_pt


def check_file(path: Path) -> tuple[int, int]:
    presentation = Presentation(str(path))
    width_pt = to_pt(presentation.slide_width)
    height_pt = to_pt(presentation.slide_height)
    errors = 0
    warnings = 0

    for index, slide in enumerate(presentation.slides, 1):
        for shape in slide.shapes:
            left, top = to_pt(shape.left), to_pt(shape.top)
            right, bottom = left + to_pt(shape.width), top + to_pt(shape.height)
            if left < -1 or top < -1 or right > width_pt + 1 or bottom > height_pt + 1:
                print(f'ERROR   {path.name}: слайд {index}: фигура выходит за границы слайда')
                errors += 1
            if not shape.has_text_frame or not shape.text_frame.text.strip():
                continue
            demand, min_font, _ = text_demand(shape)
            room = to_pt(shape.height)
            if room and demand > room * TOLERANCE:
                print(f'ERROR   {path.name}: слайд {index}: текст не помещается '
                      f'в рамку (нужно {demand:.0f} pt, есть {room:.0f} pt)')
                errors += 1
            elif room and demand > room:
                print(f'WARNING {path.name}: слайд {index}: текст на пределе '
                      f'рамки ({demand:.0f} pt из {room:.0f} pt)')
                warnings += 1
            # Номер страницы и короткие служебные подписи мелким кеглем —
            # не дефект: на проекторе их и не читают.
            text = shape.text_frame.text.strip()
            service = (len(text) < 30 or re.fullmatch(r'\d+\s*/\s*\d+', text))
            if min_font and min_font < MIN_FONT_PT and not service:
                print(f'WARNING {path.name}: слайд {index}: кегль {min_font:g} pt '
                      f'меньше {MIN_FONT_PT} pt — «{text[:40]}…»')
                warnings += 1

    return errors, warnings


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', nargs='?', default='dist/presentations',
                        help='каталог с PPTX или один файл')
    args = parser.parse_args(argv[1:])

    target = Path(args.path)
    if target.is_file():
        files = [target]
    elif target.is_dir():
        files = sorted(target.rglob('*.pptx'))
    else:
        print(f'ERROR: нет пути {target}', file=sys.stderr)
        return 2

    if not files:
        print('Проверка вёрстки: PPTX не найдено — проверять нечего')
        return 0

    errors = warnings = 0
    for path in files:
        file_errors, file_warnings = check_file(path)
        errors += file_errors
        warnings += file_warnings
        print(f'{path}: ошибок {file_errors}, предупреждений {file_warnings}')
    print(f'Вёрстка презентации: файлов {len(files)}, ошибок {errors}, '
          f'предупреждений {warnings}')
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
