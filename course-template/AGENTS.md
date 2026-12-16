# AGENTS.md — репозиторий предмета

Правила для агентов, которые работают с одним предметом или МДК.
Общие правила машины, git и секретов — в глобальном
`~/.config/opencode/AGENTS.md`. Архитектура пайплайна — в
`docs/architecture.md`.

## 1. Что является источником правды

- `course.yaml` — метаданные, часы, стек и источник стека (`stack_source`).
- `syllabus/thematic-plan.yml` и `thematic-plan.md` — план курса: разделы,
  темы, часы, стек и источники до РП; утверждается преподавателем.
- `syllabus/rp.yml` — рабочая программа в структурированном виде.
- `syllabus/ktp.yml` — календарно-тематический план.
- `course/**/*.md` — содержание занятий; у каждого файла есть frontmatter.
- `.opencode/agents/models.yml` — реестр моделей агентов по ролям.
- `syllabus/normative.yml` — реестр нормативных документов.
- `syllabus/sources.yml` — учебные источники для занятий.
- `plan.yml` — производный манифест для сборки; руками не правится.
- `dist/` — собранные DOCX, PDF, PPTX, сайт (`dist/site/`), УМК
  (`dist/umk/`). Собранные
  презентации и документы коммитятся: преподаватель смотрит их прямо на GitHub,
  не собирая курс локально. Исключение — тяжёлые промежуточные файлы
  сборки (`bin/`, `obj/`, `node_modules/`).

Если факт встречается в двух местах, прав тот файл, который выше в этом списке.
`plan.yml` пересобирается из `ktp.yml` и frontmatter, а не наоборот.

Стек из примерной образовательной программы (ПООП) — стартовый. Окончательный
стек фиксируется в утверждённом плане курса (`syllabus/thematic-plan.yml`) и
`course.yaml`; свой стек — только явный ответ преподавателя, зафиксированный
как `stack_source: custom`. Roadmap.sh и вакансии нужны для актуальности, но
помечаются «не нормативно»; если стек не задан, технологии не придумываются.

## 2. Структура

```text
course-<slug>/
├─ AGENTS.md
├─ README.md
├─ course.yaml
├─ plan.yml                 # генерируется
├─ syllabus/
│  ├─ thematic-plan.md / thematic-plan.yml
│  ├─ rp.md / rp.yml / rp.docx
│  ├─ ktp.md / ktp.yml / ktp.docx
│  ├─ normative.yml
│  ├─ sources.yml
│  ├─ outcomes.yml
│  ├─ competency-matrix.md   # создаётся create-rp на этапе РП
│  └─ normative/            # ФГОС, профстандарт, учебный план
├─ course/
│  └─ chapter-01/
│     ├─ lecture-01.md
│     ├─ practice-01.md
│     ├─ selfwork-01.md
│     ├─ presentation-01.md
│     ├─ test-01.yaml
│     └─ assets/
├─ solutions/               # эталоны и тесты практик
├─ templates/               # Word-шаблоны РП, КТП, титула, тема презентации
├─ dist/                    # собранные УМК, сайт, PDF, PPTX (коммитятся)
├─ .agents/skills/          # скиллы, переносимые между оболочками
├─ .opencode/agents/        # агенты OpenCode и реестр моделей
└─ .github/workflows/       # CI
```

Имена глав и занятий — латиницей: `chapter-01`, `lecture-01.md`. Старые
репозитории с `Раздел N` и `Лекция N` не переименовываются без отдельной задачи.

## 3. Роли и скиллы

| Роль | Агент | Скилл | Результат |
|------|-------|-------|-----------|
| Архитектор курса | `course-architect-agent` | `init-course-repository` | репозиторий, `course.yaml`, `AGENTS.md`, заготовка CI |
| Архитектор курса | `course-architect-agent` | `draft-course-plan` | `syllabus/thematic-plan.*`, решение по стеку |
| Архитектор курса | `course-architect-agent` | `create-rp` | `syllabus/rp.*`, `normative.yml`, `outcomes.yml` |
| Архитектор курса | `course-architect-agent` | `create-ktp` | `syllabus/ktp.*`, заготовки занятий |
| Архитектор курса | `course-architect-agent` | `build-course-plan` | `plan.yml`, `README.md` |
| Контент | `content-agent` | `write-deep-lecture` | `lecture-NN.md` |
| Контент | `content-agent` | `write-guided-practice` | `practice-NN.md`, `selfwork-NN.md` |
| Контент | `content-agent` | `build-presentation` | `presentation-NN.md` |
| Контент | `content-agent` | `build-presentation-board` | `board.excalidraw`, `board.png`, `board.url` |
| Сборщик УМК | — (скрипт) | `scripts/build_umk.py` | `dist/umk/umk.md`, `umk.docx` |
| Сборщик сайта | — (скрипт) | `scripts/build_site.py` | `dist/site/`, `dist/pdf/*.pdf`, `dist/umk/umk.pdf` |
| Методист | `methodist-agent` | — | отчёт по рубрике, без правки материалов |
| Слепой студент | `methodist-agent` (режим студента) | — | `docs/student-run-<id>.md` |

Модели заданы в `.opencode/agents/models.yml`: у каждой роли есть основная и
запасная модель. Модель явно записана в карточке агента и должна входить в
список своей роли; одна общая модель для всех не требуется. Проверка —
`python3 scripts/check_agents.py`.

На этапе 1 все вопросы задаются одной формой `question`; файлы создаются
только после подтверждения сводки.

Новый инструмент или агент вводится только после измерения «с ним / без него».
Проверка остаётся на границе этапа, а не после каждого действия агента;
методист — единственный независимый проверяющий.

## 4. Ворота

| Этап | Кто проверяет | Критерий |
|------|---------------|----------|
| Репозиторий | `course-architect-agent` | структура на месте, обязательные поля `course.yaml`, часы сходятся, секретов нет; нормативка — предупреждения |
| План курса | `course-architect-agent` + `scripts/check_thematic_plan.py` | разделы и часы сходятся, стек согласован с `course.yaml`, у источников есть provenance, нет заглушек |
| РП | `methodist-agent`, рубрика `_shared/rubrics/rp-ktp.md` | часы сходятся, компетенции покрыты, разделы шаблона на месте, нет `{{ }}` и `TODO` |
| КТП | `methodist-agent`, рубрика `_shared/rubrics/rp-ktp.md` | часы семестра сходятся, практика идёт после лекции-опоры, нет раздела без практики |
| Входной контроль перед РП | `course-architect-agent` + `scripts/preflight.py` | ФГОС, учебный план и шаблон РП на месте и читаются; у каждого документа помечен источник (`repo`/`user`/`internet`) и дата сверки |
| КТП ↔ РП | `scripts/check_ktp.py` | объём МДК (`scope.mdk_total`) и семестра (`scope.semester_total`) сходится, компетенции МДК покрыты, практика не раньше лекции-опоры |
| План | `methodist-agent`, рубрика `_shared/rubrics/course-plan.md` | часы сходятся с КТП и семестром, ID уникальны, пути занятий существуют, расхождения объяснены |
| Материал | `methodist-agent`, рубрика `material-lecture` / `material-practice` / `material-presentation` + `scripts/check_materials.py` + `scripts/exec_examples.py` + прогон в режиме студента | оценки по шкале 1–5 не ниже порогов; стиль по `docs/writing-style.md`: нет повторов, обрезки и шаблонных фраз; шаги практики проверяемы; слайды с заметками и визуалами |
| УМК | `methodist-agent`, рубрика `_shared/rubrics/umk-layout.md` + `scripts/build_umk.py` | титул заполнен, состав выпуска перечислен, приложения и источники на месте; сборка без ошибок |
| Публикация | CI + `scripts/pipeline.py audit` + `scripts/check_links.py` | все материалы проверены и привязаны к версии, сайт собран из тех же Markdown, PDF напечатан из сайта, битых локальных ссылок нет |
| Утверждение | преподаватель + `scripts/pipeline.py approve` | план курса, РП, КТП и план сборки утверждены, `object_sha` совпадает с текущим файлом |
| Статусы | `scripts/pipeline.py audit` | ни одного материала в `unverified`, `rejected`, `stale` или `awaiting-student`: проверка привязана к версии текста |
| Единство правил | `scripts/check_docs_drift.py` | рубрика не скопирована в агента или скилл, конфиги не разошлись, отчёты ссылаются на актуальную рубрику |

После методиста результат смотрит преподаватель. Без его решения нельзя менять
часы, номера и состав занятий.

Провал ворот не пропускает этап: `scripts/pipeline.py run` возвращает артефакт
на доработку, а если в отчёте методиста указан `return_to` — на более ранний
этап. После трёх попыток цикл останавливается и пишет `docs/pipeline-blocked.md`.
РП, КТП и план после успеха ждут утверждения преподавателя, этапы 5–7
продолжаются автоматически.

## 5. Правила

- Не выдумывать номера ФГОС, приказы, профстандарты, API и версии библиотек.
  Нормативное требование — только из документа в `syllabus/normative/`.
- Если документа нет, агент останавливается и пишет, чего не хватает. Он не
  заполняет пробел правдоподобным текстом.
- Не править `syllabus/normative/**`, `rp.docx`, `ktp.docx` и `plan.yml` руками.
  Правка — в источнике, затем пересборка.
- Не менять часы и состав занятий без явного решения преподавателя.
- Не коммитить секреты, токены, пароли, персональные данные и внутренние адреса.
- Язык материалов — русский; термин определяется при первом употреблении.
- Блок кода — с языком и строками не длиннее 80 символов. Вывод консоли —
  отдельный блок `text`.
- Скриншот — только фактический прогон; чужие данные и токены вырезаны.
- `TODO` и заглушки запрещены. Если скриншота нет, ставится явная пометка
  `> **Скриншот отсутствует:**` с причиной.
- Материал пишется по `docs/writing-style.md`: объяснение, а не отчёт о теме.
  Повтор абзаца, секция-наполнитель, обрезка «…» и шаблонная фраза вместо
  объяснения — блокер.

## 6. Готовность

РП и КТП готовы, когда:

- часы сходятся на всех уровнях: модуль → МДК → семестр → занятия;
- в РП компетенции из ФГОС покрыты; привязка занятий к ПК/ОК пока не
  требуется (см. `_shared/course-contract.md`, раздел «Компетенции»);
- DOCX собран из шаблона колледжа, таблицы не разъехались;
- в тексте нет `{{ }}`, `TODO` и вымышленных источников;
- методист не имеет blocker и major;
- преподаватель подтвердил результат.

Материалы занятий готовы, когда выполнены чек-лист своего скилла, тесты
эталонных решений зелёные, а методист не имеет blocker и major.

УМК готов, когда `scripts/build_umk.py` собрался без ERROR, титульный лист
заполнен значениями из `course.yaml`, состав выпуска перечисляет и вошедшие, и
не вошедшие занятия, а PDF напечатан из того же сайта, что и сайт.

## 7. Команды проверки

Все ворота запускаются из корня репозитория и возвращают код возврата: 0 —
прошли, 1 — есть ошибки. Список короткий, потому что он же и карта репозитория.

| Что проверяем | Команда |
|---|---|
| Структура и метаданные | `python3 scripts/check_repo.py` |
| Нормативная база и срок сверки | `python3 scripts/preflight.py` |
| План и связность занятий | `python3 scripts/pipeline.py check` |
| Статусы занятий | `python3 scripts/pipeline.py status` (`--json` для машин) |
| Строгий аудит статусов | `python3 scripts/pipeline.py audit` (`--no-strict` — мягкий режим) |
| Что делать дальше | `python3 scripts/pipeline.py next` (`--apply` — с прогоном ворот) |
| Цикл до готовности | `python3 scripts/pipeline.py run --yes` (`--once`, `--stage`, `--lesson`, `--dry-run`) |
| Утвердить план курса, РП, КТП или план | `python3 scripts/pipeline.py approve <thematic-plan\|rp\|ktp\|plan> --by "ФИО"` |
| Отпечаток файла для `object_sha` | `python3 scripts/pipeline.py sha <файл>` |
| РП ↔ КТП | `python3 scripts/check_ktp.py` |
| Материалы (корень репозитория) | `python3 scripts/check_materials.py .` |
| Исполнимость примеров | `python3 scripts/exec_examples.py . --only <файл>` |
| Вёрстка PPTX | `python3 scripts/check_presentation_layout.py dist/presentations` |
| Единство правил | `python3 scripts/check_docs_drift.py` (`--global` — сверка с `~/.config/opencode`) |
| Ссылки | `python3 scripts/check_links.py` |
| Сборка УМК | `python3 scripts/build_umk.py` |
| Сайт и PDF | `python3 scripts/build_site.py --no-pdf` |
| Тесты ворот | `python3 scripts/test_pipeline_state.py`, `python3 scripts/test_check_thematic_plan.py`, `python3 scripts/test_docs_drift.py`, `python3 scripts/test_check_materials.py`, `python3 scripts/test_check_repo.py`, `python3 scripts/test_preflight.py`, `python3 scripts/test_exec_examples.py` |

Модель ни одна из команд не запускает: содержание пишут агенты, проверяют
скрипты. Это разделение — не бюрократия, а то, что делает проверку
воспроизводимой.
