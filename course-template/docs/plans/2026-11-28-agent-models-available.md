# Перевод агентов пайплайна на доступные модели

> **Обновлено 2026-11-29.** Актуальное распределение: **все роли** на
> `opencode/deepseek-v4.1-flash-free` (OpenCode Zen). Причина: месячная квота
> подписки Go выбрана, прямой ключ DeepSeek в opencode отозван, а Zen-маршрут
> проверен живыми запросами — текст, изображения и код работают. `deepseek-v4-pro`
> не используется: индекс 23.1 против 32.4, дороже в 3.3–4.4 раза, изображения не
> поддерживает. Значения ниже (`hy4-flash-free` для трёх ролей материала) —
> историческое решение от 2026-11-28, оставлено как запись хода. Актуальная
> таблица — в `AGENTS.md`, §3 «Роли и скиллы».

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Заменить модели всех семи агентов пайплайна на модель текущего треда и активные модели DeepSeek.

**Architecture:** Три уровня: архитектор и методист — `opencode-go/deepseek-v4-pro` (нормативка, часы, независимая проверка); планировщик и сборщик УМК — `opencode-go/deepseek-v4.1-flash`; лектор, практик, презентатор — `opencode-go/hy4-flash-free` (бесплатный массовый вывод). Правятся только строки `model:` в frontmatter; агенты хранятся в двух местах — в репозитории шаблона и глобально, и оба набора должны совпадать.

**Tech Stack:** Markdown frontmatter, `grep`, `diff`, git.

**Spec:** Решение пользователя в этом треде (вариант «Три уровня», выбран 2026-11-28). Отдельного файла спецификации нет; mapping ниже — источник правды для плана.

## Global Constraints

- Активные модели подтверждены через `opencode.models`: `opencode-go/hy4-flash-free`, `opencode-go/deepseek-v4.1-flash`, `opencode-go/deepseek-v4-pro`. Других моделей DeepSeek в провайдере `opencode-go` нет; модели `kimi-k3.1-pro` и `gpt-6-luna` из агентов убираются.
- Источник правды — `course-template/.opencode/agents/`; глобальные копии в `~/.config/opencode/agents/` не являются симлинками и должны быть приведены к тому же содержимому полей `model:`.
- Не менять описания, `mode`, `permissions`, скиллы, часы, состав занятий и неотслеживаемую папку `_exports/`.
- Коммит — в отдельную рабочую ветку; стейджить только изменённые файлы агентов, не `git add -A`.
- Новые роли и инструменты не вводятся.

## Review Focus

- Глобальные копии агентов могут разойтись с репозиторием: сверка `grep '^model:'` в обоих каталогах обязательна.
- Старые модели `kimi-k3.1-pro` и `gpt-6-luna` могут остаться в конфигах: проверка `grep` на отсутствие.
- Модель без суффикса провайдера или неактивная модель приведёт к падению агента: использовать только полные ID из блока ограничений.
- Случайная правка соседнего frontmatter (описание, права) меняет поведение агента: в diff только строки `model:`.
- Локальный коммит без глобальных копий оставит агентов на старых моделях в bb-тредах: оба каталога правятся в одной задаче.

---

### Task 1: Переназначить модели семи агентов

**Files:**
- Modify: `course-template/.opencode/agents/{course-architect-agent,methodist-agent,course-planner-agent,umk-agent,lecturer-agent,practitioner-agent,presenter-agent}.md`
- Modify (вне git): `~/.config/opencode/agents/` — те же семь файлов.

**Interfaces:**
- Consumes: текущие строки `model:` в 14 файлах (по семь в каждом каталоге).
- Produces: согласованные mapping в обоих каталогах и коммит с семью файлами репозитория.

- [ ] **Step 1: Заменить `model:` в файлах репозитория**

Для каждого файла заменить строку `model:` на значение из таблицы:

| Файл | Новое значение |
|------|----------------|
| `course-architect-agent.md` | `model: opencode-go/deepseek-v4-pro` |
| `methodist-agent.md` | `model: opencode-go/deepseek-v4-pro` |
| `course-planner-agent.md` | `model: opencode-go/deepseek-v4.1-flash` |
| `umk-agent.md` | `model: opencode-go/deepseek-v4.1-flash` |
| `lecturer-agent.md` | `model: opencode-go/hy4-flash-free` |
| `practitioner-agent.md` | `model: opencode-go/hy4-flash-free` |
| `presenter-agent.md` | `model: opencode-go/hy4-flash-free` |

Expected: в каждом файле ровно одна строка `model:` и она равна значению таблицы.

- [ ] **Step 2: Проверить репозиторий**

Run: `grep -H '^model:' course-template/.opencode/agents/*.md`
Expected: ровно семь строк, соответствующих таблице; `grep -R 'kimi-k3.1-pro\|gpt-6-luna' course-template/.opencode/agents/` — без совпадений.

- [ ] **Step 3: Применить те же замены в глобальном каталоге**

Run: для каждого из семи файлов скопировать строку `model:` из репозитория в `~/.config/opencode/agents/<имя>.md` (остальное содержимое не трогать).

- [ ] **Step 4: Сверить каталоги и границы правок**

Run: `diff <(grep -h '^model:' course-template/.opencode/agents/*.md | sort) <(grep -h '^model:' ~/.config/opencode/agents/*.md | sort)`; `git diff --check && git diff --stat`
Expected: `diff` пустой; в `git diff` только семь файлов агентов, по одной заменённой строке в каждом.

- [ ] **Step 5: Коммит**

```bash
git checkout -b refactor/agent-models-available
git add course-template/.opencode/agents/course-architect-agent.md course-template/.opencode/agents/methodist-agent.md course-template/.opencode/agents/course-planner-agent.md course-template/.opencode/agents/umk-agent.md course-template/.opencode/agents/lecturer-agent.md course-template/.opencode/agents/practitioner-agent.md course-template/.opencode/agents/presenter-agent.md
git commit -m "refactor: перевести агентов на доступные модели"
```

## Self-review

- Spec coverage: все семь агентов, три уровня, оба каталога, устранение старых моделей — покрыты задачей 1.
- Step scan: таблица задаёт точные значения, шаги проверки задают точные команды и ожидаемый вывод.
- Type consistency: полные ID моделей одинаково записаны в ограничениях, таблице и шаге проверки.
- Review Focus: пять пунктов закрыты шагами 2–4.
- Proportion: план короче кода правок только за счёт явных команд проверки.
