# Архитектура курса

## Главный принцип

Markdown и YAML — единственный источник правды. DOCX, PDF, PPTX, HTML, JSON
для LMS и сайт — производные артефакты в `dist/`. Собранные файлы коммитятся,
чтобы результат открывался с GitHub без локальной сборки; промежуточные
каталоги сборки — нет.

Порядок источников: `course.yaml` → `syllabus/rp.yml` → `syllabus/ktp.yml` →
`course/**/*.md` с frontmatter → `plan.yml` (производный манифест, руками не
правится) → `syllabus/outcomes.yml`, `sources.yml`, `normative.yml`.

## Два контура

| Контур | Где лежит | Что содержит | Как меняется |
|---|---|---|---|
| Репозиторий курса | `course-<slug>/` в git | содержание, метаданные, ворота, CI | коммитами преподавателя и агентов |
| Глобальные инструменты | `~/.config/opencode/` | агенты, скиллы, шаблоны | заменяются без потери содержания курса |

Репозиторий курса самодостаточен: его можно открыть и собрать без глобальных
настроек. Скиллы курса лежат в `.agents/skills/`; в глобальном каталоге на них
ссылки.

## Этапы

| Этап | Кто делает | Выход | Ворота |
|---|---|---|---|
| 1. Репозиторий | `course-architect-agent` / `init-course-repository` | репозиторий, `course.yaml`, `docs/init-report.md` | `check_repo.py` |
| 2. РП | `course-architect-agent` / `draft-course-plan` → `create-rp` | сначала `thematic-plan.yml`/`md`, затем `rp.yml`, `rp.md`, `rp.docx`, нормативка, матрица | `check_thematic_plan.py`, `preflight.py`, методист |
| 3. КТП | `course-architect-agent` / `create-ktp` | `ktp.yml`, `ktp.md`, `ktp.docx`, заготовки занятий | `check_ktp.py`, методист |
| 4. План | `course-architect-agent` / `build-course-plan` | `plan.yml`, `README.md` | `build_plan.py --check` |
| 5. Материалы | `content-agent` / скилл по `kind` | `course/**/*.md`, эталоны, презентации | `check_materials.py`, `exec_examples.py`, методист |
| 6. УМК | скрипт `build_umk.py` | `dist/umk/umk.md`, `umk.docx` | сборка без ERROR |
| 7. Публикация | CI / скрипты | `dist/site/`, PDF, PPTX | `build_site.py`, `check_links.py`, вёрстка PPTX |

## Этап 1

Минимальный вход: тип (МДК/УД), специальность, модуль, МДК/УД и часы. Агент
собирает их одной формой `question`, показывает сводку и создаёт репозиторий
только после подтверждения. ФГОС, учебный план и шаблон РП на этапе 1 не
нужны: это жёсткий вход `preflight.py` перед РП.

## Где смотреть дальше

- `docs/pipeline.md` — этапы, ворота, статусы занятий, повторный вход.
- `docs/writing-style.md` — как писать лекции и практики.
- `docs/visual-style.md` — палитра, типографика, схемы, скриншоты.
- `AGENTS.md` — роли агентов, правила и команды.
- `TOOLING.md` — выбор инструментов и обязательные проверки.
