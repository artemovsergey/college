# Шаблон репозитория предмета

Один предмет или МДК. Markdown и YAML — источник правды; DOCX, PDF, PPTX,
сайт и LMS — производные форматы. Архитектура пайплайна — в
[`docs/architecture.md`](docs/architecture.md), правила работы — в
[`AGENTS.md`](AGENTS.md).

## Быстрый старт

1. **Создать репозиторий из шаблона.** «Use this template» на GitHub или
   скопировать каталог. Имя — по коду предмета (`mdk0103`, `mdk0104_IB`).
2. **Заполнить `course.yaml`**: код, название, специальность, группа, год,
   курс, семестр, преподаватель, `repo_slug`, часы и стек.
3. **Положить нормативные документы** в `syllabus/normative/`: ФГОС,
   профстандарт, учебный план, локальные акты. Заполнить `syllabus/normative.yml`.
4. **Собрать РП.** Скилл `create-rp` (агент `course-architect-agent`) делает
   `syllabus/rp.md`, `rp.yml` и `rp.docx`. Проверка — методист, рубрика «РП/КТП».
5. **Собрать КТП.** Скилл `create-ktp` делает `syllabus/ktp.md`, `ktp.yml`,
   `ktp.docx` и заготовки занятий. Проверка — та же рубрика.
6. **Собрать план.** Скилл `build-course-plan` (агент `course-planner-agent`)
   делает `plan.yml` из КТП и frontmatter и собирает `README.md` со ссылками
   на материалы и тестирование. Руками `plan.yml` и README не правятся.
7. **Писать материалы** по скиллам `write-deep-lecture`,
   `write-guided-practice`, `build-presentation-html`,
   `build-presentation-board`. Стиль — `docs/writing-style.md`,
   визуалы — `docs/visual-style.md`, тема презентации —
   `templates/presentation/`, формат доски — `templates/presentation-board/`.
   Каждый материал проходит методиста и ворота `scripts/check_materials.py`;
   команды лекции сверяются с реальным прогоном через `scripts/exec_examples.py`,
   а практика проходит проверку проходимости ролью `student-agent`.
   Для студента публикуются PDF и доска Excalidraw; HTML-колода — экспериментальный
   формат, её ссылка в README не выводится. `pipeline.py run` после проверенной
   лекции сам вызывает `presenter-agent`, затем оба сборщика презентации.
8. **Собрать УМК** — `python3 scripts/build_umk.py`: `dist/umk/umk.md` и
   `umk.docx` по Положению об УМК. Агент `umk-agent` и скилл `assemble-umk`
   ведут этот этап.
9. **Опубликовать** — `python3 scripts/build_site.py`: сайт курса в `dist/site/`
   и PDF (`dist/umk/umk.pdf`, `dist/pdf/*.pdf`) из того же HTML. Ссылки
   проверяет `python3 scripts/check_links.py`.

Скиллы лежат в `.agents/skills/`; шаги 7–8 выполняются по контракту из
`AGENTS.md` и `docs/architecture.md`.

Модель роли — настройка, а не часть содержания. Профили лежат в
`.agents/model-profiles.yml`, применяются
`python3 scripts/set_agents_model.py --profile deepseek` (и `--global` для
`~/.config/opencode/agents/`). Что требуется от модели и как сравнивать
модели между собой — `docs/model-portability.md`.

Глобальные скиллы OpenCode — симлинки на `.agents/skills/`; на новой машине их
пересоздают из каталога шаблона командой `mkdir -p ~/.config/opencode/skills && for name in assemble-umk build-course-plan build-presentation build-presentation-html create-ktp create-practice create-rp init-course-repository make-visuals write-lecture write-deep-lecture write-guided-practice _shared; do rm -rf ~/.config/opencode/skills/$name; ln -s "$PWD/.agents/skills/$name" ~/.config/opencode/skills/$name; done` (существующие записи с этими именами заменяются).

## Структура

| Путь | Что лежит |
|------|-----------|
| `course.yaml` | метаданные, часы, стек |
| `syllabus/rp.*` | рабочая программа: Markdown, YAML, DOCX |
| `syllabus/ktp.*` | календарно-тематический план |
| `syllabus/normative/` | ФГОС, профстандарт, учебный план, локальные акты |
| `syllabus/normative.yml` | реестр нормативных документов |
| `syllabus/sources.yml` | учебные источники для занятий |
| `syllabus/outcomes.yml` | планируемые результаты ПК/ОК |
| `syllabus/competency-matrix.md` | матрица компетенций и занятий |
| `course/chapter-NN/` | лекции, практики, СР, презентации, тесты, `assets/` |
| `projects/` | сквозные проекты и эталонные решения |
| `templates/` | Word-шаблоны РП, КТП и титульного листа, `templates/presentation/` — тема презентации |
| `docs/writing-style.md` | стиль материалов: как объяснять, что запрещено |
| `docs/visual-style.md` | палитра, типографика, схемы, скриншоты |
| `scripts/check_materials.py` | ворота качества: повторы, обрезка, шаги, презентация |
| `.agents/skills/` | скиллы, переносимые между оболочками |
| `.opencode/agents/` | агенты OpenCode |
| `docs/` | архитектура, отчёты, служебные документы |
| `dist/` | собранные артефакты: `umk/`, `site/`, `pdf/`, `presentations/`; коммитятся, чтобы их можно было открыть с GitHub |
| `scripts/build_umk.py` | сборка УМК: `dist/umk/umk.md`, `umk.docx` |
| `scripts/build_site.py` | сайт курса `dist/site/` и PDF из HTML |
| `scripts/check_links.py` | проверка локальных и внешних ссылок |
| `scripts/shot.mjs` | скриншоты фактического прогона |
| `tools/generate_lecture_pptx.py` | генератор PPTX из лекций |

Новые репозитории используют `course.yaml`. Старые с `course.yml` не
переименовываются без отдельной задачи.

## Требования

- Pandoc 3.1+ и antiword — чтение DOCX/DOC.
- LibreOffice — конвертация и проверка DOCX.
- Python 3.12 с `python-docx`, `python-pptx`, `docxtpl`.
- Node.js с Playwright — скриншоты.
- Chrome или Chromium — печать PDF из HTML (`build_site.py`).
- Опционально: Mermaid CLI, Slidev, Typst — для схем, презентаций и PDF.

## Команды

```bash
python3 scripts/check_repo.py                   # ворота этапа 0: репозиторий и нормативка
python3 scripts/preflight.py --write            # входной контроль перед РП → docs/preflight.md
python3 scripts/check_ktp.py                    # КТП соответствует РП: часы, компетенции, порядок
python3 scripts/pipeline.py check               # план, часы, файлы занятий
python3 scripts/pipeline.py status              # planned / draft / reviewed / ready
python3 scripts/check_materials.py .            # ворота качества материалов
python3 scripts/check_presentation_layout.py dist   # вёрстка колоды в PPTX
python3 scripts/exec_examples.py .              # команды лекции сверены с прогоном
python3 scripts/test_check_materials.py         # тесты самих ворот
python3 scripts/build_umk.py                    # dist/umk/umk.md + umk.docx
python3 scripts/build_site.py                   # dist/site/ + PDF из HTML
python3 scripts/check_links.py --online         # ссылки: локальные и внешние
node scripts/shot.mjs --command "dotnet --version"
dotnet test projects/01-intro/tests
```

Проверка материалов автоматизирована воротами `scripts/check_materials.py`:
повторы и шаблонные фразы, обрезка «…», склейки слов, шаги практики без
проверки, противоречия в вариантах, слайды без заметок и без визуалов.
Остальное — по чек-листам из `AGENTS.md` и скиллов.

## Правила

- Не выдумывать номера ФГОС, приказы, API и версии. Нет документа — нет
  требования; агент останавливается и говорит, чего не хватает.
- Часы и состав занятий не меняются без решения преподавателя.
- `plan.yml`, `rp.docx`, `ktp.docx` и `syllabus/normative/**` руками не правятся.
- Секреты, токены, персональные данные и внутренние адреса в репозиторий не
  попадают.
- Скриншоты — только фактический прогон, без чужих данных.
- `TODO` и заглушки запрещены; отсутствующий скриншот помечается явно.
