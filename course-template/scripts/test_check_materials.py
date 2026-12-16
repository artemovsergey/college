#!/usr/bin/env python3
"""Тесты ворот check_materials.py: хороший материал проходит, филлер — нет."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GATE = Path(__file__).with_name('check_materials.py')


def paragraph(number: int) -> str:
    return (
        f'Абзац {number} объясняет шаг работы модуля: пользователь вводит значение, '
        f'модуль проверяет его по контракту и возвращает результат номер {number}. '
        f'Для сценария {number} это означает, что обработка ошибки отличается от '
        f'успешного разбора и требует отдельной ветки с кодом возврата {number % 7}.'
    )


def lesson_front(kind: str, number: int, extra: str) -> str:
    return (
        '---\n'
        f'id: 1-{kind[0]}{number}\n'
        f'kind: {kind}\n'
        f'number: {number}\n'
        'title: Проверка контракта модуля\n'
        'hours: 2\n'
        'prerequisites: []\n'
        'outcomes: [ПК 1.1]\n'
        'sources: [dotnet-introduction]\n'
        'file: course/chapter-01/lecture-01.md\n'
        'planned: false\n'
        f'{extra}'
        '---\n'
    )


def lecture_text(extra: str = '') -> str:
    parts = [lesson_front('lecture', 1, 'presentation: presentations/chapter-01/presentation-01.md\n')]
    parts.append('# Проверка контракта модуля\n\n**Цель лекции:** разобрать контракт ввода.\n\n')
    plan = ['## План лекции\n']
    plan += [f'{i}. Раздел номер {i}.\n' for i in range(1, 7)]
    parts.append('\n'.join(plan) + '\n')
    for section in range(1, 7):
        parts.append(f'## {section}. Раздел номер {section}\n\n')
        for index in range(5):
            parts.append(paragraph(section * 10 + index) + '\n\n')
        parts.append('На схеме 1 показаны уровни системы.\n\n')
        parts.append('![Схема уровней](assets/diagrams/1-l1/stack.svg)\n\n')
        parts.append('```csharp\nint value = 5;\nConsole.WriteLine(value);\n```\n\n')
    parts.append('## Контрольные вопросы\n\n')
    parts += [f'{i}. Вопрос номер {i}?\n' for i in range(1, 7)]
    parts.append('\n## Материалы\n\n- Документация .NET\n')
    parts.append(extra)
    return ''.join(parts)


def short_lecture_text() -> str:
    parts = [lesson_front('lecture', 1, 'presentation: presentations/chapter-01/presentation-01.md\n')]
    parts.append('# Короткая лекция\n\n**Цель лекции:** показать минимальный материал.\n\n')
    parts.append('## План лекции\n\n1. Первый пункт.\n2. Второй пункт.\n3. Третий пункт.\n\n')
    for section in range(1, 5):
        parts.append(
            f'## {section}. Раздел номер {section}\n\n'
            f'Короткое объяснение раздела {section}: модуль проверяет ввод и возвращает результат.\n\n'
        )
    parts.append('## Контрольные вопросы\n\n')
    parts += [f'{i}. Вопрос номер {i}?\n' for i in range(1, 6)]
    parts.append('\n```csharp\nint value = 5;\nConsole.WriteLine(value);\n```\n')
    return ''.join(parts)


def practice_text(extra_steps: str = '', variants: str | None = None, steps: int = 5) -> str:
    parts = [lesson_front('practice', 1, '')]
    parts.append('# Практическая работа 1. Проверка контракта\n\n## Цель работы\n\nСобрать модуль.\n\n')
    parts.append('## Теоретическая часть\n\n')
    for index in range(1, 6):
        parts.append(paragraph(100 + index) + '\n\n')
    parts.append('## Пошаговая реализация\n\n')
    for step in range(1, steps + 1):
        parts.append(
            f'### Шаг {step}. Собрать и запустить эталон номер {step}\n\n'
            f'**Зачем:** проверить сценарий номер {step} и увидеть, что делает '
            f'программа при неверном вводе варианта {step}.\n\n'
            '**Выполните:**\n\n```bash\ndotnet test tests/AcceptanceTests.csproj\n```\n\n'
            '**Ожидаемый вывод:**\n\n```text\nPassed! - Failed: 0, Passed: 1\n```\n\n'
            f'**Проверка:** тест {step} зелёный.\n\n'
            f'**Скриншот:** ![Шаг {step}](assets/screenshots/1-p1/step0{step}.png)\n\n'
            f'**Если пошло не так:** проверьте ввод варианта {step}.\n\n'
        )
    parts.append(extra_steps)
    parts.append('## Варианты заданий\n\n| N | Ввод | Ожидаемый вывод |\n|---|------|-----------------|\n')
    if variants is None:
        for i in range(1, 16):
            parts.append(f'| {i} | {i},1,2,3,4 | {i + 10} |\n')
    else:
        parts.append(variants)
    parts.append('\n## Критерии оценки\n\n| Критерий | Баллы |\n|---|---|\n| Сборка | 40 |\n| Тесты | 60 |\n')
    return ''.join(parts)


def presentation_text(extra: str = '') -> str:
    parts = ['# Презентация к лекции 1\n\n- Тема: контракт модуля.\n\n<!-- notes: Открыть тему. -->\n\n']
    for i in range(1, 13):
        image = '\n![Схема](assets/schema.svg)\n' if i % 3 == 0 else ''
        parts.append(
            f'---\n\n## Тезис номер {i} утверждает правило работы\n\n'
            f'- Пункт {i} объясняет правило и следствие для модуля.\n{image}\n'
            '<!-- notes: Разобрать тезис, задать вопрос группе. -->\n\n'
        )
    parts.append(extra)
    return ''.join(parts)


class GateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'course/chapter-01').mkdir(parents=True)
        (self.root / 'presentations/chapter-01').mkdir(parents=True)
        (self.root / 'assets/diagrams/1-l1').mkdir(parents=True)
        (self.root / 'assets/diagrams/1-l1/stack.svg').write_text('<svg/>', encoding='utf-8')
        (self.root / 'assets/screenshots/1-p1').mkdir(parents=True)
        (self.root / 'course/chapter-01/lecture-01.md').write_text(lecture_text(), encoding='utf-8')
        (self.root / 'course/chapter-01/practice-01.md').write_text(practice_text(), encoding='utf-8')
        (self.root / 'presentations/chapter-01/presentation-01.md').write_text(presentation_text(), encoding='utf-8')
        (self.root / 'plan.yml').write_text(
            'hours:\n  total: 4\nsections:\n'
            '  - number: 1\n    lessons:\n'
            '      - id: 1-l1\n        kind: lecture\n        hours: 2\n'
            '        file: course/chapter-01/lecture-01.md\n'
            '        presentation: presentations/chapter-01/presentation-01.md\n'
            '        planned: false\n'
            '      - id: 1-p1\n        kind: practice\n        hours: 2\n'
            '        file: course/chapter-01/practice-01.md\n'
            '        planned: false\n',
            encoding='utf-8',
        )
        for path in (
            'assets/diagrams/1-l1/stack.svg',
            'assets/schema.svg',
            *(f'assets/screenshots/1-p1/step0{i}.png' for i in range(1, 6)),
        ):
            (self.root / path).write_text('x', encoding='utf-8')

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_gate(self) -> tuple[int, str]:
        result = subprocess.run(
            [sys.executable, str(GATE), str(self.root)],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode, result.stdout + result.stderr

    def test_good_material_passes(self) -> None:
        code, output = self.run_gate()
        self.assertEqual(0, code, output)

    def test_short_lecture_is_warning_not_error(self) -> None:
        path = self.root / 'course/chapter-01/lecture-01.md'
        path.write_text(short_lecture_text(), encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(0, code, output)
        self.assertIn('WARNING', output)
        self.assertIn('лекция короче', output)

    def test_practice_with_ten_steps_fails(self) -> None:
        for step in range(6, 11):
            (self.root / f'assets/screenshots/1-p1/step0{step}.png').write_text('x', encoding='utf-8')
        path = self.root / 'course/chapter-01/practice-01.md'
        path.write_text(practice_text(steps=10), encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code, output)
        self.assertIn('шагов 10', output)

    def test_duplicate_paragraph_fails(self) -> None:
        path = self.root / 'course/chapter-01/lecture-01.md'
        text = path.read_text(encoding='utf-8')
        doubled = f'{paragraph(11)}\n\n{paragraph(11)}\n\n## 2. Раздел номер 2'
        path.write_text(text.replace('## 2. Раздел номер 2', doubled), encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('повтор', output)

    def test_ellipsis_fails(self) -> None:
        path = self.root / 'course/chapter-01/lecture-01.md'
        path.write_text(path.read_text(encoding='utf-8') + '\nОбрыв фразы…\n', encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('обрезка', output)

    def test_glued_words_fail(self) -> None:
        path = self.root / 'course/chapter-01/lecture-01.md'
        path.write_text(path.read_text(encoding='utf-8') + '\nввод,отсутствующее число\n', encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('склейка', output)

    def test_contradicting_variants_fail(self) -> None:
        variants = '| 1 | 1,2,3,4,5 | 6 |\n| 2 | 1,2,3,4,5 | 55 |\n' + '\n'.join(
            f'| {i} | {i},1,2,3,4 | {i + 10} |' for i in range(3, 11)
        ) + '\n'
        path = self.root / 'course/chapter-01/practice-01.md'
        path.write_text(practice_text(variants=variants), encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('противоречат', output)

    def test_step_without_check_fails(self) -> None:
        path = self.root / 'course/chapter-01/practice-01.md'
        text = path.read_text(encoding='utf-8')
        path.write_text(text.replace('**Проверка:** тест 2 зелёный.', ''), encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('нет блока', output)

    def test_presentation_fallback_is_next_to_lecture(self) -> None:
        spec = importlib.util.spec_from_file_location("materials_under_test", GATE)
        module = importlib.util.module_from_spec(spec)
        sys.modules["materials_under_test"] = module
        spec.loader.exec_module(module)
        path = module.presentation_path(
            self.root, {"file": "course/chapter-01/lecture-01.md"}
        )
        self.assertEqual(
            self.root / "course/chapter-01/presentation-01.md", path
        )

    def test_presentation_fallback_skips_non_lecture_names(self) -> None:
        spec = importlib.util.spec_from_file_location("materials_under_test", GATE)
        module = importlib.util.module_from_spec(spec)
        sys.modules["materials_under_test"] = module
        spec.loader.exec_module(module)
        path = module.presentation_path(
            self.root, {"file": "course/chapter-01/1-l1.md"}
        )
        self.assertIsNone(path)

    def test_presentation_without_notes_fails(self) -> None:
        path = self.root / 'presentations/chapter-01/presentation-01.md'
        text = path.read_text(encoding='utf-8')
        path.write_text(text.replace('<!-- notes: Разобрать тезис, задать вопрос группе. -->', '', 1),
                        encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('без заметок', output)

    def test_presentation_repeated_titles_fail(self) -> None:
        path = self.root / 'presentations/chapter-01/presentation-01.md'
        text = path.read_text(encoding='utf-8')
        text = text.replace('## Тезис номер 5 утверждает правило работы', '## Тезис номер 1 утверждает правило работы')
        path.write_text(text, encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('повторяется', output)

    def test_presentation_without_visuals_fails(self) -> None:
        path = self.root / 'presentations/chapter-01/presentation-01.md'
        text = path.read_text(encoding='utf-8')
        path.write_text(text.replace('\n![Схема](assets/schema.svg)\n', '\n'), encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('нет ни одной схемы', output)

    def test_presentation_built_dir_requires_board(self) -> None:
        built = self.root / 'presentations/built/1-l1'
        built.mkdir(parents=True)
        (built / 'board.excalidraw').write_text('{}', encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(0, code, output)

    def test_presentation_built_dir_without_board_fails(self) -> None:
        built = self.root / 'presentations/built/1-l1'
        built.mkdir(parents=True)
        (built / 'index.html').write_text('<html></html>', encoding='utf-8')
        (built / 'course.pdf').write_bytes(b'%PDF-' + b'x' * 20000)
        code, output = self.run_gate()
        self.assertEqual(1, code)
        self.assertIn('board.excalidraw', output)

    def test_bureaucratic_prose_warns(self) -> None:
        path = self.root / 'course/chapter-01/practice-01.md'
        text = path.read_text(encoding='utf-8')
        extra = (
            'Данный подход является необходимым, в целях обеспечения качества '
            'осуществляется проверка, в рамках которой производится анализ '
            'полученных результатов деятельности модуля и его поведения.\n\n'
        )
        path.write_text(text.replace('## Критерии оценки', extra + '## Критерии оценки'),
                        encoding='utf-8')
        code, output = self.run_gate()
        self.assertEqual(0, code)
        self.assertIn('канцелярит', output)

    def test_missing_plan_returns_two(self) -> None:
        (self.root / 'plan.yml').unlink()
        code, _ = self.run_gate()
        self.assertEqual(2, code)


if __name__ == '__main__':
    unittest.main()
