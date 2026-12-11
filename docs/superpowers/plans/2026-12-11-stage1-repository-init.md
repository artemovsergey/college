# Этап 1: инициализация репозитория — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Упростить этап 1: собирать данные одной интерактивной формой, создавать репозиторий без ФГОС и учебного плана, разделить ошибки и предупреждения в `check_repo.py`, перенести нормативный вход в `preflight.py` перед РП и вычистить шаблон от неработающих файлов.

**Architecture:** Скилл `init-course-repository` становится единственным сценарием этапа 1: одна форма `question` → сводка → подтверждение → копирование очищенного шаблона → заполнение `course.yaml` → отчёт → `check_repo.py`. `check_repo.py` проверяет только структуру и достоверность метаданных; нормативную готовность проверяет `preflight.py` перед РП. Шаблон чистится один раз, ссылки в документах и CI обновляются.

**Tech Stack:** Python 3.12, PyYAML, `unittest`, GitHub Actions, Markdown/YAML, OpenCode agents/skills.

**Spec:** `docs/superpowers/specs/2026-12-11-stage1-repository-init-design.md`

## Global Constraints

- Язык данных, комментариев, документации и сообщений — русский.
- Не выдумывать часы, специальность, квалификацию, группу, преподавателя.
- Одна интерактивная форма `question` на этап 1; без подтверждения сводки файлы не создаются.
- `check_repo.py` не требует ФГОС, учебный план и шаблон РП; это делает `preflight.py` перед РП.
- `check_repo.py` не считает `.git` мусором; `dist` — ошибка только при пустом `plan.yml`.
- `hours.total > 0`; если разбивка задана, сумма должна сходиться; если разбивки нет — предупреждение.
- Обязательные поля `course.yaml`: `code`, `title`, `specialty`, `module`, `repo_slug`; `qualification` — предупреждение.
- Не удалять файл, на который ссылаются скрипт, скилл, агент или CI, без обновления ссылки.
- Тесты — `unittest`, каждый создаёт временный репозиторий; рабочий каталог — `course-template/`.
- Коммиты частые, префиксы `feat:`, `fix:`, `docs:`, `test:`, `chore:`.
- Не пушить до Task 8: промежуточные коммиты могут содержать ссылки на ещё не обновлённые документы.

## Review Focus

1. **Пустой обязательный вход.** Если тип, специальность, модуль, МДК/УД или часы пусты, агент не создаёт репозиторий и не подставляет пример.
2. **Часы.** Только `total` проходит с предупреждением; несовпадение `total` и разбивки — ошибка; нечётное число не блокирует.
3. **Нормативка.** Пустой или неполный `normative.yml` не блокирует этап 1; `preflight.py` перед РП возвращает 1 и пишет отчёт.
4. **Старый репозиторий.** Заполненный `plan.yml`, `.git` и `dist` не ломают `check_repo.py`; `dist` — предупреждение.
5. **Чистка и форма.** После удаления файлов не остаётся мёртвых ссылок; без TUI агент печатает форму списком и останавливается.

---

## Task 1: Вычистить шаблон и починить зависимости

**Files:**
- Delete: исторические документы, архив агентов, модельные профили, `evals`, `cost`/`eval`/`set_agents_model`, `.doc`-дубли, чужая нормативка, легаси-скиллы, одноразовый генератор, мусор.
- Modify: `course-template/scripts/check_docs_drift.py`, `course-template/scripts/test_docs_drift.py`, `course-template/syllabus/normative.yml`, `course-template/.github/workflows/quality.yml`.

**Interfaces:**
- Consumes: текущий шаблон и `check_docs_drift.py` с `DUPLICATE_PAIRS`, `check_duplicate_configs`, `main`.
- Produces: очищенное дерево; `check_docs_drift.py` без проверки `model-profiles`; `normative.yml` только с тремя локальными актами; CI без `eval.py` и `cost.py`.

- [ ] **Step 1: Удалить вырезанные файлы и каталоги**

Из `course-template/` удалить:

```text
docs/model-portability.md
docs/agent-pipeline-cleanup-design.md
docs/plans/
docs/tooling-decisions/
docs/.gitkeep
evals/
.opencode/agents-archive/
.opencode/agents.bak-20261205-210224/
.agents/model-profiles.yml
.agents/model-baselines/
scripts/cost.py
scripts/eval.py
scripts/set_agents_model.py
tools/generate_lecture_pptx.py
templates/rp-pm.doc
templates/rp-ud.doc
templates/presentation-board/
syllabus/normative/fgos-09.02.07-1547.html
syllabus/normative/fgos-09.02.07-1547.txt
syllabus/normative/profstandard-06.011-408n.docx
syllabus/normative/profstandard-06.011-408n.txt
.agents/skills/create-practice/
.agents/skills/write-lecture/
syllabus/competency-matrix.md
syllabus/.gitkeep
.github/workflows/.gitkeep
scripts/__pycache__/
```

`agents.bak-*` и `scripts/__pycache__/` не отслеживаются git — удалить через `rm -rf`.

- [ ] **Step 2: Починить `check_docs_drift.py`**

Удалить:

- строки 15-16 — пункт docstring про `model-profiles`;
- строки 51-53 — `DUPLICATE_PAIRS`;
- строки 142-160 — `check_duplicate_configs()`;
- строку 242 — вызов `check_duplicate_configs()` в `main`.

Остальные проверки (рубрики, отчёты, `--global`) не трогать.

- [ ] **Step 3: Починить `test_docs_drift.py`**

Удалить тесты `test_pointer_file_is_not_drift` и `test_diverged_config_fails` (строки 50-69). Оставить два теста: повтор блока и ссылка.

- [ ] **Step 4: Обновить `syllabus/normative.yml`**

Удалить записи `fgos-09.02.07` и `profstandard-06.011`. Оставить три локальных акта. У `metodrekomendacii-ktp` добавить:

```yaml
    provenance: repo
    checked: "2026-11-30"
```

- [ ] **Step 5: Убрать `eval` и `cost` из `quality.yml`**

Удалить шаги:

```yaml
      - name: Eval cases are valid
        run: python scripts/eval.py list
      - name: Cost ledger
        run: python scripts/cost.py report
```

- [ ] **Step 6: Прогнать тесты чистки**

Run:

```bash
python3 scripts/test_docs_drift.py
```

Expected: PASS, 2 tests.

- [ ] **Step 7: Коммит**

```bash
git add course-template
git commit -m "chore: clean course template from archived and experimental files"
```

---

## Task 2: `check_repo.py` — ворота этапа 1

**Files:**
- Create: `course-template/scripts/test_check_repo.py`
- Modify: `course-template/scripts/check_repo.py`

**Interfaces:**
- Consumes: `course.yaml` с `course.code/title/specialty/module/repo_slug` и `hours.total` + 6 ключей; `syllabus/normative.yml` с `documents`.
- Produces: CLI `python3 scripts/check_repo.py [--root PATH]`; exit 0 — ошибок нет, 1 — есть ошибки; строки `WARN:`/`ERROR:`.

- [ ] **Step 1: Написать падающий тест `scripts/test_check_repo.py`**

```python
#!/usr/bin/env python3
"""Тесты ворот check_repo.py: минимальный репозиторий этапа 1."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

GATE = Path(__file__).with_name("check_repo.py")

DIRS = [
    "syllabus", "syllabus/normative", "course", "projects", "templates",
    ".agents/skills", ".opencode/agents", ".github/workflows",
]
FILES = [
    "AGENTS.md", "README.md", "course.yaml", "plan.yml",
    "docs/architecture.md", "docs/pipeline.md", "templates/titlepage.md",
    "syllabus/normative.yml",
]


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class RepoGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for rel in DIRS:
            (self.root / rel).mkdir(parents=True, exist_ok=True)
        for rel in FILES:
            write(self.root / rel, "")
        write(self.root / "AGENTS.md", "# Правила\n")
        write(self.root / "README.md", "# Курс\n")
        write(self.root / "docs" / "architecture.md", "# Архитектура\n")
        write(self.root / "docs" / "pipeline.md", "# Пайплайн\n")
        write(self.root / "templates" / "titlepage.md", "# Титул\n")
        write(self.root / "plan.yml", "schema: 1\nsections: []\n")
        write(self.root / "syllabus" / "normative.yml", "documents: []\n")
        self.write_course()

    def write_course(self, **overrides) -> None:
        course = {
            "code": "МДК 01.03",
            "title": "Разработка мобильных приложений",
            "specialty": "09.02.07",
            "module": "ПМ.01 Разработка модулей ПО",
            "repo_slug": "mdk0103",
            "qualification": "",
            "stack": [],
        }
        course.update(overrides)
        data = {
            "course": course,
            "hours": {"total": 61, "theory": 25, "practice": 36},
        }
        write(self.root / "course.yaml", yaml.safe_dump(data, allow_unicode=True))

    def run_gate(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root)],
            text=True,
            capture_output=True,
        )

    def test_minimal_repo_passes_with_warnings(self) -> None:
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("этап 1 пройден", result.stdout)
        self.assertIn("qualification", result.stdout)
        self.assertIn("нет ФГОС", result.stdout)

    def test_missing_normative_file_fails(self) -> None:
        write(self.root / "syllabus" / "normative.yml", """\
documents:
  - id: fgos
    title: ФГОС
    file: syllabus/normative/fgos.txt
    provenance: repo
    checked: "2026-11-30"
""")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("файл не найден", result.stdout)

    def test_empty_normative_is_warning(self) -> None:
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("нет документов", result.stdout)

    def test_total_without_breakdown_passes(self) -> None:
        data = yaml.safe_load((self.root / "course.yaml").read_text(encoding="utf-8"))
        data["hours"] = {"total": 61}
        write(self.root / "course.yaml", yaml.safe_dump(data, allow_unicode=True))
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("без разбивки", result.stdout)

    def test_total_zero_fails(self) -> None:
        data = yaml.safe_load((self.root / "course.yaml").read_text(encoding="utf-8"))
        data["hours"]["total"] = 0
        write(self.root / "course.yaml", yaml.safe_dump(data, allow_unicode=True))
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("hours.total", result.stdout)

    def test_breakdown_mismatch_fails(self) -> None:
        data = yaml.safe_load((self.root / "course.yaml").read_text(encoding="utf-8"))
        data["hours"]["practice"] = 30
        write(self.root / "course.yaml", yaml.safe_dump(data, allow_unicode=True))
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("часы не сходятся", result.stdout)

    def test_git_is_allowed(self) -> None:
        (self.root / ".git").mkdir()
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_dist_is_error_when_fresh(self) -> None:
        (self.root / "dist").mkdir()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("dist", result.stdout)

    def test_dist_is_warning_after_plan(self) -> None:
        write(self.root / "plan.yml", "schema: 1\nsections:\n  - id: chapter-01\n")
        (self.root / "dist").mkdir()
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("dist/ есть", result.stdout)

    def test_placeholder_code_fails(self) -> None:
        self.write_course(code="МДК 00.00")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("заглушкой", result.stdout)

    def test_empty_required_field_fails(self) -> None:
        self.write_course(module="")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("пустое поле course.module", result.stdout)

    def test_invalid_slug_fails(self) -> None:
        self.write_course(repo_slug="МДК 01.03")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)

    def test_missing_normative_yml_fails(self) -> None:
        (self.root / "syllabus" / "normative.yml").unlink()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("syllabus/normative.yml", result.stdout)

    def test_pycache_and_env_fail(self) -> None:
        (self.root / "__pycache__").mkdir()
        write(self.root / ".env", "TOKEN=1\n")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("__pycache__", result.stdout)
        self.assertIn(".env", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [ ] **Step 2: Прогнать тест и увидеть провал**

Run:

```bash
python3 scripts/test_check_repo.py -v
```

Expected: FAIL — `check_repo.py` не понимает `--root`, старые проверки не совпадают с ожиданиями.

- [ ] **Step 3: Добавить `--root` и новые проверки в `check_repo.py`**

Изменить:

1. Импортировать `argparse`.
2. Ввести `DEFAULT_ROOT = Path(__file__).resolve().parent.parent` и `ROOT = DEFAULT_ROOT`.
3. В `REQUIRED_FILES` добавить `"syllabus/normative.yml"`.
4. В `check_clean` убрать `.git` из цикла; оставить только `dist`:

```python
def check_clean(fresh: bool) -> None:
    if (ROOT / "dist").exists():
        if fresh:
            error("в новом репозитории не должно быть dist/ — удалить")
        else:
            warn("dist/ есть — для собранного курса это нормально")
    for path in ROOT.rglob("__pycache__"):
        error(f"мусор сборки: {path.relative_to(ROOT)}")
        break
    if (ROOT / ".env").exists():
        error("в репозитории лежит .env — секреты не хранятся в git")
    for path in walk_files(SECRET_SCAN_SKIP):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if SECRETS.search(text):
            error(f"похоже на секрет: {path.relative_to(ROOT)}")
```

5. В `check_metadata` сделать `qualification` предупреждением:

```python
for field in ("code", "title", "specialty", "module", "repo_slug"):
    value = str(course.get(field, "")).strip()
    if not value:
        error(f"course.yaml: пустое поле course.{field}")
    elif value in PLACEHOLDERS:
        error(f"course.yaml: course.{field} остался заглушкой «{value}»")

qualification = str(course.get("qualification", "") or "").strip()
if not qualification or qualification in PLACEHOLDERS:
    warn("course.yaml: course.qualification не заполнено — понадобится к РП")
```

6. Ввести безопасный `as_int` и новую логику часов:

```python
def as_int(value, field: str) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        error(f"course.yaml: hours.{field} — не число: {value!r}")
        return 0


total = as_int(hours.get("total"), "total")
parts = sum(as_int(hours.get(key), key) for key in HOUR_KEYS)
if total <= 0:
    error("course.yaml: hours.total не заполнен")
elif parts and total != parts:
    breakdown = " + ".join(str(hours.get(key) or 0) for key in HOUR_KEYS)
    error(f"course.yaml: hours.total={total}, а сумма по видам = {parts} ({breakdown}) — "
          f"часы не сходятся")
elif not parts:
    warn("course.yaml: hours.total задан без разбивки — уточнить к РП/КТП")
```

7. Переписать `check_normative`:

```python
def check_normative() -> None:
    data = load_yaml("syllabus/normative.yml")
    documents = data.get("documents") or []
    if not documents:
        warn("syllabus/normative.yml: нет документов — к РП понадобятся ФГОС и учебный план")
        warn("нет ФГОС специальности — понадобится к РП")
        warn("нет учебного плана — понадобится к РП")
        return
    kinds: list[str] = []
    for doc in documents:
        rel = str(doc.get("file") or "")
        if not rel:
            error(f"normative.yml: у «{doc.get('id')}» нет file")
            continue
        if not rel.startswith("syllabus/normative/"):
            warn(f"normative.yml: путь «{rel}» указан не от корня репозитория")
        if not (ROOT / rel).exists():
            error(f"normative.yml: файл не найден — {rel}")
        kinds.append(rel.lower())
    joined = " ".join(kinds)
    if "fgos" not in joined:
        warn("нет ФГОС специальности — понадобится к РП")
    titles = " ".join(str(d.get("title", "")).lower() for d in documents)
    if "uchebny-plan" not in joined and not re.search(r"учебн\w*\s+план", titles):
        warn("нет учебного плана — понадобится к РП")
    if not (ROOT / "templates" / "rp-pm.docx").exists() and \
            not (ROOT / "templates" / "rp-ud.docx").exists():
        warn("нет шаблона РП — понадобится к РП")
```

8. В `main` разобрать `--root`:

```python
def main() -> int:
    global ROOT
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default="", help="корень проверяемого репозитория")
    args = ap.parse_args()
    if args.root:
        ROOT = Path(args.root).resolve()

    fresh = not (load_yaml("plan.yml").get("sections") or [])
    check_structure()
    check_clean(fresh)
    check_metadata()
    check_normative()
    ...
```

9. Обновить docstring: «Ворота этапа 1», без «этап 0».

- [ ] **Step 4: Прогнать тест и увидеть успех**

Run:

```bash
python3 scripts/test_check_repo.py -v
```

Expected: PASS, 14 tests.

- [ ] **Step 5: Прогнать ворота на шаблоне**

Run:

```bash
python3 scripts/check_repo.py
```

Expected: exit 1 — шаблон с заглушками `course.yaml`; ошибки только про заглушки и, возможно, `__pycache__`, без ошибок про ФГОС/учебный план.

- [ ] **Step 6: Коммит**

```bash
git add course-template/scripts/check_repo.py course-template/scripts/test_check_repo.py
git commit -m "feat: relax stage 1 repo gates and add tests"
```

---

## Task 3: `preflight.py` — вход перед РП

**Files:**
- Create: `course-template/scripts/test_preflight.py`
- Modify: `course-template/scripts/preflight.py`

**Interfaces:**
- Consumes: `course.yaml`, `syllabus/normative.yml`, `templates/rp-pm.docx`/`rp-ud.docx`, `--materials-repo`.
- Produces: CLI `python3 scripts/preflight.py [--root PATH] [--materials-repo PATH] [--write]`; exit 0 — к РП можно приступать, 1 — есть блокеры; `docs/preflight.md`.

- [ ] **Step 1: Написать падающий тест `scripts/test_preflight.py`**

```python
#!/usr/bin/env python3
"""Тесты входного контроля preflight.py: перед РП, не перед этапом 1."""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

GATE = Path(__file__).with_name("preflight.py")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class PreflightTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.materials = self.root / "materials"
        self.materials.mkdir()
        write(self.root / "course.yaml", yaml.safe_dump({
            "course": {
                "code": "МДК 01.03",
                "title": "Разработка мобильных приложений",
                "specialty": "09.02.07",
            }
        }, allow_unicode=True))
        write(self.root / "templates" / "rp-pm.docx", "docx")
        self.write_normative([])

    def write_normative(self, documents: list[dict]) -> None:
        write(self.root / "syllabus" / "normative.yml", yaml.safe_dump(
            {"documents": documents}, allow_unicode=True
        ))

    def add_doc(self, doc_id: str, title: str, file: str, **extra) -> dict:
        write(self.root / file, "x" * 600)
        doc = {
            "id": doc_id,
            "title": title,
            "file": file,
            "provenance": "repo",
            "checked": dt.date.today().isoformat(),
        }
        doc.update(extra)
        return doc

    def run_gate(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE), "--root", str(self.root),
             "--materials-repo", str(self.materials), *args],
            text=True,
            capture_output=True,
        )

    def test_no_documents_blocks_rp_and_writes_report(self) -> None:
        result = self.run_gate("--write")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("РП не начинается", result.stdout)
        report = (self.root / "docs" / "preflight.md").read_text(encoding="utf-8")
        self.assertIn("РП **не начинается**", report)

    def test_full_set_passes(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС 09.02.07", "syllabus/normative/fgos.txt"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("к РП можно приступать", result.stdout)

    def test_missing_listed_file_blocks(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС", "syllabus/normative/fgos.txt"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        (self.root / "syllabus" / "normative" / "fgos.txt").unlink()
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("не читается", result.stdout)

    def test_internet_without_url_warns(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС", "syllabus/normative/fgos.txt",
                         provenance="internet"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("URL не записан", result.stdout)

    def test_stale_date_warns(self) -> None:
        docs = [
            self.add_doc("fgos", "ФГОС", "syllabus/normative/fgos.txt",
                         checked="2020-01-01"),
            self.add_doc("uchebny-plan", "Учебный план", "syllabus/normative/uchebny-plan.docx"),
        ]
        self.write_normative(docs)
        result = self.run_gate()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("дней назад", result.stdout)

    def test_materials_repo_hint(self) -> None:
        write(self.materials / "Учебные планы" / "plan.docx", "docx")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("есть планы", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

- [ ] **Step 2: Прогнать тест и увидеть провал**

Run:

```bash
python3 scripts/test_preflight.py -v
```

Expected: FAIL — `preflight.py` не понимает `--root`/`--materials-repo`, текст про этап 1.

- [ ] **Step 3: Добавить флаги и переименовать тексты**

В `preflight.py`:

1. Оставить `ROOT`, `MATERIALS_REPO`, `STALE_DAYS`; `REPORT` вычислять в `main`, а не на импорте.
2. В `main` разобрать:

```python
ap.add_argument("--root", default="", help="корень репозитория курса")
ap.add_argument("--materials-repo", default=str(MATERIALS_REPO),
                help="локальная копия репозитория колледжа")
args = ap.parse_args()
if args.root:
    ROOT = Path(args.root).resolve()
MATERIALS_REPO = Path(args.materials_repo).resolve()
REPORT = ROOT / "docs" / "preflight.md"
```

3. Заменить тексты:

| Было | Стало |
|---|---|
| «Входной контроль перед этапом 1» | «Входной контроль перед рабочей программой (РП)» |
| «Что нужно к этапу 1» | «Что нужно к РП» |
| «Этап 1 **не начинается**» | «РП **не начинается**» |
| «Этап 1 можно начинать» | «К РП можно приступать» |
| `PREFLIGHT: этап 1 не начинается...` | `PREFLIGHT: РП не начинается...` |
| `PREFLIGHT: этап 1 можно начинать...` | `PREFLIGHT: к РП можно приступать...` |

4. `global ROOT, MATERIALS_REPO, REPORT` в `main`; `REPORT` не использовать вне `main`.

- [ ] **Step 4: Прогнать тест и увидеть успех**

Run:

```bash
python3 scripts/test_preflight.py -v
```

Expected: PASS, 6 tests.

- [ ] **Step 5: Прогнать на шаблоне**

Run:

```bash
python3 scripts/preflight.py
```

Expected: exit 1, «РП не начинается», в списке нет ФГОС и учебного плана.

- [ ] **Step 6: Коммит**

```bash
git add course-template/scripts/preflight.py course-template/scripts/test_preflight.py
git commit -m "fix: make preflight the gate before the working program"
```

---

## Task 4: Скилл `init-course-repository` и архитектор

**Files:**
- Modify: `course-template/.agents/skills/init-course-repository/SKILL.md`
- Modify: `course-template/.opencode/agents/course-architect-agent.md`

**Interfaces:**
- Consumes: дизайн, раздел 5.1.1 (форма) и 5.2 (действия).
- Produces: скилл с одной формой; агент, который вызывает `question`, не спрашивает группу на этапе 1 и запускает `preflight.py` перед РП.

- [ ] **Step 1: Переписать вход скилла**

Таблица «Вход»:

| Параметр | Обязателен | Пример |
|---|---|---|
| Тип | да | `МДК`, `УД` |
| Код специальности | да | `09.02.07` |
| Модуль | да | `ПМ.01 Разработка модулей ПО`; для УД — `УД` |
| МДК / предмет | да | `МДК 01.03 Разработка мобильных приложений` |
| Часы | да | `61 = 25 + 36` |
| Квалификация | нет | `администратор баз данных` |
| Стек | нет | `C#, .NET MAUI, SQLite` |
| Путь репозитория | нет | `~/bb-workspace/mdk0103` |
| Группа, курс, семестр, год, преподаватель | нет — этап 2 | `ИБ-243` |

- [ ] **Step 2: Добавить раздел «Форма сбора данных»**

Вставить таблицу из дизайна 5.1.1: 8 вопросов (`Тип`, `Специальность`, `Модуль`, `МДК/УД`, `Часы`, `Квалификация`, `Стек`, `Путь`) с вариантами и обязательностью. Добавить правила:

- один вызов `question` с массивом всех вопросов;
- свободные поля — через «Другое» и пользовательский ответ;
- пустое обязательное — переспросить только его;
- после формы — сводка и вопрос «Создать репозиторий?»;
- файлы создаются только после «Да, создать»;
- если `question` недоступен — напечатать форму списком и остановиться;
- группу, курс, семестр, год, преподавателя не спрашивать.

- [ ] **Step 3: Переписать порядок скилла**

1. Собрать данные одной формой.
2. Проверить вход; переспросить только пустое обязательное.
3. Показать `repo_slug`, сводку и путь. `repo_slug`: `МДК 01.03` → `mdk0103`, `УД «Информатика»` → `ud-informatika`; нижний регистр, кириллицу транслитерировать, пробелы и знаки препинания убрать или заменить дефисом.
4. Создать каталог; существующий не перезаписывать.
5. Скопировать шаблон без `.git`, `dist`, `__pycache__`.
6. Заполнить `course.yaml` только из ответов.
7. Проверить нормативку: в очищенном шаблоне три локальных акта; ФГОС/профстандарт не добавлять.
8. Сбросить `plan.yml` до `schema: 1`, `sections: []`.
9. Записать минимальный `README.md`.
10. Записать `docs/init-report.md`.
11. `git init` и первый коммит; push не делать.
12. Запустить `check_repo.py`.

- [ ] **Step 4: Обновить проверки и запреты скилла**

В разделе «Проверки» убрать требование ФГОС и учебного плана. Написать: `check_repo.py` проверяет структуру, обязательные поля, часы, чистоту; ФГОС/план — предупреждения; `preflight.py` перед РП — жёсткий вход. В «Запретах» добавить «не создавать файлы до подтверждения» и «не спрашивать группу на этапе 1».

- [ ] **Step 5: Исправить `course-architect-agent.md`**

1. Заменить блок «Перед этапом 1 запусти `python3 scripts/preflight.py --write`» на «Перед РП запусти `python3 scripts/preflight.py --write`».
2. В «Порядок работы» шаг 2: «На этапе 1 задай все вопросы одной формой `question`; не создавай файлы до подтверждения сводки. Группу, курс, семестр, год и преподавателя на этапе 1 не спрашивай».
3. В «Нормативных правилах»: «Нет ФГОС, учебного плана или шаблона — нет РП. Остановись» вместо «нет документа — остановись на этапе 1».
4. Оставить явную модель `opencode-go/deepseek-v4.1-flash`.

- [ ] **Step 6: Проверить агентов и форму**

Run:

```bash
python3 scripts/check_agents.py --expect opencode-go/deepseek-v4.1-flash
grep -n "Перед РП" .opencode/agents/course-architect-agent.md
grep -n "одной формой" .agents/skills/init-course-repository/SKILL.md
```

Expected: exit 0; обе строки найдены.

- [ ] **Step 7: Коммит**

```bash
git add course-template/.agents/skills/init-course-repository/SKILL.md \
        course-template/.opencode/agents/course-architect-agent.md
git commit -m "feat: collect stage 1 data with one interactive form"
```

---

## Task 5: Данные шаблона и шаблоны документов

**Files:**
- Modify: `course-template/course.yaml`, `course-template/plan.yml`, `course-template/templates/README.md`.

**Interfaces:**
- Consumes: очищенный шаблон из Task 1.
- Produces: `course.yaml` с комментариями этапа 1; `plan.yml` без примера; `templates/README.md` без `.doc` и `presentation-board`.

- [ ] **Step 1: Добавить комментарии в `course.yaml`**

Над `course:`:

```yaml
# Этап 1: обязательны code, title, specialty, module, repo_slug.
# qualification, stack, group, year, study_year, semester, teacher можно
# оставить пустыми — check_repo.py предупредит, а не остановит.
# hours.total > 0; если задана разбивка, сумма должна сходиться.
```

- [ ] **Step 2: Сократить `plan.yml`**

Оставить:

```yaml
# Манифест занятий. До этапа 4 остаётся пустым: его собирает
# build-course-plan из ktp.yml и заготовок. Руками не править.
schema: 1
sections: []
```

Удалить пример `course`, `hours`, `outcomes`, пример раздела и упоминание `course-planner-agent`.

- [ ] **Step 3: Почистить `templates/README.md`**

Убрать строки про `rp-pm.doc`, `rp-ud.doc`, `presentation-board/` и команду конвертации `.doc`. Оставить таблицу: `rp-pm.docx`, `rp-ud.docx`, `ktp.docx`, `titlepage.md`, `presentation/`.

- [ ] **Step 4: Проверить YAML и ссылки**

Run:

```bash
python3 - <<'PY'
import yaml
for name in ("course.yaml", "plan.yml", "syllabus/normative.yml"):
    yaml.safe_load(open(name, encoding="utf-8"))
    print(name, "ok")
PY
grep -RIn "fgos-09.02.07\|profstandard-06.011\|rp-pm.doc\|rp-ud.doc\|presentation-board" . \
  --exclude-dir=.git --exclude-dir=__pycache__
```

Expected: YAML ok; grep не находит удалённых файлов.

- [ ] **Step 5: Коммит**

```bash
git add course-template/course.yaml course-template/plan.yml \
        course-template/templates/README.md
git commit -m "docs: describe stage 1 fields in course data"
```

---

## Task 6: Документы без мёртвых ссылок

**Files:**
- Modify: `course-template/README.md`, `TOOLING.md`, `AGENTS.md`, `docs/pipeline.md`, `docs/architecture.md`, `docs/writing-style.md`, `.agents/skills/_shared/course-contract.md`, `.agents/skills/write-deep-lecture/SKILL.md`, `.agents/skills/write-guided-practice/SKILL.md`.

**Interfaces:**
- Consumes: очищенное дерево и новые ворота.
- Produces: документация, которая описывает 3 агента, 11 скиллов, одну форму и `preflight.py` перед РП.

- [ ] **Step 1: Переписать `README.md`**

Сократить до ≤60 строк:

1. Что это: шаблон репозитория предмета СПО.
2. Старт: `course-architect-agent` → `init-course-repository`; одна форма; 5 обязательных входов (тип, специальность, модуль, МДК/УД, часы).
3. Что появляется: `course.yaml`, `docs/init-report.md`, структура.
4. Короткая структура каталогов.
5. Ворота: `check_repo.py` — этап 1; `preflight.py` — перед РП; CI — тесты и сборка.
6. Команды: `pipeline.py next`, `status`, `run --yes`.

Удалить ссылки на `model-profiles`, `set_agents_model`, `model-portability`, `course-planner-agent`, `umk-agent`, `presenter-agent`, `student-agent`, `generate_lecture_pptx.py`, `presentation-board/`, `competency-matrix.md`, `create-practice`, `write-lecture`.

- [ ] **Step 2: Сократить `TOOLING.md`**

Удалить раздел 2 «Стек приложения» и раздел 6 «Ограничения текущей машины». В разделе 3 оставить таблицу трёх агентов, убрать `model-profiles` и перечисление моделей. В правиле 3 заменить `docs/tooling-decisions/YYYY-MM-DD-<tool>.md` на «создать запись при первом пилоте».

- [ ] **Step 3: Обновить `AGENTS.md`**

1. В структуре пометить `competency-matrix.md` как «создаётся `create-rp` на этапе РП»; строку из описания структуры не удалять.
2. Удалить абзац про `model-profiles`, `set_agents_model`, `model-portability`; оставить явную модель и `check_agents.py`.
3. Ворота этапа 1: структура, `course.yaml`, часы, секреты; нормативка — предупреждения.
4. Входной контроль — перед РП, не перед этапом 1.
5. Убрать `eval.py` и `cost.py` из команд; добавить `test_check_repo.py`, `test_preflight.py`.
6. Добавить: «На этапе 1 все вопросы задаются одной формой `question`».

- [ ] **Step 4: Обновить `docs/pipeline.md`**

1. Раздел «Модели агентов» (41-56): убрать предложение про `model-profiles`; оставить таблицу и `check_agents.py`.
2. Раздел «Входной контроль перед этапом 1» (58-78) переименовать в «Входной контроль перед РП»; заменить «этап 1 не начинается» на «РП не начинается».
3. В таблице этапов (93) у строки 1: вход — тип, специальность, модуль, МДК/УД, часы, шаблон; ворота — `check_repo.py`: структура, `course.yaml`, часы, секреты; нормативка — предупреждения.
4. Убрать `eval.py` (189) и раздел «Замеры и деньги» (240-255).
5. Удалить раздел «Что не входит в начальный контур» (330): материалы, презентации и сайт уже этапы 5–7.

- [ ] **Step 5: Сократить `docs/architecture.md`**

Заменить этап 1 (54-58): вход — тип, специальность, модуль, МДК/УД, часы; данные — одна форма `question`; группа, курс, семестр, преподаватель, стек — позже. Сократить документ до карты: принцип, два контура, таблица этапов.

- [ ] **Step 6: Починить остальные ссылки**

1. `docs/writing-style.md` строка 4: `write-lecture` → `write-deep-lecture`, `create-practice` → `write-guided-practice`.
2. `course-contract.md`:
   - строка 35: `competency-matrix.md` — пометить «создаётся `create-rp`»;
   - строка 89: то же;
   - строка 94: `templates/rp-pm.docx`, `templates/rp-ud.docx`, `templates/ktp.docx`.
3. `write-deep-lecture/SKILL.md` строка 3 и `write-guided-practice/SKILL.md` строка 3: убрать «вместо `write-lecture`/`create-practice`».

- [ ] **Step 7: Проверить мёртвые ссылки**

Run:

```bash
grep -RIn "model-profiles\|model-portability\|set_agents_model\|course-planner-agent\|umk-agent\|presenter-agent\|student-agent\|generate_lecture_pptx\|presentation-board\|write-lecture\|create-practice\|eval.py\|cost.py" . \
  --exclude-dir=.git --exclude-dir=__pycache__
```

Expected: нет вывода.

Затем:

```bash
python3 scripts/check_docs_drift.py --root .
python3 scripts/check_agents.py --expect opencode-go/deepseek-v4.1-flash
```

Expected: exit 0.

- [ ] **Step 8: Коммит**

```bash
git add course-template/README.md course-template/TOOLING.md course-template/AGENTS.md \
        course-template/docs/pipeline.md course-template/docs/architecture.md \
        course-template/docs/writing-style.md \
        course-template/.agents/skills/_shared/course-contract.md \
        course-template/.agents/skills/write-deep-lecture/SKILL.md \
        course-template/.agents/skills/write-guided-practice/SKILL.md
git commit -m "docs: align course docs with the simplified stage 1"
```

---

## Task 7: CI под новый этап 1

**Files:**
- Modify: `course-template/.github/workflows/quality.yml`.

**Interfaces:**
- Consumes: `test_check_repo.py`, `test_preflight.py`, `preflight.py`, `check_ktp.py`.
- Produces: CI, который не падает на stage-1 репозитории без ФГОС и РП.

- [ ] **Step 1: Добавить новые тесты в Gate tests**

В список (строки 19-25) добавить:

```yaml
          python scripts/test_check_repo.py
          python scripts/test_preflight.py
```

- [ ] **Step 2: Переписать preflight job**

Комментарий и шаг:

```yaml
  # Входной контроль перед РП: ФГОС, учебный план и шаблон РП нужны
  # к рабочей программе, а не к этапу 1.
  preflight:
    ...
      - name: Input check before RP
        run: |
          if grep -q '^course:' syllabus/rp.yml; then
            python scripts/preflight.py
          else
            echo "РП ещё нет — входной контроль пропущен"
          fi
      - name: KTP matches RP
        run: |
          if grep -q '^course:' syllabus/rp.yml; then
            python scripts/check_ktp.py
          else
            echo "РП ещё нет — сверка КТП пропущена"
          fi
      - name: Repository gates of stage 1
        run: |
          if grep -q 'mdk0000' course.yaml; then
            echo "Шаблон — ворота этапа 1 пропущены"
          else
            python scripts/check_repo.py
          fi
```

- [ ] **Step 3: Проверить YAML и отсутствие eval/cost**

Run:

```bash
python3 - <<'PY'
import yaml
yaml.safe_load(open(".github/workflows/quality.yml", encoding="utf-8"))
print("quality.yml ok")
PY
grep -n "eval.py\|cost.py" .github/workflows/quality.yml || true
```

Expected: YAML ok; grep пуст.

- [ ] **Step 4: Коммит**

```bash
git add course-template/.github/workflows/quality.yml
git commit -m "ci: run preflight before the working program"
```

---

## Task 8: Приёмка этапа 1

**Files:** нет; проверка.

**Interfaces:**
- Consumes: очищенный шаблон, новые `check_repo.py` и `preflight.py`, тесты, CI.
- Produces: доказательство, что минимальный вход проходит этап 1 и упирается в `preflight.py` перед РП.

- [ ] **Step 1: Собрать временный репозиторий из шаблона**

```bash
tmp=$(mktemp -d)
cp -a course-template "$tmp/course"
rm -rf "$tmp/course/.git" "$tmp/course/dist"
```

- [ ] **Step 2: Заполнить минимальный `course.yaml`**

```bash
cat > "$tmp/course/course.yaml" <<'YAML'
course:
  code: "МДК 01.03"
  title: "Разработка мобильных приложений"
  specialty: "09.02.07"
  module: "ПМ.01 Разработка модулей ПО"
  repo_slug: "mdk0103"
  stack: []
hours:
  total: 61
  theory: 25
  practice: 36
YAML
```

- [ ] **Step 3: Прогнать ворота этапа 1**

```bash
cd "$tmp/course"
python3 scripts/check_repo.py
```

Expected: exit 0; предупреждения про `qualification`, `stack`, `group`, ФГОС и учебный план; сообщение «этап 1 пройден».

- [ ] **Step 4: Проверить следующий этап и preflight**

```bash
python3 scripts/pipeline.py next
python3 scripts/preflight.py
```

Expected: `next` — этап 2 (РП, нет `syllabus/rp.md`); `preflight.py` — exit 1, «РП не начинается».

- [ ] **Step 5: Проверить `.git`**

```bash
mkdir .git
python3 scripts/check_repo.py
```

Expected: exit 0; `.git` не считается мусором.

- [ ] **Step 6: Прогнать все тесты**

```bash
python3 scripts/test_check_repo.py
python3 scripts/test_preflight.py
python3 scripts/test_docs_drift.py
python3 scripts/test_pipeline_state.py
python3 scripts/test_check_materials.py
python3 scripts/test_exec_examples.py
python3 scripts/test_presentation_visual.py
```

Expected: все PASS.

- [ ] **Step 7: Проверить документацию и агентов**

Вернуться в репозиторий колледжа и проверить шаблон:

```bash
cd /home/user1/bb-workspace/college
python3 course-template/scripts/check_docs_drift.py --root course-template
cd course-template
python3 scripts/check_agents.py --expect opencode-go/deepseek-v4.1-flash
cd ..
git status --short
```

Expected: гейты 0; в `git status` только ожидаемые изменения плана/шаблона.

- [ ] **Step 8: Убрать временный репозиторий и закоммитить итог**

```bash
rm -rf "$tmp"
git add course-template docs/superpowers
git commit -m "test: verify stage 1 acceptance path"
```
