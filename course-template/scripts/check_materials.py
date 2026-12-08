#!/usr/bin/env python3
"""Ворота качества учебных материалов.

Проверяет не объём, а содержание: повторы, обрезку текста, шаблонные фразы,
склейки и опечатки, шаги практики, противоречия в вариантах, слайды презентации.

Запуск из корня репозитория предмета:
    python3 scripts/check_materials.py           # проверка текущего каталога
    python3 scripts/check_materials.py path/     # проверка другого каталога

Код возврата: 0 — ошибок нет, 1 — есть ошибки, 2 — нет plan.yml.
Стандарт, на который опираются проверки: docs/writing-style.md.
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print('нужен PyYAML: python3 -m pip install pyyaml')
    raise SystemExit(3)

# --- пороги ---------------------------------------------------------------

MIN_LECTURE = 6 * 1024
MIN_PRACTICE = 4 * 1024
# Верхний предел объёма не проверяется: подробная лекция лучше короткой, а
# вода и повторы ловятся отдельными проверками. SANITY_LIMIT — только защита
# от случайно вставленного дампа (лог, простыня JSON) в один материал.
SANITY_LIMIT = 200 * 1024
MIN_STEPS = 5
MAX_STEPS = 12
MIN_QUESTIONS = 5
# Границы презентации — не норма, а сигнал: слишком короткая презентация вряд ли
# раскроет тему, слишком длинная дробит её на части. Число слайдов задаёт
# содержание, поэтому это предупреждения, а не ошибки.
SOFT_MIN_SLIDES = 8
SOFT_MAX_SLIDES = 60
MIN_VARIANTS = 15
MAX_DUPLICATE_SHARE = 0.05

FORBIDDEN = {
    'TODO': re.compile(r'\bTODO\b'),
    '{{ }}': re.compile(r'\{\{.*?\}\}'),
    '{title}': re.compile(r'\{title\}'),
    'CJK': re.compile(r'[\u3040-\u30ff\u4e00-\u9fff]'),
    'обрезка «…»': re.compile(r'…'),
    '«слайд позже»': re.compile(r'будет (?:позже|позднее|добавлен)'),
}

TEMPLATE_PHRASES = [
    'этот раздел уточняет предыдущий материал',
    'рассмотрим задачу раздела',
    'вывод раздела',
    'разбор типовой задачи',
    'дополнительные разборы',
    'дополнительный разбор',
    'проверка этапа',
]

# запятая без пробела после слова: «ввод,отсутствующее»
COMMA_GLUE = re.compile(r'[а-яёa-z],[а-яёa-z]', re.IGNORECASE)
# точка без пробела между русскими словами: «зафиксировать.входные данные»
PERIOD_GLUE = re.compile(r'[а-яё]\.[а-яё]')
DOUBLE_PUNCT = re.compile(r'[,.;:]{2,}')
INLINE_CODE = re.compile(r'`[^`]*`')
URL = re.compile(r'(?:https?://|www\.)\S+')
LINK_TARGET = re.compile(r'\]\([^)]*\)')
FILE_TOKEN = re.compile(
    r'[\w./-]*\w\.(?:svg|png|jpe?g|webp|md|cs|csproj|sln|jsx?|mjs|cjs|tsx?|json|ya?ml|pdf|excalidraw|props|targets|xml)\b'
)
PATH_TOKEN = re.compile(r'\bassets/\S+')
FENCE = re.compile(r'^```')


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, where: str, message: str) -> None:
        self.errors.append(f'{where}: {message}')

    def warn(self, where: str, message: str) -> None:
        self.warnings.append(f'{where}: {message}')

    def render(self) -> int:
        for item in self.errors:
            print(f'ERROR   {item}')
        for item in self.warnings:
            print(f'WARNING {item}')
        if not self.errors and not self.warnings:
            print('Материалы: ошибок нет')
        elif not self.errors:
            print(f'Материалы: ошибок нет, предупреждений {len(self.warnings)}')
        else:
            print(f'Материалы: ошибок {len(self.errors)}, предупреждений {len(self.warnings)}')
        return 1 if self.errors else 0


# --- разбор файла ---------------------------------------------------------


def split_frontmatter(text: str) -> tuple[dict, str, int]:
    if not text.startswith('---\n'):
        return {}, text, 1
    parts = text.split('---\n', 2)
    if len(parts) < 3:
        return {}, text, 1
    meta = yaml.safe_load(parts[1]) or {}
    body = parts[2]
    return meta, body, parts[0].count('\n') + parts[1].count('\n') + 3


def body_lines(body: str, offset: int) -> list[tuple[int, str]]:
    return [(offset + i, line) for i, line in enumerate(body.split('\n'))]


def strip_noise(line: str) -> str:
    line = URL.sub(' ', line)
    line = LINK_TARGET.sub(' ', line)
    line = INLINE_CODE.sub(' ', line)
    line = PATH_TOKEN.sub(' ', line)
    line = FILE_TOKEN.sub(' ', line)
    return line


def split_code(lines: list[tuple[int, str]]) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    prose: list[tuple[int, str]] = []
    code: list[tuple[int, str]] = []
    inside = False
    for number, line in lines:
        if FENCE.match(line.strip()):
            inside = not inside
            continue
        (code if inside else prose).append((number, line))
    return prose, code


def normalize(text: str) -> str:
    text = re.sub(r'[#>*_`\[\]()|-]+', ' ', text.lower())
    return re.sub(r'\s+', ' ', text).strip()


def blocks(prose: list[tuple[int, str]], min_len: int = 80) -> list[tuple[int, str]]:
    result: list[tuple[int, str]] = []
    buffer: list[str] = []
    start = prose[0][0] if prose else 1
    for number, line in prose:
        if '![' in line:
            continue
        if not line.strip():
            if buffer:
                text = normalize(' '.join(buffer))
                if len(text) >= min_len:
                    result.append((start, text))
                buffer = []
            continue
        if not buffer:
            start = number
        buffer.append(line)
    if buffer:
        text = normalize(' '.join(buffer))
        if len(text) >= min_len:
            result.append((start, text))
    return result


def sentences(text: str, min_len: int = 40) -> list[str]:
    parts = re.split(r'(?<=[.!?])\s+', text)
    return [p.strip(' .') for p in parts if len(p.strip()) >= min_len]


# --- общие проверки -------------------------------------------------------


def check_tokens(where: str, lines: list[tuple[int, str]], report: Report) -> None:
    for name, pattern in FORBIDDEN.items():
        for number, line in lines:
            if pattern.search(line):
                report.error(f'{where}:{number}', f'запрещённый признак — {name}')
                break


def check_typos(where: str, prose: list[tuple[int, str]], report: Report) -> None:
    glued = 0
    for number, line in prose:
        clean = strip_noise(line)
        if COMMA_GLUE.search(clean) or PERIOD_GLUE.search(clean) or DOUBLE_PUNCT.search(clean):
            glued += 1
            if glued <= 3:
                report.error(f'{where}:{number}', 'склейка слов или двойной знак — текст не вычитан')
    if glued > 3:
        report.error(where, f'склеек и двойных знаков ещё {glued - 3}: текст не вычитан')


def check_repetition(where: str, prose: list[tuple[int, str]], report: Report) -> None:
    total = sum(len(line) for _, line in prose) or 1

    paragraph_counts = Counter(text for _, text in blocks(prose))
    duplicated = 0
    for text, count in paragraph_counts.items():
        if count > 1:
            duplicated += len(text) * (count - 1)
            first = next(number for number, t in blocks(prose) if t == text)
            report.error(f'{where}:{first}', f'абзац повторяется {count} раза')
    share = duplicated / total
    if share > MAX_DUPLICATE_SHARE:
        report.error(where, f'доля повторяющегося текста {share:.0%} (норма до {MAX_DUPLICATE_SHARE:.0%})')

    sentence_counts: Counter[str] = Counter()
    for _, text in blocks(prose, min_len=1):
        sentence_counts.update(sentences(text))
    repeated = {s: c for s, c in sentence_counts.items() if c > 1}
    strong = {s: c for s, c in repeated.items() if c >= 3}
    for text, count in list(strong.items())[:3]:
        report.error(where, f'фраза повторяется {count} раз: «{text[:70]}…»')
    for text, count in [item for item in repeated.items() if item[1] == 2][:2]:
        report.warn(where, f'фраза повторяется дважды: «{text[:70]}…»')
    if len(strong) > 3:
        report.error(where, f'фраз, повторяющихся трижды и больше, всего {len(strong)}')

    lowered = ' '.join(text for _, text in blocks(prose, min_len=1))
    for phrase in TEMPLATE_PHRASES:
        hits = lowered.count(phrase)
        if hits >= 3:
            report.error(where, f'шаблонная фраза «{phrase}» встречается {hits} раза')
        elif hits == 2:
            report.warn(where, f'шаблонная фраза «{phrase}» встречается {hits} раза')


def check_assets(where: str, root: Path, source: Path, prose: list[tuple[int, str]], report: Report) -> list[str]:
    found: list[str] = []
    for number, line in prose:
        for alt, target in re.findall(r'!\[([^\]]*)\]\(([^)]+)\)', line):
            if not alt.strip():
                report.error(f'{where}:{number}', 'у изображения нет alt-текста')
            if target.startswith('http'):
                report.warn(f'{where}:{number}', f'внешнее изображение {target}: проверьте вручную')
                continue
            path = (source.parent / target).resolve()
            if not path.exists():
                path = (root / target).resolve()
            if not path.exists():
                report.error(f'{where}:{number}', f'нет файла изображения {target}')
            else:
                found.append(str(path))
    return found


BUREAUCRATIC = [
    'является', 'являются', 'осуществляется', 'осуществляет', 'производится',
    'необходимо отметить', 'следует отметить', 'в целях', 'в рамках',
    'данный', 'данная', 'данные', 'вышеуказанный', 'нижеследующий',
]
SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+')
LONG_SENTENCE = 32


def check_prose_style(where: str, prose: list[tuple[int, str]], report: Report) -> None:
    """Длина предложений и канцелярит: сигналы для правки, не блокеры."""

    text_parts: list[tuple[int, str]] = []
    for number, line in prose:
        stripped = line.strip()
        if not stripped or stripped.startswith(('#', '|', '-', '*', '>', '!', '`')):
            continue
        if re.match(r'^\d+[\.)]\s', stripped):
            continue
        text_parts.append((number, stripped))

    sentences: list[tuple[int, int]] = []
    for number, line in text_parts:
        for sentence in SENTENCE_SPLIT.split(line):
            words = len(re.findall(r'[А-Яа-яЁёA-Za-z]+', sentence))
            if words:
                sentences.append((words, number))
    if len(sentences) >= 20:
        lengths = sorted(length for length, _ in sentences)
        p90 = lengths[int(len(lengths) * 0.9) - 1]
        if p90 > LONG_SENTENCE:
            long_lines = [number for length, number in sentences if length > LONG_SENTENCE]
            report.warn(f'{where}:{long_lines[0]}',
                        f'длинные предложения: 90-й процентиль {p90} слов '
                        f'(больше {len(long_lines)} штук длиннее {LONG_SENTENCE})')

    found: dict[str, int] = {}
    for number, line in text_parts:
        lowered = line.lower()
        for word in BUREAUCRATIC:
            if re.search(rf'\b{re.escape(word)}\b', lowered):
                found.setdefault(word, number)
    if len(found) > 3:
        sample = ', '.join(f'«{word}» (стр. {line})' for word, line in list(found.items())[:4])
        report.warn(where, f'канцелярит: {len(found)} конструкций — {sample}')


def check_visual_mentions(where: str, prose: list[tuple[int, str]], report: Report) -> None:
    """Раздел ссылается на схему, но ни одного изображения в нём нет."""
    current = None
    mentioned = False
    pictured = False

    def flush() -> None:
        if current and mentioned and not pictured:
            report.warn(where, f'раздел «{current[:60]}» ссылается на визуал, но изображения в нём нет')

    for _, line in prose:
        if line.startswith('#'):
            flush()
            current, mentioned, pictured = line.strip('# ').strip(), False, False
            continue
        clean = strip_noise(line)
        if re.search(r'на (?:схеме|рисунке|скриншоте|фотографии)', clean, re.IGNORECASE):
            mentioned = True
        if '![' in line:
            pictured = True
    flush()


def check_code(where: str, code: list[tuple[int, str]], report: Report, source: str) -> None:
    fences = [number for number, line in code]
    for number, line in code:
        if len(line) > 80:
            report.error(f'{where}:{number}', f'строка кода длиннее 80 символов ({len(line)})')
    if fences and not re.search(r'```[a-z]', source):
        report.warn(where, 'у блока кода не указан язык')


# --- лекция ---------------------------------------------------------------


def check_lecture(where: str, root: Path, source: Path, body: str, prose, code, report: Report) -> None:
    size = len(body.encode('utf-8'))
    if size < MIN_LECTURE:
        report.error(where, f'лекция короче {MIN_LECTURE // 1024} КБ ({size // 1024} КБ): мало содержания')
    if size > SANITY_LIMIT:
        report.error(where, f'объём {size // 1024} КБ: похоже на вставленный дамп, '
                            'а не на лекцию')

    headings = [(n, l) for n, l in prose if l.startswith('#')]
    h1 = [h for _, h in headings if h.startswith('# ')]
    if len(h1) != 1:
        report.error(where, f'заголовков первого уровня {len(h1)}, нужен ровно один')

    sections = [h for _, h in headings if re.match(r'^## \d+\.', h)]
    if not 4 <= len(sections) <= 10:
        report.error(where, f'содержательных разделов {len(sections)}, норма 4–10')

    if not any(h.startswith('## План лекции') for _, h in headings):
        report.error(where, 'нет раздела «## План лекции»')
    if not any(h.startswith('## Контрольные вопросы') for _, h in headings):
        report.error(where, 'нет раздела «## Контрольные вопросы»')

    questions = count_numbered_list_after(prose, '## Контрольные вопросы')
    if questions < MIN_QUESTIONS:
        report.error(where, f'контрольных вопросов {questions}, нужно не меньше {MIN_QUESTIONS}')

    if not code:
        report.error(where, 'нет ни одного блока кода: лекция без примеров не объясняет')

    check_sections_have_material(where, prose, report)


def check_sections_have_material(where: str, prose, report: Report) -> None:
    current = None
    stats: dict[str, dict[str, int]] = defaultdict(lambda: {'chars': 0, 'code': 0, 'visual': 0})
    for _, line in prose:
        heading = re.match(r'^## (\d+\.)', line)
        if heading:
            current = line.strip('# ').strip()
            continue
        if current is None:
            continue
        stats[current]['chars'] += len(line)
        if '![' in line:
            stats[current]['visual'] += 1
    for name, data in stats.items():
        if data['chars'] < 500:
            report.warn(where, f'раздел «{name}» короче 500 знаков — это заголовок, а не объяснение')


def count_numbered_list_after(prose, heading: str, limit: int = 40) -> int:
    inside = False
    count = 0
    for _, line in prose:
        if line.startswith(heading):
            inside = True
            continue
        if inside and line.startswith('## '):
            break
        if inside and re.match(r'^\s*\d+\.', line):
            count += 1
        if count >= limit:
            break
    return count


# --- практика -------------------------------------------------------------


def check_practice(where: str, root: Path, source: Path, body: str, prose, code, report: Report) -> None:
    size = len(body.encode('utf-8'))
    if size < MIN_PRACTICE:
        report.error(where, f'практика короче {MIN_PRACTICE // 1024} КБ ({size // 1024} КБ): мало содержания')
    if size > SANITY_LIMIT:
        report.error(where, f'объём {size // 1024} КБ: похоже на вставленный дамп, '
                            'а не на практику')

    positions = [i for i, (_, line) in enumerate(prose) if line.startswith('## Пошаговая реализация')]
    if not positions:
        report.error(where, 'нет секции «## Пошаговая реализация»')
        return

    start = positions[0]
    step_indices: list[int] = []
    for i in range(start + 1, len(prose)):
        line = prose[i][1]
        if line.startswith('## '):
            break
        if re.match(r'^### Шаг \d+\.', line):
            step_indices.append(i)

    steps = len(step_indices)
    if not MIN_STEPS <= steps <= MAX_STEPS:
        report.error(where, f'шагов {steps}, норма {MIN_STEPS}–{MAX_STEPS}')

    end_of_steps = step_indices[-1] + 1 if step_indices else len(prose)
    for i in range(start + 1, len(prose)):
        if prose[i][1].startswith('## '):
            end_of_steps = i
            break

    for position, index in enumerate(step_indices):
        stop = step_indices[position + 1] if position + 1 < len(step_indices) else end_of_steps
        title = prose[index][1].strip()
        chunk = ' '.join(line for _, line in prose[index:stop]).lower()
        if not re.search(r'[а-яё]', title):
            report.error(f'{where}:{prose[index][0]}', f'заголовок шага без описания: «{title}»')
        if len(title) < 20:
            report.warn(f'{where}:{prose[index][0]}', f'заголовок шага слишком короткий: «{title}»')
        for required in ('проверк', 'ожидаем'):
            if required not in chunk:
                report.error(f'{where}:{prose[index][0]}', f'в шаге нет блока «{required}…»')
        if 'скриншот' not in chunk:
            report.warn(f'{where}:{prose[index][0]}', 'в шаге нет скриншота и пометки о его отсутствии')

    screenshots = re.findall(r'!\[[^\]]*\]\(([^)]+)\)', body)
    if len(screenshots) < 3:
        report.error(where, f'скриншотов {len(screenshots)}, нужно не меньше трёх: шаги должны быть видны')

    check_variants(where, prose, report)
    check_points(where, prose, report)


def check_variants(where: str, prose, report: Report) -> None:
    rows = table_rows_after(prose, '## Варианты заданий')
    if not rows:
        report.warn(where, 'нет таблицы вариантов заданий')
        return
    if len(rows) < MIN_VARIANTS:
        report.error(where, f'вариантов {len(rows)}, нужно {MIN_VARIANTS}: '
                            'по одному на бригаду, чтобы работа не повторялась')
    seen: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        if len(row) < 3:
            continue
        data, expected = row[1].strip(), row[2].strip()
        seen[data].add(expected)
    for data, expected in seen.items():
        if len(expected) > 1:
            report.error(
                where,
                f'варианты противоречат друг другу: при вводе «{data}» ожидается {sorted(expected)}',
            )


def check_points(where: str, prose, report: Report) -> None:
    rows = table_rows_after(prose, '## Критерии оценки')
    if not rows:
        return
    values: list[float] = []
    for row in rows:
        for cell in row:
            match = re.fullmatch(r'\s*(\d{1,3})\s*', cell)
            if match:
                values.append(float(match.group(1)))
                break
    total = sum(values)
    if values and abs(total - 100) > 0.01:
        report.warn(where, f'сумма критериев {total:g}, ожидается 100')


def table_rows_after(prose, heading: str) -> list[list[str]]:
    inside = False
    rows: list[list[str]] = []
    for _, line in prose:
        if line.startswith(heading):
            inside = True
            continue
        if inside and line.startswith('## '):
            break
        if inside and line.strip().startswith('|'):
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            if set(''.join(cells)) <= set('-: '):
                continue
            rows.append(cells)
    return rows[1:] if rows else rows


# --- презентация ---------------------------------------------------------------


def presentation_path(root: Path, lesson: dict) -> Path | None:
    explicit = lesson.get('presentation')
    if explicit:
        return root / explicit
    source = lesson.get('file')
    if not source:
        return None
    source_path = Path(source)
    name = source_path.stem.replace('lecture-', 'presentation-') + '.md'
    return root / 'presentations' / source_path.parent.name / name


def check_presentation(where: str, root: Path, source: Path, body: str, report: Report, required: bool) -> None:
    if not source.exists():
        if required:
            report.error(where, f'нет файла презентации {source.relative_to(root) if source.is_relative_to(root) else source}')
        return

    chunks = [c.strip() for c in re.split(r'^\s*---\s*$', body, flags=re.MULTILINE) if c.strip()]
    slides = [c for c in chunks if re.match(r'^#{1,2} ', c, re.MULTILINE)]
    if len(slides) < SOFT_MIN_SLIDES:
        report.warn(f'{where}', f'слайдов {len(slides)}: тема может быть не раскрыта')
    elif len(slides) > SOFT_MAX_SLIDES:
        report.warn(f'{where}', f'слайдов {len(slides)}: тезисы дробятся, проверьте склейку')

    titles: list[str] = []
    without_notes = 0
    with_image = 0
    for chunk in slides:
        title = re.search(r'^#{1,2} (.+)$', chunk, re.MULTILINE)
        if title:
            titles.append(title.group(1).strip())
        if '<!-- notes:' not in chunk:
            without_notes += 1
        if '![' in chunk:
            with_image += 1

    if without_notes:
        report.error(where, f'слайдов без заметок докладчика: {without_notes}')

    counts = Counter(titles)
    repeated = {t: c for t, c in counts.items() if c > 1}
    for title, count in list(repeated.items())[:3]:
        report.error(where, f'заголовок слайда повторяется {count} раза: «{title}»')
    if len(repeated) > 3:
        report.error(where, f'повторяющихся заголовков всего {len(repeated)}')

    # Квоты «визуал не реже каждого N-го слайда» нет: картинка нужна там, где
    # объясняет связь. Но если у лекции есть схемы, а в презентацию не попала ни
    # одна, — это потеря содержания, а не стилистическая вольность.
    lesson_schemes = list(root.glob(f'**/diagrams/{where}/*.svg'))
    if slides and with_image == 0:
        if lesson_schemes:
            report.error(where, 'в презентации нет ни одной схемы, хотя у лекции они есть')
        else:
            report.warn(where, 'в презентации нет визуалов: проверьте, где нужна схема')

    bullets = Counter()
    for chunk in slides:
        for line in chunk.split('\n'):
            item = re.match(r'^[-*]\s+(.{25,})$', line.strip())
            if item:
                bullets[item.group(1).strip()] += 1
    for text, count in bullets.items():
        if count >= 3:
            report.error(where, f'пункт повторяется {count} раза на разных слайдах: «{text[:60]}…»')

    built = root / 'presentations' / 'built'
    lesson_dir = built / where
    if lesson_dir.exists():
        if not (lesson_dir / 'index.html').exists():
            report.error(where, 'в собранной презентации нет index.html')
        pdfs = list(lesson_dir.glob('*.pdf'))
        if not pdfs:
            report.error(where, 'нет PDF презентации: печать не выполнялась')
        else:
            for pdf in pdfs:
                if pdf.read_bytes()[:5] != b'%PDF-' or pdf.stat().st_size < 10 * 1024:
                    report.error(where, f'{pdf.name}: пустой или подозрительно маленький PDF')


# --- main -----------------------------------------------------------------


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path.cwd()
    plan_path = root / 'plan.yml'
    if not plan_path.exists():
        print(f'нет plan.yml в {root}')
        return 2

    plan = yaml.safe_load(plan_path.read_text(encoding='utf-8')) or {}
    if not plan.get('sections'):
        print('SKIP: plan.yml без разделов — этап 3 не начат, материалов ещё нет')
        return 0
    report = Report()
    lessons = [lesson for section in plan.get('sections', []) for lesson in section.get('lessons', [])]
    if not lessons:
        report.error('plan.yml', 'нет занятий')
        return report.render()

    hours = sum(int(lesson.get('hours') or 0) for lesson in lessons)
    total = int((plan.get('hours') or {}).get('total') or 0)
    if total and hours != total:
        report.error('plan.yml', f'сумма часов занятий {hours} не равна hours.total {total}')

    ids = Counter(lesson.get('id') for lesson in lessons)
    for lesson_id, count in ids.items():
        if count > 1:
            report.error('plan.yml', f'дублирующийся id занятия: {lesson_id}')

    stubs = 0
    for lesson in lessons:
        lesson_id = str(lesson.get('id'))
        rel = lesson.get('file')
        if not rel:
            report.error('plan.yml', f'{lesson_id}: не указан файл занятия')
            continue
        source = root / rel
        if not source.exists():
            report.error('plan.yml', f'{lesson_id}: нет файла {rel}')
            continue

        text = source.read_text(encoding='utf-8')
        meta, body, offset = split_frontmatter(text)
        where = f'{rel}'

        # Заготовка: содержание ещё не написано. Проверять её по чек-листу
        # материала бессмысленно — иначе каждый новый курс стартует с
        # десятков «ошибок» на файлах, которых ещё нет. Заголовок содержанием
        # не считается: шаблон этапа 2 оставляет в файле только `# Название`.
        body_without_headings = '\n'.join(
            line for line in body.splitlines()
            if line.strip() and not line.lstrip().startswith('#')
        )
        if (not body_without_headings and meta.get('planned') is not False
                and lesson.get('planned') is not False):
            stubs += 1
            continue

        lines = body_lines(body, offset)
        prose, code = split_code(lines)

        check_tokens(where, lines, report)
        check_typos(where, prose, report)
        check_prose_style(where, prose, report)
        check_repetition(where, prose, report)
        check_assets(where, root, source, prose, report)
        check_visual_mentions(where, prose, report)
        check_code(where, code, report, body)

        planned = meta.get('planned')
        if planned is not False and lesson.get('planned') is not False:
            report.error(where, 'материал написан, но planned не false')

        kind = str(lesson.get('kind') or meta.get('kind') or '')
        if kind == 'lecture':
            check_lecture(where, root, source, body, prose, code, report)
            presentation = presentation_path(root, lesson)
            # Презентация — результат отдельной роли (presenter-agent). Пока
            # презентация не написана, отсутствие файла не ошибка лекции:
            # иначе лекция не может пройти ворота своего этапа.
            if presentation and not presentation.exists():
                report.warn(where, f'презентация ещё не написана: {presentation.relative_to(root)}')
            elif presentation:
                check_presentation(lesson_id, root, presentation, presentation.read_text(encoding='utf-8'), report,
                           required=True)
        else:
            check_practice(where, root, source, body, prose, code, report)

    if stubs:
        print(f'Заготовок без содержания: {stubs} (проверены только по frontmatter)')
    return report.render()


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
