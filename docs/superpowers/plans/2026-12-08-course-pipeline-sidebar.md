# Course Pipeline Sidebar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Добавить в `pipeline.py` read-only снимок пайплайна `state --json` и собрать BB-плагин с живой панелью этапов 0–6 в футере сайдбара.

**Architecture:** Python остаётся единственным источником правды: `state --json` собирает этапы, текущий target, ворота, артефакты, отчёты, журнал, блокировку и транзиентный `docs/pipeline-run.json`. Тонкий сервер плагина вызывает команду в каталоге курса и отдаёт снимок по RPC; React-панель опрашивает его раз в 2 секунды и рисует список этапов, детали и историю.

**Tech Stack:** Python 3.10+ (stdlib + PyYAML), unittest, TypeScript, React, `@get-bb/plugin-sdk`, zod, BB 0.51.

**Spec:** `docs/superpowers/specs/2026-12-08-course-pipeline-sidebar-design.md`

## Global Constraints

- `state` и `state --json` ничего не пишут и не запускают агентов; единственный транзиентный файл — `docs/pipeline-run.json`, его пишет только `run`.
- `state --json` печатает в stdout ровно один JSON-объект; предупреждения — в stderr.
- Схема снимка — `schema: 1`, ровно 7 этапов, статусы `done|running|current|failed|pending|blocked`.
- Готовность этапов 0–6 считается существующими `repo_ready/stage1_ready/stage2_ready/stage3_ready/material_target/stage5_ready/stage6_ready`; новые правила не вводятся.
- Блокировка активна только по последнему событию журнала: `blocked` без более позднего `result ok:true`.
- `run` отказывается стартовать при живом `docs/pipeline-run.json` (код 2) и удаляет файл в `finally`.
- Проверка pid кроссплатформенная: POSIX `os.kill(pid, 0)`, Windows `tasklist /FI "PID eq N" /NH`, неизвестная платформа — свежесть `updated_at` до 2 часов.
- Журнал читается хвостом не более 256 КБ; полный файл в память не грузится.
- Плагин не пишет в репозиторий курса; путь курса определяется: явный `coursePath` → `environmentPath` треда → последний выбранный → `no_course`.
- UI на русском, компактный для узкого сайдбара, максимум `70vh` со скроллом.
- Кнопка футера — disclosure `id: "pipeline"`, `label: "Пайплайн"`, `icon: "Workflow"`.
- Опрос панели — 2 секунды, таймаут `state` — 5 секунд, кеш сервера — 1 секунда.
- Новых Python-зависимостей нет; в плагине допустимы только `zod` и `yaml`.
- Секреты и персональные данные в плагин и журнал не попадают.

## Review Focus

1. Пустой или битый `plan.yml` — `state --json` всё равно возвращает валидный JSON и показывает этап 3, а не текст/трейсбек.
2. Мёртвый pid в `pipeline-run.json` — панель показывает «прогон прерван», а не вечное «выполняется».
3. Старый `pipeline.py` без команды `state` — плагин показывает баннер «обновите скрипт», а не бесконечную ошибку.
4. Журнал на несколько мегабайт — читается только хвост, панель не зависает.
5. Windows-пути, отсутствующие файлы и нечитаемый `course.yaml` — артефакты показываются как `exists:false`, команда не падает.

---

### Task 1: Снимок этапов и `state --json`

**Files:**
- Modify: `course-template/scripts/pipeline.py`
- Modify: `course-template/scripts/test_pipeline_state.py`

**Interfaces:**
- Consumes: существующие `load`, `iter_lessons`, `lesson_state`, `recheck_count`, `locate_target`, `material_target`, `repo_ready`, `stage1_ready`, `stage2_ready`, `stage3_ready`, `stage5_ready`, `stage6_ready`, `latest_report`, `report_return_to`, `read_frontmatter`, `file_sha`, `STAGE_TITLES`, `STAGE_KEYS`, `BLOCKING_STATES`.
- Produces:
  - `collect_status_rows(plan: dict, include_file: bool = False) -> list[dict]`
  - `stage_done(stage: int) -> bool`
  - `course_payload() -> dict`
  - `stage_artifact_paths(stage: int, target: Target | None) -> list[str]`
  - `artifact_payloads(paths: list[str]) -> list[dict]`
  - `report_payload(path: Path | None) -> dict | None`
  - `latest_stage_report(stem: str) -> Path | None`
  - `stage_report_path(stage: int, target: Target | None) -> Path | None`
  - `target_payload(target: Target | None, attempts: int = 0) -> dict | None`
  - `lessons_payload(plan: dict) -> list[dict]`
  - `lessons_summary(rows: list[dict]) -> dict`
  - `stage_status(stage: int, current: Target | None, run: dict | None = None, blocked: dict | None = None, failed: bool = False) -> str`
  - `stage_payloads(current: Target | None, rows: list[dict], run: dict | None = None, blocked: dict | None = None, failed_stages: set[int] | None = None) -> list[dict]`
  - `state_snapshot() -> dict`
  - `state_command(as_json: bool) -> int`

- [ ] **Step 1: Написать падающие тесты снимка**

Добавить в `course-template/scripts/test_pipeline_state.py`:

```python
def test_state_json_without_plan_is_valid(self):
    r = Repo()
    (r.root / "plan.yml").unlink()
    p = r.run("state", "--json")
    self.assertEqual(p.returncode, 0, p.stderr)
    data = json.loads(p.stdout)
    self.assertEqual(data["schema"], 1)
    self.assertEqual(data["stages_total"], 7)
    self.assertEqual(data["stages_done"], 0)
    self.assertEqual(data["current"]["stage"], 0)
    self.assertEqual(data["current"]["key"], "repo")
    self.assertEqual([s["stage"] for s in data["stages"]], list(range(7)))

def test_state_matches_next_target(self):
    r = Repo()
    nxt = r.run("next")
    data = json.loads(r.run("state", "--json").stdout)
    self.assertIn("Следующий шаг: этап 4", nxt.stdout)
    self.assertEqual(data["current"]["stage"], 4)
    self.assertEqual(data["current"]["key"], "1-l1")
    self.assertEqual(data["current"]["agent"], "lecturer-agent")
    self.assertEqual(data["current"]["skill"], "write-deep-lecture")

def test_state_lessons_and_stage_statuses(self):
    r = Repo()
    data = json.loads(r.run("state", "--json").stdout)
    stage3 = data["stages"][3]
    stage4 = data["stages"][4]
    stage5 = data["stages"][5]
    self.assertEqual(stage3["status"], "done")
    self.assertEqual(stage4["status"], "current")
    self.assertEqual(stage5["status"], "pending")
    self.assertEqual(data["lessons_summary"]["total"], 2)
    self.assertEqual(data["lessons_summary"]["by_state"]["draft"], 1)
    self.assertEqual(data["lessons_summary"]["by_state"]["planned"], 1)
    self.assertEqual(len(stage4["lessons"]), 2)
    self.assertEqual(stage4["lessons"][0]["file"], "course/chapter-01/lecture-01.md")

def test_state_artifacts_report_and_rework(self):
    r = Repo()
    r.write("docs/1-l1-review-1.md", report("после исправлений", "course/chapter-01/lecture-01.md",
                                             sha(LESSON), return_to="1-l1"))
    data = json.loads(r.run("state", "--json").stdout)
    stage3 = data["stages"][3]
    self.assertTrue(any(a["path"] == "plan.yml" and a["exists"] for a in stage3["artifacts"]))
    self.assertTrue(any(a["path"] == "docs/plan-review.md" and a["exists"] for a in stage3["artifacts"]))
    stage4 = data["stages"][4]
    self.assertEqual(stage4["report"]["path"], "docs/1-l1-review-1.md")
    self.assertEqual(stage4["report"]["verdict"], "после исправлений")
    self.assertEqual(stage4["report"]["return_to"], "1-l1")
    stage5 = data["stages"][5]
    self.assertTrue(any(a["path"] == "dist/umk/umk.md" and not a["exists"]
                        for a in stage5["artifacts"]))

def test_state_is_read_only(self):
    r = Repo()
    before = sorted(str(p.relative_to(r.root)) for p in r.root.rglob("*"))
    p = r.run("state", "--json")
    after = sorted(str(p.relative_to(r.root)) for p in r.root.rglob("*"))
    self.assertEqual(p.returncode, 0, p.stderr)
    self.assertEqual(before, after)

def test_state_tolerates_broken_course_yaml(self):
    r = Repo()
    r.write("course.yaml", "code: [unclosed\n")
    p = r.run("state", "--json")
    self.assertEqual(p.returncode, 0, p.stderr)
    data = json.loads(p.stdout)
    self.assertEqual(data["course"]["code"], "")
    self.assertEqual(data["course"]["slug"], r.root.name)
```

В тесте достаточно удалить `plan.yml` после создания `Repo()`: пустой план
перекрывает `docs/plan-review.md`, и `locate_target` возвращает этап 0.
Существующие тесты не меняются.

- [ ] **Step 2: Убедиться, что тесты падают**

Run: `cd course-template && python3 scripts/test_pipeline_state.py`
Expected: FAIL — `state` неизвестная команда, JSON не парсится.

- [ ] **Step 3: Реализовать сборку снимка**

В `course-template/scripts/pipeline.py`:

1. Вынести тело `status()` в `collect_status_rows(plan, include_file=False)`:
   строки те же (`id,state,kind,title,rework,reason`), при `include_file=True`
   добавить `"file": file`. `status()` использует результат, считает `counts`
   из строк и печатает как раньше.
2. `stage_done(stage)`: `0→repo_ready()`, `1→stage1_ready()`, `2→stage2_ready()`,
   `3→stage3_ready()`, `4→ bool(plan sections) and stage3_ready() and material_target() is None`,
   `5→stage5_ready()`, `6→stage6_ready()`.
3. `course_payload()`: читает `course.yaml` через `load`, возвращает
   `{"slug": repo_slug или имя каталога, "code", "title", "group"}`;
   отсутствующие поля — пустые строки, не падать.
4. `stage_artifact_paths`: статическая карта:
   - 0: `course.yaml`, `AGENTS.md`, `syllabus/normative.yml`
   - 1: `syllabus/rp.md`, `syllabus/rp.yml`
   - 2: `ktp.md`, `ktp.yml`
   - 3: `plan.yml`, `docs/plan-review.md`
   - 4: `target.object` (если есть), `docs/<target.report_stem>-review*.md` не добавлять — отчёт отдельно
   - 5: `dist/umk/umk.md`
   - 6: `dist/site/index.html`
5. `artifact_payloads`: для каждого пути `{"path", "exists", "sha": "sha256:<hex>"|None,
   "updated_at": ISO mtime|None}`; нечитаемый файл → `exists:false`, без исключения.
6. `report_payload`: путь относительно `ROOT`, плюс `verdict`, `reviewer`,
   `object_sha`, `rework`, `return_to` из `read_frontmatter`; нет файла → `None`.
7. `stage_report_path`: 1→`latest_stage_report("rp")`, 2→`latest_stage_report("ktp")`,
   3→`docs/plan-review.md` если есть, 4→`latest_report(current)` (только при `current`),
   5→`latest_stage_report("umk")`, иначе `None`. `latest_stage_report(stem)` —
   последний элемент `find_reports(stem)`, иначе `None`.
8. `target_payload`: поля `stage,key,title,reason,agent,skill,object,kind,rubric,
   gates,review,student,return_to,rework,attempts`; `return_to=report_return_to(target)`,
   `rework=recheck_count(Path(target.object).stem)` для этапа 4, иначе 0.
9. `lessons_payload(plan)`: строки `collect_status_rows(plan, True)` + `file`;
   `lessons_summary`: `total`, `reviewed` (state in `reviewed,ready`), `blocking`
   (state in `BLOCKING_STATES`), `by_state` только ненулевые.
10. `stage_status`: порядок `blocked → done → running → failed → current → pending`.
    `done` + активный прогон этого этапа → `running`; `done` без прогона → `done`.
11. `stage_payloads`: для каждого этапа `stage,key,title,status,reason,agent,skill,
    gates,artifacts,report,lessons`. Target этапа: `current` для 4, иначе
    `target_for_stage(stage)` (обернуть в `try/except ValueError` → `None`).
    `gates` пока `[{"command": cmd, "status": "unknown", "code": None, "at": None,
    "duration_s": None}]` из `target.gates`; `artifacts` из
    `stage_artifact_paths(stage, target)`; `report` из `stage_report_path`.
    `lessons` только для этапа 4; `reason` — `target.reason` для current/running/failed,
    иначе пустая строка.
12. `state_snapshot`: собрать `schema:1, generated_at, root, course, stages_total:7,
    stages_done` (число `done`), `current`, `stages`, `lessons_summary`,
    `run: None`, `blocked` с `active:false` и пустыми полями,
    `history: {"attempts": []}`.
13. `state_command`: `--json` → `json.dumps(snapshot, ensure_ascii=False, indent=2)`,
    `ERRORS` — в stderr; без флага — короткая сводка `STATE: этап N — title`,
    `Пройдено: X из 7`, `Текущий: ...`, `Прогон: ...`, `Блокировка: ...`.
14. В `main()` добавить `state` в usage (`check|status|audit|next|run|state|sha`)
    и dispatch: `return state_command(opts.get("json", False))`.

- [ ] **Step 4: Прогнать тесты**

Run: `cd course-template && python3 scripts/test_pipeline_state.py`
Expected: PASS, включая 5 новых тестов.

- [ ] **Step 5: Commit**

```bash
git add course-template/scripts/pipeline.py course-template/scripts/test_pipeline_state.py
git commit -m "feat: add read-only pipeline state snapshot"
```

---

### Task 2: Живой прогон, история и блокировка в `state`

**Files:**
- Modify: `course-template/scripts/pipeline.py`
- Modify: `course-template/scripts/test_pipeline_state.py`
- Modify: `course-template/.gitignore`

**Interfaces:**
- Consumes: `state_snapshot`, `journal`, `write_blocked`, `execute_gates`, `run_pipeline`, `report_return_to`, `recheck_count`.
- Produces:
  - `RUN_STATE = "docs/pipeline-run.json"`
  - `pid_alive(pid: int) -> bool`
  - `read_run_state() -> dict | None`
  - `write_run_state(**fields: Any) -> None`
  - `clear_run_state() -> None`
  - `journal_tail(max_bytes: int = 262144) -> list[dict]`
  - `build_history(records: list[dict]) -> list[dict]`
  - `read_blocked(records: list[dict]) -> dict`
  - `target_attempts(key: str, records: list[dict]) -> int`
  - `stage_failed(stage: int, key: str, records: list[dict]) -> bool`
  - `execute_gates(target: Target, timeout: int = 3600, on_gate: Callable[[int, int, str], None] | None = None, attempt: int | None = None) -> tuple[bool, str]`

- [ ] **Step 1: Написать падающие тесты**

```python
def test_state_shows_live_run(self):
    r = Repo()
    r.write("docs/pipeline-run.json", json.dumps({
        "schema": 1, "pid": os.getpid(), "started_at": "2026-12-08T10:00:00",
        "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "stage": 4, "key": "1-l1", "attempt": 2, "max_attempts": 3,
        "phase": "agent", "agent": "lecturer-agent", "skill": "write-deep-lecture",
    }))
    data = json.loads(r.run("state", "--json").stdout)
    self.assertTrue(data["run"]["active"])
    self.assertFalse(data["run"]["stale"])
    self.assertEqual(data["run"]["phase"], "agent")
    self.assertEqual(data["stages"][4]["status"], "running")

def test_state_stale_run_after_dead_pid(self):
    r = Repo()
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    r.write("docs/pipeline-run.json", json.dumps({
        "schema": 1, "pid": p.pid, "started_at": "2026-12-08T10:00:00",
        "updated_at": "2026-12-08T10:00:01", "stage": 4, "key": "1-l1",
        "attempt": 1, "max_attempts": 3, "phase": "gates",
    }))
    data = json.loads(r.run("state", "--json").stdout)
    self.assertFalse(data["run"]["active"])
    self.assertTrue(data["run"]["stale"])

def test_state_history_from_journal(self):
    r = Repo()
    records = [
        {"at": "2026-12-08T10:00:00", "event": "agent", "target": "1-l1", "stage": 4,
         "attempt": 1, "agent": "lecturer-agent", "skill": "write-deep-lecture",
         "code": 0, "duration_s": 12.5},
        {"at": "2026-12-08T10:00:13", "event": "gate", "target": "1-l1", "stage": 4,
         "command": "python3 scripts/check_materials.py .", "code": 1, "duration_s": 2.0},
        {"at": "2026-12-08T10:00:15", "event": "gates", "target": "1-l1", "stage": 4,
         "attempt": 1, "ok": False},
        {"at": "2026-12-08T10:00:15", "event": "result", "target": "1-l1", "stage": 4,
         "attempt": 1, "ok": False, "reason": "ворота этапа не пройдены",
         "return_to": "1-l1"},
    ]
    r.write("docs/pipeline-runs.jsonl", "\n".join(json.dumps(x, ensure_ascii=False) for x in records) + "\n")
    data = json.loads(r.run("state", "--json").stdout)
    attempt = data["history"]["attempts"][0]
    self.assertEqual(attempt["stage"], 4)
    self.assertEqual(attempt["attempt"], 1)
    self.assertEqual(attempt["agent"], "lecturer-agent")
    self.assertEqual(attempt["gates"][0]["code"], 1)
    self.assertFalse(attempt["gates_ok"])
    self.assertEqual(attempt["return_to"], "1-l1")

def test_blocked_active_until_successful_result(self):
    r = Repo()
    r.write("docs/pipeline-blocked.md",
            "## 2026-12-08 10:00 — 1-l1\n\n- Этап: 4\n"
            "- Артефакт: `course/chapter-01/lecture-01.md`\n"
            "- Попыток: 3\n- Причина: ворота не пройдены\n")
    r.write("docs/pipeline-runs.jsonl",
            json.dumps({"at": "2026-12-08T10:00:00", "event": "blocked",
                        "target": "1-l1", "stage": 4, "attempts": 3,
                        "reason": "ворота не пройдены", "return_to": "1-l1"}) + "\n")
    data = json.loads(r.run("state", "--json").stdout)
    self.assertTrue(data["blocked"]["active"])
    self.assertEqual(data["blocked"]["stage"], 4)
    self.assertEqual(data["stages"][4]["status"], "blocked")

    with open(r.root / "docs/pipeline-runs.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": "2026-12-08T11:00:00", "event": "result",
                             "target": "1-l1", "stage": 4, "attempt": 1,
                             "ok": True, "reason": ""}) + "\n")
    data = json.loads(r.run("state", "--json").stdout)
    self.assertFalse(data["blocked"]["active"])

def test_state_reads_only_journal_tail(self):
    r = Repo()
    noise = "\n".join(json.dumps({"event": "noise", "pad": "x" * 200}) for _ in range(2000))
    last = json.dumps({"at": "2026-12-08T10:00:00", "event": "agent",
                       "target": "1-l1", "stage": 4, "attempt": 1,
                       "agent": "lecturer-agent", "code": 0, "duration_s": 1.0})
    r.write("docs/pipeline-runs.jsonl", noise + "\n" + last + "\n")
    data = json.loads(r.run("state", "--json").stdout)
    self.assertEqual(len(data["history"]["attempts"]), 1)
    self.assertEqual(data["history"]["attempts"][0]["target"], "1-l1")

def test_run_refuses_when_live_run_exists(self):
    r = Repo()
    r.write("docs/pipeline-run.json", json.dumps({
        "schema": 1, "pid": os.getpid(), "started_at": "2026-12-08T10:00:00",
        "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "stage": 4, "key": "1-l1", "attempt": 1, "max_attempts": 3, "phase": "agent",
    }))
    p = r.run("run", "--yes")
    self.assertEqual(p.returncode, 2)
    self.assertIn("уже идёт", p.stdout + p.stderr)
```

Импорты в тесте: `json`, `os`, `subprocess`, `sys`, `datetime as dt` уже есть или добавить.

- [ ] **Step 2: Убедиться, что тесты падают**

Run: `cd course-template && python3 scripts/test_pipeline_state.py`
Expected: FAIL — `run` равен `None`, история пуста, `run --yes` не отказывает.

- [ ] **Step 3: Реализовать run-state, историю и блокировку**

В `pipeline.py`:

0. Добавить импорт `Callable` из `typing`.
1. Константа `RUN_STATE = "docs/pipeline-run.json"`.
2. `pid_alive`: POSIX — `os.kill(pid, 0)`; `ProcessLookupError→False`,
   `PermissionError→True`; Windows — `subprocess.run(["tasklist", "/FI",
   f"PID eq {pid}", "/NH"], capture_output=True, text=True)` и поиск `str(pid)`
   в stdout; неизвестная платформа — `None` (не смогли проверить).
3. `read_run_state`: прочитать JSON; если `pid_alive(pid) is True` → `active=True`;
   если `False` → `active=False`; если `None` → `active` только при `updated_at`
   не старше 2 часов. Вернуть словарь с `active` и `stale = not active`;
   битый файл или нет `pid` → `None`.
4. `write_run_state(**fields)`: атомарно (`.tmp` + `os.replace`); `pid` —
   `os.getpid()`; `started_at` — из существующего файла, если его `pid` совпадает
   с текущим, иначе сейчас; `updated_at` — сейчас; `schema:1`.
   `clear_run_state`: удалить файл, если есть.
5. `journal_tail(max_bytes=262144)`: открыть файл в бинарном режиме, читать
   последние `max_bytes`; если файл больше лимита — отбросить первую неполную
   строку; распарсить JSON построчно; битые строки пропускать.
6. `build_history(records)`: сгруппировать по `(target, attempt)`; поля
   `at,stage,target,attempt,agent,agent_code,agent_duration_s,gates,gates_ok,
   result,return_to,rework`; `gates` — список `{command,code,duration_s}`;
   `return_to` — из `result` или `blocked`; `rework` — путь
   `docs/rework/<safe>-attempt-N.md`, если существует. Сортировка по `at`,
   последние 50. `blocked`-события в attempts не добавлять (они только
   включают блокировку).
7. `read_blocked(records)`: разобрать последнюю секцию
   `docs/pipeline-blocked.md` регулярками `## (.*?) — (.+)`,
   `- Этап: (\d+)`, `- Артефакт: `?([^`\n]+)`, `- Попыток: (\d+)`,
   `- Причина: (.*)`. `active` — последнее событие для этого target в журнале
   имеет `event == "blocked"`; `since` — `at` события или mtime файла.
   Нет файла → `{"active": False, ...}`.
8. `target_attempts(key, records)` — число `agent`-событий с этим target.
9. `stage_failed(stage, key, records)` — последний `result` для target имеет
   `ok:false`, либо последний `agent`/`gate` упал и успешного `result` после нет.
10. `execute_gates(..., on_gate=None, attempt=None)`: перед каждой командой
    вызвать `on_gate(index, len(target.gates), gate)`; в журнал `gate` писать
    `"attempt": attempt`.
11. `write_blocked`: после записи файла вызвать
    `journal({"event":"blocked","target":target.key,"stage":target.stage,
    "attempts":attempts,"reason":reason,"return_to":report_return_to(target)})`.
12. Обогатить журнал: в `agent` добавить `stage`, `skill`, `attempt`; в `gate` —
    `stage`, `attempt`; в `gates` — `stage`; в `result` — `stage`, `return_to`.
13. `run_pipeline`:
    - после ветки `dry_run or not yes` (предпросмотр всегда разрешён) проверить
      `live = read_run_state()`; если `live and live["active"]`, напечатать
      `ERROR: уже идёт прогон (pid ..., этап ...)` и вернуть 2;
    - записать стартовое состояние (`phase:"start"`, stage/key/attempt=0/max_attempts),
      обернуть цикл в `try/finally`, в `finally` вызвать `clear_run_state()`;
    - перед `run_agent` — `write_run_state(phase="agent", ...)`;
    - перед `execute_gates` — callback, пишущий `phase="gates", gate=...,
      gate_index=..., gates_total=...`; вызов `execute_gates(target,
      timeout=timeout, attempt=attempt, on_gate=...)`;
    - перед student — `phase="student"`, перед методистом — `phase="review"`,
      перед `journal(result)` — `phase="result"`;
    - когда этап 0–3 закрыт и требуется утверждение — `phase="waiting"`
      перед `return 0`.
14. `state_snapshot`: `records=journal_tail()`, `run=read_run_state()`,
    `blocked=read_blocked(records)`, `history={"attempts":build_history(records)}`,
    `attempts=target_attempts(current.key, records)`, `failed_stages` по
    `stage_failed` для текущего target. Передать всё в `stage_payloads`;
    заменить заглушки `gates` последним `gate`-событием для каждой команды:
    `status = "passed"` при `code == 0`, иначе `"failed"`, плюс `code`, `at`,
    `duration_s`. Заполнить `run` и `blocked`.
15. `.gitignore` в `course-template` дополнить строкой `docs/pipeline-run.json`.

- [ ] **Step 4: Прогнать тесты**

Run: `cd course-template && python3 scripts/test_pipeline_state.py`
Expected: PASS, все старые и новые тесты.

- [ ] **Step 5: Commit**

```bash
git add course-template/scripts/pipeline.py course-template/scripts/test_pipeline_state.py course-template/.gitignore
git commit -m "feat: track live pipeline runs, history and blocked state"
```

---

### Task 3: Каркас плагина, RPC и CLI

**Files:**
- Create: `/home/user1/bb-plugins/bb-plugin-course-pipeline/` (через `bb plugin new course-pipeline`)
- Create: `contract.ts`, `lib/types.ts`, `lib/course.ts`, `lib/state.ts`, `server.ts`, `app.tsx`, `components/PipelinePanel.tsx`

**Interfaces:**
- Consumes: `python3 scripts/pipeline.py state --json`; `bb.sdk.threads.get`; `bb.storage.kv`; `bb.rpc.register`; `bb.cli.register`.
- Produces:
  - `rpcContract` с методами `pipeline_state`, `pipeline_courses`, `pipeline_add_course`, `pipeline_remove_course`
  - `resolveCourse(bb, input) -> Promise<CourseRef | null>`
  - `collectEnvelope(bb, input) -> Promise<StateEnvelope>`
  - CLI `bb course-pipeline state|courses|add`

- [ ] **Step 1: Создать плагин**

```bash
cd /home/user1/bb-plugins
bb plugin new course-pipeline
cd bb-plugin-course-pipeline
```

Проверить сгенерированные `package.json`, `server.ts`, `app.tsx`, `tsconfig.json`.
В `package.json` выставить:

```json
"bb": {
  "name": "course-pipeline",
  "description": "Живая панель пайплайна курса в боковой панели BB",
  "branding": { "icon": "Workflow" },
  "server": "./server.ts",
  "app": "./app.tsx"
}
```

Добавить зависимость `yaml` (`npm install yaml`). `zod` уже есть в шаблоне.

- [ ] **Step 2: Описать контракт и типы**

`lib/types.ts` — интерфейсы `CourseRef`, `PipelineState`, `StageState`,
`TargetState`, `RunState`, `BlockedState`, `HistoryAttempt`, `GateState`,
`ArtifactState`, `ReportState`, `LessonState`, `StateEnvelope`.

`contract.ts`:

```ts
import { defineRpcContract } from "@get-bb/plugin-sdk";
import { z } from "zod";

const courseRef = z.object({
  path: z.string(), slug: z.string(), code: z.string(),
  title: z.string(), group: z.string(),
});

const stateEnvelope = z.discriminatedUnion("status", [
  z.object({ status: z.literal("ok"), course: courseRef,
             state: z.any(), fetchedAt: z.string() }),
  z.object({ status: z.literal("no_course"), message: z.string(),
             courses: z.array(courseRef) }),
  z.object({ status: z.literal("unsupported"), course: courseRef,
             message: z.string() }),
  z.object({ status: z.literal("error"), course: courseRef.nullable(),
             message: z.string() }),
]);

export const rpcContract = defineRpcContract({
  pipeline_state: {
    input: z.object({
      threadId: z.string().nullish(),
      coursePath: z.string().nullish(),
      refresh: z.boolean().optional(),
    }),
    output: stateEnvelope,
  },
  pipeline_courses: {
    input: z.object({}),
    output: z.object({ courses: z.array(courseRef), lastPath: z.string().nullable() }),
  },
  pipeline_add_course: {
    input: z.object({ path: z.string().min(1) }),
    output: z.object({ courses: z.array(courseRef), lastPath: z.string().nullable() }),
  },
  pipeline_remove_course: {
    input: z.object({ path: z.string().min(1) }),
    output: z.object({ courses: z.array(courseRef), lastPath: z.string().nullable() }),
  },
});
```

- [ ] **Step 3: Реализовать поиск курса и запуск `state`**

`lib/course.ts`:
- `isCourse(path): boolean` — существуют `course.yaml` и `scripts/pipeline.py`.
- `readCourse(path): CourseRef` — `yaml.parse` файла; `slug = repo_slug || basename`;
  пустые поля — `""`; ошибка чтения — slug из имени, остальное пусто.
- `listCourses(bb)` — `bb.storage.kv.get("coursePaths")` (массив строк),
  отфильтровать `isCourse`.
- `addCourse(bb, path)` — `path.resolve`, проверить `isCourse`, добавить без
  дублей, `kv.set("coursePaths", list)`, `kv.set("lastCoursePath", path)`.
- `resolveCourse(bb, { threadId, coursePath })`:
  1) `coursePath`, если `isCourse`; 2) `threadId` →
  `bb.sdk.threads.get({threadId})` → `environmentPath`, если `isCourse`;
  3) `kv.get("lastCoursePath")`, если `isCourse`; 4) `null`.

`lib/state.ts`:
- `pythonCommand()` — `process.env.BB_COURSE_PIPELINE_PYTHON` || (`win32` ? `python` : `python3`).
- `execState(path)` — `promisify(execFile)(python, ["scripts/pipeline.py", "state", "--json"], {cwd: path, timeout: 5000, maxBuffer: 2 * 1024 * 1024})`.
- `collectEnvelope(bb, input)`:
  `resolveCourse` → `no_course`; `execState`; `JSON.parse`; невалидный JSON,
  текст `неизвестная команда: state` или код 2 → `unsupported` с сообщением
  «Обновите scripts/pipeline.py из course-template»; прочие ошибки →
  `error` с текстом stderr (обрезать до 2000 символов); успех → `ok`.
- Кеш `Map<string, {at: number, envelope: StateEnvelope}>` на 1000 мс,
  ключ `course.path`; `refresh` игнорирует кеш.

- [ ] **Step 4: Зарегистрировать RPC и CLI**

`server.ts`:

```ts
export default async function plugin(bb: BbPluginApi) {
  bb.rpc.register(rpcContract, {
    async pipeline_state(input) { return collectEnvelope(bb, input); },
    async pipeline_courses() { return coursesPayload(bb); },
    async pipeline_add_course({ path }) { addCourse(bb, path); return coursesPayload(bb); },
    async pipeline_remove_course({ path }) { removeCourse(bb, path); return coursesPayload(bb); },
  });

  bb.cli.register({
    name: "course-pipeline",
    summary: "Живая панель пайплайна курса",
    commands: [
      { name: "state", summary: "Снимок пайплайна", usage: "state [--path DIR] [--thread ID] [--json]" },
      { name: "courses", summary: "Известные курсы", usage: "courses" },
      { name: "add", summary: "Добавить курс", usage: "add --path DIR" },
    ],
    async run(argv) { /* разобрать флаги, вызвать collectEnvelope/coursesPayload */ },
  });
}
```

CLI `state --json` печатает `JSON.stringify(envelope.state)`; без `--json` —
строки `Курс: ...`, `Этап: N из 7`, `Текущий: ...`, `Статусы: ...`.
`--thread` передаёт `threadId`, `--path` — `coursePath`.

- [ ] **Step 5: Минимальная панель**

`app.tsx`:

```tsx
export default definePluginApp((app) => {
  app.experimental_sidebarFooter.register({
    kind: "disclosure", id: "pipeline", label: "Пайплайн",
    icon: "Workflow", component: PipelinePanel,
  });
});
```

`components/PipelinePanel.tsx`: `useBbContext()`, `useRpc<typeof rpcContract>()`,
опрос `setInterval(2000)`, заголовок курса, прогресс, список 7 этапов
(иконка + номер + название + статус), баннеры `no_course/unsupported/error`.
Кнопка «Обновить». Без раскрытия деталей — это Task 4.

- [ ] **Step 6: Собрать и установить**

```bash
cd /home/user1/bb-plugins/bb-plugin-course-pipeline
bb plugin build
bb plugin install . --yes
bb plugin list
bb plugin logs course-pipeline
```

Expected: сборка без ошибок, плагин в списке включён, в логах нет ошибок загрузки.

- [ ] **Step 7: Проверить CLI на реальном курсе**

```bash
bb course-pipeline state --path /home/user1/work/mdk0104-ib243 --json
python3 scripts/pipeline.py next   # в каталоге курса
```

Expected: `current.key` совпадает с целью `next` (`1-l1`, этап 4).

- [ ] **Step 8: Проверить старый `pipeline.py`**

```bash
rm -rf /tmp/opencode/old-course
mkdir -p /tmp/opencode/old-course/scripts
printf 'code: old\ntitle: Old\n' > /tmp/opencode/old-course/course.yaml
printf 'import sys\nprint("usage: pipeline.py check|status")\n' > /tmp/opencode/old-course/scripts/pipeline.py
bb course-pipeline state --path /tmp/opencode/old-course
```

Expected: сообщение «Обновите scripts/pipeline.py», без трейсбека и
бесконечного `error`.

- [ ] **Step 9: Commit**

Плагин лежит вне git-репозитория. Зафиксировать в git только план/спеку
(если ещё не закоммичены). Для плагина артефакт приёмки — `bb plugin build`
и `bb plugin list`.

---

### Task 4: Полная панель — детали, история, селектор

**Files:**
- Create: `components/StageList.tsx`, `components/StageDetails.tsx`,
  `components/HistoryTab.tsx`, `components/CoursePicker.tsx`,
  `components/StatusIcon.tsx`, `lib/format.ts`, `hooks/usePipelineState.ts`
- Modify: `components/PipelinePanel.tsx`, `app.tsx`

**Interfaces:**
- Consumes: `StateEnvelope`, `PipelineState`, `rpcContract`.
- Produces: компоненты панели; хук `usePipelineState({ threadId, coursePath, refreshKey })`
  → `{ envelope, loading, error, refresh }`.

- [ ] **Step 1: Хук опроса**

`hooks/usePipelineState.ts`: при монтировании и изменении `threadId/coursePath`
вызывать `rpc.call("pipeline_state", {threadId, coursePath, refresh})`;
`setInterval` 2000 мс; при ошибке сохранять последний `envelope` и выставлять
`error`; очищать интервал при размонтировании; `refresh()` — внеочередной вызов.

- [ ] **Step 2: Форматирование и статусы**

`lib/format.ts`:

```ts
export const STATUS_META = {
  done:    { icon: "✓", label: "выполнено",    color: "#2f9e44" },
  running: { icon: "◐", label: "выполняется",  color: "#1971c2" },
  current: { icon: "●", label: "текущий",      color: "#1971c2" },
  pending: { icon: "○", label: "ожидает",      color: "#868e96" },
  failed:  { icon: "✕", label: "провал",       color: "#e03131" },
  blocked: { icon: "⊘", label: "заблокировано", color: "#e8590c" },
} as const;
export function fmtDuration(s?: number | null): string; // "12,5 с", "2 мин 03 с"
export function fmtDate(iso?: string | null): string;    // "08.12 12:34"
export function shortSha(sha?: string | null): string;   // первые 12 символов
```

- [ ] **Step 3: Строка этапа и детали**

`StageList.tsx`: 7 кнопок; слева `StatusIcon`, номер, название; справа статус;
для `running` — `agent · попытка N/M` и `ворота i/n: команда`; для `failed` —
причина; для `blocked` — «нужно вмешательство». Клик — toggle `expandedStage`.

`StageDetails.tsx`:
- блок «Причина» / «Агент и скилл» / `return_to` (badge, если не пусто);
- «Ворота»: таблица команда / код / дата / длительность; текущая команда
  подсвечена; `status` из снимка;
- «Артефакты»: путь, есть/нет, sha, дата;
- «Отчёт»: путь, verdict, reviewer, object_sha, rework, return_to;
- «Занятия» (этап 4): id, kind, state, rework, reason, file; клик раскрывает
  причину, rework и путь к файлу (per-lesson ворота не дублируем — они
  относятся к текущему target этапа);
- «Блокировка»: причина, попытки, дата, return_to; красный фон.

- [ ] **Step 4: История**

`HistoryTab.tsx`: `history.attempts` в обратном порядке; строка —
`fmtDate(at) · этап N · key · попытка k · agent · fmtDuration · ✓/✕`;
раскрытие — ворота с кодами, причина результата, `return_to`, ссылка на
`docs/rework/...` (текстом, без перехода). Провалы — красным, успех — зелёным.

- [ ] **Step 5: Селектор курса**

`CoursePicker.tsx`: текущий курс; кнопка «Сменить» — список известных курсов
(`pipeline_courses`), поле «Путь к курсу» + «Добавить» (`pipeline_add_course`),
ошибка текстом. Выбор курса задаёт `manualCourse` в панели; если выбран курс
треда — `manualCourse=null`. Баннер «выбран вручную · вернуться к треду».

- [ ] **Step 6: Сборка панели**

`PipelinePanel.tsx`: шапка (курс, `N из 7`, текущий этап, прогресс-бар,
«Обновить»), табы «Этапы» / «История», контент, футер «обновлено N с назад».
Высота `maxHeight: "70vh"`, `overflowY: "auto"`. Все стили — inline-объекты;
`@keyframes spin` добавить один раз через `<style>`.

- [ ] **Step 7: Собрать и перезагрузить**

```bash
bb plugin build
bb plugin reload course-pipeline
bb plugin logs course-pipeline
```

Expected: без ошибок; панель открывается, этапы и история видны.

- [ ] **Step 8: Визуальная проверка**

Открыть BB → футер → «Пайплайн»:
- видны 7 этапов, счётчик и прогресс;
- клик по этапу 4 раскрывает ворота, артефакты, отчёт, занятия;
- вкладка «История» показывает попытки;
- `no_course` показывает поле пути, а не пустую панель.

---

### Task 5: E2E на копии курса и приёмка

**Files:**
- Create: `/tmp/opencode/course-pipeline-e2e/` (копия `/home/user1/work/mdk0104-ib243`)
- Modify: `/home/user1/work/mdk0104-ib243/scripts/pipeline.py` (синхронизация)
- Create: `/tmp/opencode/course-pipeline-e2e/scripts/stub-agent.sh`

**Interfaces:**
- Consumes: готовые `pipeline.py`, плагин, CLI.
- Produces: доказательства живой фазы и паритета.

- [ ] **Step 1: Подготовить копию и заглушку**

```bash
rm -rf /tmp/opencode/course-pipeline-e2e
cp -a /home/user1/work/mdk0104-ib243 /tmp/opencode/course-pipeline-e2e
cp /home/user1/bb-workspace/college/course-template/scripts/pipeline.py \
   /tmp/opencode/course-pipeline-e2e/scripts/pipeline.py
cat > /tmp/opencode/course-pipeline-e2e/scripts/stub-agent.sh <<'EOF'
#!/usr/bin/env bash
echo "stub-agent: $*"
sleep 3
exit 0
EOF
chmod +x /tmp/opencode/course-pipeline-e2e/scripts/stub-agent.sh
```

- [ ] **Step 2: Прогнать `run --yes` с заглушкой и снимать состояние**

```bash
cd /tmp/opencode/course-pipeline-e2e
python3 scripts/pipeline.py run --yes --once \
  --agent-cmd "bash scripts/stub-agent.sh" \
  > /tmp/opencode/e2e-run.log 2>&1 &
RUN_PID=$!
for i in $(seq 1 20); do
  python3 scripts/pipeline.py state --json > /tmp/opencode/e2e-$i.json
  sleep 1
done
wait $RUN_PID
```

Ожидание: в `e2e-*.json` есть `run.active=true` и `phase=agent` в первые
секунды; после завершения — `run.active=false`, `history.attempts` непуст,
этап 4 `failed` (ворота `check_materials.py` падают на draft-лекции).

- [ ] **Step 3: Проверить историю и rework**

```bash
python3 - <<'PY'
import json, glob
files = sorted(glob.glob('/tmp/opencode/e2e-*.json'))
phases = [json.load(open(f))['run']['phase'] for f in files if json.load(open(f)).get('run')]
print('phases:', phases)
last = json.load(open(files[-1]))
print('blocked:', last['blocked']['active'])
print('attempts:', [(a['attempt'], a['gates_ok'], a['return_to']) for a in last['history']['attempts']])
PY
```

Expected: `phases` содержит `agent` и `gates`; `attempts` содержит запись с
`gates_ok: false`; `docs/rework/1-l1-attempt-1.md` существует.

- [ ] **Step 4: Проверить отказ второго прогона**

```bash
cd /tmp/opencode/course-pipeline-e2e
sleep 30 & HOLD_PID=$!
python3 - "$HOLD_PID" <<'PY'
import json, sys, datetime as dt, pathlib
pathlib.Path('docs/pipeline-run.json').write_text(json.dumps({
  "schema": 1, "pid": int(sys.argv[1]),
  "started_at": dt.datetime.now().isoformat(timespec='seconds'),
  "updated_at": dt.datetime.now().isoformat(timespec='seconds'),
  "stage": 4, "key": "1-l1", "attempt": 1, "max_attempts": 3, "phase": "agent",
}), encoding='utf-8')
PY
python3 scripts/pipeline.py run --yes --once --agent-cmd "bash scripts/stub-agent.sh"; echo "exit=$?"
kill $HOLD_PID 2>/dev/null || true
rm -f docs/pipeline-run.json
```

Expected: `exit=2`, сообщение «уже идёт прогон».

- [ ] **Step 5: Установить и проверить плагин**

```bash
cd /home/user1/bb-plugins/bb-plugin-course-pipeline
bb plugin build
bb plugin install . --yes
bb plugin list
bb plugin logs course-pipeline
bb course-pipeline state --path /tmp/opencode/course-pipeline-e2e --json
```

Expected: плагин включён, CLI отдаёт этап 4 и историю; в логах нет ошибок.

- [ ] **Step 6: Синхронизировать скрипт в реальный курс**

```bash
cp /home/user1/bb-workspace/college/course-template/scripts/pipeline.py \
   /home/user1/work/mdk0104-ib243/scripts/pipeline.py
cd /home/user1/work/mdk0104-ib243
python3 scripts/pipeline.py state --json | python3 -m json.tool > /dev/null
python3 scripts/pipeline.py next
```

Expected: JSON валиден, `next` показывает `1-l1`, этап 4.
Изменение в `mdk0104-ib243` остаётся незакоммиченным; зафиксировать в отчёте.

- [ ] **Step 7: Финальная проверка и отчёт**

```bash
cd /home/user1/bb-workspace/college/course-template
python3 scripts/test_pipeline_state.py
cd /home/user1/bb-plugins/bb-plugin-course-pipeline
bb plugin build
bb plugin list
```

Expected: все тесты PASS, сборка успешна, плагин в списке включён.

Приложить в отчёт:
- путь к дизайну и плану;
- вывод `state --json` (сокращённо) и `next` для `mdk0104-ib243`;
- фазы из e2e (`agent`, `gates`, `active=false`);
- статус плагина и отсутствие ошибок в логах;
- скриншот панели (через `browser-automation`, если доступен; иначе —
  попросить пользователя открыть панель и подтвердить визуально).

## Execution Handoff

После выполнения задач — финальный отчёт с доказательствами и незакоммиченными
изменениями в чужих репозиториях (`/home/user1/work/mdk0104-ib243`).
