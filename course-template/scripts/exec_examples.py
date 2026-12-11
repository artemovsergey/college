#!/usr/bin/env python3
"""Исполняемая документация: сверяет блоки `text` в материалах с реальным прогоном.

Зачем. Агент может написать правдоподобный вывод команды, которой не было.
Ворота check_materials.py ловят стиль, но не факты. Этот скрипт запускает
команды из блоков `text` (строки, начинающиеся с `$ `) во временном каталоге
и сравнивает фактический вывод с написанным.

Сценарий эталона лежит рядом с материалом:

    course/chapter-01/assets/exec/1-l1/
    ├─ exec.yaml          # workdir и команды подготовки
    ├─ demo/              # проект, который запускают команды
    └─ inspect/

Схема exec.yaml:

    workdir: demo           # каталог, в котором выполняются команды
    setup:                  # выполняется один раз до проверок
      - dotnet build -c Release -v q

Правила сравнения:

- ожидаемые строки должны идти в фактическом выводе подпоследовательно;
- абсолютные пути, время сборки и версии в путях нормализуются;
- `<...>` в ожидаемом тексте — подстановочное выражение;
- если строки расходятся только числами, это не ошибка, а предупреждение:
  значение зависит от запуска (например, `total memory`);
- блок кода `csharp` должен встречаться в файлах сценария, иначе код в
  материале разошёлся с тем, что реально запускали.

Запуск:

    python3 scripts/exec_examples.py .
    python3 scripts/exec_examples.py . --only course/chapter-01/lecture-01.md
    python3 scripts/exec_examples.py . --keep      # оставить временный каталог
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print('ERROR: нужен pyyaml: pip install pyyaml', file=sys.stderr)
    raise SystemExit(2)

FENCE = re.compile(r'^```(\w*)\s*$')
COMMAND = re.compile(r'^\$\s+(?P<cmd>.+)$')
ABSOLUTE_PATH = re.compile(
    r'(?<![\w/])(?:/tmp|/home|/Users|/private)/[^\s:]*|(?:~|\$HOME)/[^\s:]*')
TIME_ELAPSED = re.compile(r'Time Elapsed\s+\d+:\d+:\d+\.\d+', re.IGNORECASE)
NUMBER = re.compile(r'\d[\d,]*')
TIMEOUT_SECONDS = 180


@dataclass
class Block:
    """Один блок `text`: команды и ожидаемый вывод."""

    line: int
    steps: list[tuple[str, list[str]]] = field(default_factory=list)


@dataclass
class Problem:
    level: str  # 'error' | 'warn'
    where: str
    message: str


def split_frontmatter(text: str) -> tuple[dict, int]:
    if not text.startswith('---\n'):
        return {}, 0
    end = text.find('\n---', 4)
    if end < 0:
        return {}, 0
    raw = text[4:end]
    try:
        meta = yaml.safe_load(raw) or {}
    except yaml.YAMLError:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), text[: end + 4].count('\n')


def read_blocks(text: str) -> tuple[list[Block], list[tuple[int, str]]]:
    """Разбирает материал на исполняемые text-блоки и блоки кода csharp."""

    blocks: list[Block] = []
    code: list[tuple[int, str]] = []
    current: list[tuple[int, str]] | None = None
    current_lang = ''
    for number, line in enumerate(text.splitlines(), 1):
        fence = FENCE.match(line.strip())
        if fence:
            if current is None:
                current, current_lang = [], fence.group(1)
            else:
                if current_lang == 'text':
                    block = parse_text_block(current)
                    if block:
                        blocks.append(block)
                elif current_lang == 'csharp':
                    code.append((current[0][0], '\n'.join(l for _, l in current)))
                current = None
            continue
        if current is not None:
            current.append((number, line))
    return blocks, code


def parse_text_block(lines: list[tuple[int, str]]) -> Block | None:
    """Возвращает блок, если в нём есть хотя бы одна команда `$ ...`."""

    block = Block(line=lines[0][0] if lines else 0)
    expected: list[str] = []
    has_command = False
    for number, line in lines:
        command = COMMAND.match(line.strip())
        if command:
            has_command = True
            if block.steps:
                block.steps[-1] = (block.steps[-1][0], expected)
            expected = []
            block.steps.append((command.group('cmd').strip(), []))
        elif block.steps:
            expected.append(line.rstrip())
    if block.steps:
        block.steps[-1] = (block.steps[-1][0], expected)
    if not has_command:
        return None
    # убираем хвостовые пустые строки ожидаемого вывода
    block.steps = [(cmd, trim_tail(out)) for cmd, out in block.steps]
    return block


def trim_tail(lines: list[str]) -> list[str]:
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


def normalize(text: str) -> list[str]:
    result = []
    for line in text.splitlines():
        line = line.replace('\r', '').strip()
        line = ABSOLUTE_PATH.sub('<path>', line)
        line = TIME_ELAPSED.sub('Time Elapsed <time>', line)
        result.append(line)
    return trim_tail(result)


def matches_expected(expected: list[str], actual: list[str]) -> tuple[bool, bool]:
    """Возвращает (совпало, совпало только после нормализации чисел)."""

    expected = normalize('\n'.join(expected))
    if contains(expected, actual):
        return True, False
    numeric_expected = [NUMBER.sub('<n>', line) for line in expected]
    numeric_actual = [NUMBER.sub('<n>', line) for line in actual]
    if contains(numeric_expected, numeric_actual):
        return True, True
    return False, False


def contains(expected: list[str], actual: list[str]) -> bool:
    """Проверяет, что expected — подпоследовательность actual."""

    index = 0
    for line in expected:
        pattern = to_pattern(line)
        while index < len(actual):
            if pattern.match(actual[index]):
                index += 1
                break
            index += 1
        else:
            return False
    return True


def to_pattern(line: str) -> re.Pattern:
    parts = re.split(r'(<[^>]+>)', line)
    regex = ''.join('.+' if part.startswith('<') else re.escape(part) for part in parts)
    return re.compile(rf'^{regex}$')


def run(command: str, cwd: Path) -> tuple[int, list[str]]:
    try:
        done = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return 124, [f'таймаут {TIMEOUT_SECONDS} с']
    except OSError as error:
        return 127, [str(error)]
    output = normalize(done.stdout + done.stderr)
    return done.returncode, output


def load_scenario(material: Path, lesson_id: str) -> tuple[Path, dict] | None:
    scenario = material.parent / 'assets' / 'exec' / lesson_id
    config = scenario / 'exec.yaml'
    if not config.exists():
        return None
    data = yaml.safe_load(config.read_text(encoding='utf-8')) or {}
    return scenario, data


def check_practice_reference(
    material: Path, meta: dict, root: Path
) -> list[Problem]:
    """Практика без исполняемых блоков проверяется по эталонному решению."""
    solution = root / 'solutions' / material.stem
    if not solution.is_dir():
        return [Problem(
            'error', material.name,
            f'нет эталона solutions/{material.stem} — практику нечем проверить')]
    projects = sorted(solution.glob('*.slnx')) + sorted(solution.glob('*.sln'))
    if not projects:
        return [Problem(
            'error', material.name,
            f'в эталоне solutions/{material.stem} нет *.slnx или *.sln')]
    code, output = run(
        f'dotnet test "{projects[0].name}" --nologo --verbosity quiet', solution)
    if code != 0:
        tail = '\n'.join(output[-15:])
        return [Problem(
            'error', material.name,
            f'эталон solutions/{material.stem} не прошёл тесты\n{tail}')]
    return []


def check_material(material: Path, keep: bool, root: Path) -> list[Problem]:
    problems: list[Problem] = []
    text = material.read_text(encoding='utf-8')
    meta, _ = split_frontmatter(text)
    if text.startswith('---\n'):
        end = text.find('\n---', 4)
        body = text[end + 4:] if end >= 0 else text
    else:
        body = text
    has_body = any(
        line.strip() and not line.lstrip().startswith('#')
        for line in body.splitlines()
    )
    if not has_body:
        return problems, False
    blocks, code = read_blocks(text)
    # У практики нет блоков `$ ...`, но есть эталонное решение: проверяем его
    # тесты, иначе команда молча возвращает зелёный на непроверенном материале.
    if not blocks:
        if str(meta.get('kind') or '') in {'practice', 'selfwork', 'lab'}:
            return check_practice_reference(material, meta, root), True
        return problems, False

    lesson_id = str(meta.get('id') or material.stem)
    where = material.name
    loaded = load_scenario(material, lesson_id)
    if loaded is None:
        if blocks:
            problems.append(Problem(
                'error', where,
                f'нет сценария эталона assets/exec/{lesson_id}/exec.yaml — '
                'вывод команд проверить нечем'))
        return problems, True

    scenario, config = loaded
    if not blocks:
        return problems, True

    root = Path(tempfile.mkdtemp(prefix='exec-'))
    work = root / 'run'
    shutil.copytree(scenario, work)
    workdir = (work / str(config.get('workdir') or '.')).resolve()
    try:
        for command in config.get('setup') or []:
            code_, output = run(str(command), workdir)
            if code_ != 0:
                problems.append(Problem('error', where, f'setup упал: {command}'))
                problems.append(Problem('error', where, '\n'.join(output[-15:])))
                return problems, True

        for block in blocks:
            problems.extend(check_block(material, block, workdir))
        problems.extend(check_code(where, code, scenario))
    finally:
        if keep:
            print(f'временный каталог: {root}')
        else:
            shutil.rmtree(root, ignore_errors=True)
    return problems, True


def check_block(material: Path, block: Block, workdir: Path) -> list[Problem]:
    problems: list[Problem] = []
    cwd = workdir
    for command, expected in block.steps:
        where = f'{material.name}:{block.line}'
        if command.startswith('cd '):
            cwd = (cwd / command[3:].strip()).resolve()
            if not cwd.is_dir():
                problems.append(Problem('error', where, f'нет каталога для «{command}»'))
                cwd = workdir
            continue
        if not expected:
            # команда без ожидаемого вывода — исполняем, но не сверяем
            run(command, cwd)
            continue
        _, actual = run(command, cwd)
        ok, numeric = matches_expected(expected, actual)
        if not ok:
            diff = ' | '.join(f'ждали: {line!r}' for line in expected[:3])
            got = ' | '.join(f'получили: {line!r}' for line in actual[:4])
            problems.append(Problem(
                'error', where, f'вывод не совпал для «{command}»\n    {diff}\n    {got}'))
        elif numeric:
            problems.append(Problem(
                'warn', where,
                f'«{command}»: числа в выводе отличаются от запуска к запуску'))
    return problems


def normalize_code(source: str) -> str:
    return re.sub(r'\s+', ' ', source).strip()


def check_code(where: str, code: list[tuple[int, str]], scenario: Path) -> list[Problem]:
    if not code:
        return []
    sources = [normalize_code(p.read_text(encoding='utf-8'))
               for p in scenario.rglob('*.cs')]
    problems: list[Problem] = []
    for line, snippet in code:
        if len(snippet.strip().splitlines()) < 3:
            continue
        if not any(normalize_code(snippet) in source for source in sources):
            problems.append(Problem(
                'error', f'{where}:{line}',
                'блок csharp не найден в эталоне assets/exec — код в материале '
                'разошёлся с тем, что запускали'))
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', nargs='?', default='.')
    parser.add_argument('--only', action='append', default=[],
                        help='проверить только указанные файлы')
    parser.add_argument('--keep', action='store_true',
                        help='не удалять временный каталог')
    args = parser.parse_args(argv[1:])

    root = Path(args.root).resolve()
    if args.only:
        materials = [root / name for name in args.only]
    else:
        materials = sorted((root / 'course').rglob('*.md'))
    materials = [m for m in materials if m.exists()]
    if not materials:
        print('Исполняемая документация: материалов нет — проверять нечего')
        return 0

    problems: list[Problem] = []
    checked = 0
    for material in materials:
        found, touched = check_material(material, args.keep, root)
        if touched:
            checked += 1
        problems.extend(found)

    errors = [p for p in problems if p.level == 'error']
    warnings = [p for p in problems if p.level == 'warn']
    for problem in errors:
        print(f'ERROR   {problem.where}: {problem.message}')
    for problem in warnings:
        print(f'WARNING {problem.where}: {problem.message}')
    print(f'Исполняемая документация: файлов {checked}, ошибок {len(errors)}, '
          f'предупреждений {len(warnings)}')
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
