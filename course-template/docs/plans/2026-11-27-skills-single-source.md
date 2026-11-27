# Единый источник скиллов курса — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Сделать `course-template/.agents/skills/` единственным источником правды и устранить расхождение глобальных копий скиллов с репозиторием.

**Architecture:** 10 глобальных записей в `~/.config/opencode/skills/` заменяются символическими ссылками на репозиторий. Два markdown-файла шаблона получают по одной строке/инструкции. Новые роли и инструменты не вводятся.

**Tech Stack:** Markdown, символические ссылки, git, `readlink`/`cmp` для проверки.

**Spec:** `course-template/docs/agent-pipeline-cleanup-design.md`

## Global Constraints

- Ветка `refactor/skills-single-source` создана до правок.
- Источник правды — `~/bb-workspace/college/course-template/.agents/skills/`; расхождения решаются в пользу репозитория (`ИБ-243`, версии от 17 ноября).
- Не переписывать содержание скиллов и нормативные документы.
- Не менять часы, номера и состав занятий.
- Не трогать рабочие документы колледжа вне `course-template/`, включая неотслеживаемую папку `_exports/`.
- Глобальный каталог `~/.config/opencode/skills/` находится вне git; коммитятся только файлы репозитория.
- Стейджить только файлы задачи; не использовать `git add -A`.
- Методист остаётся единственным независимым проверяющим; новых агентов нет.

## Review Focus

- Расхождения `ИБ-243` против `ИП-243`: проверка `cmp` в задаче 1 подтверждает, что глобальные пути ведут в репозиторий.
- Потеря содержимого при замене каталогов: задача 1 делает резервную копию до замены и сверяет файлы после.
- Отсутствие `SKILL.md` в `_shared`: задача 1 проверяет `course-contract.md` отдельно.
- Репозиторий курса на другой машине: инструкция пересоздания симлинков в задаче 2.
- Лишние роли этапов 4–5: задача 2 добавляет только принцип измерения, не роли.

---

### Task 1: Глобальные скиллы → символические ссылки на репозиторий

**Files:**
- Modify (вне git): `/home/user1/.config/opencode/skills/` — 10 записей заменяются симлинками.
- Commit: `course-template/docs/agent-pipeline-cleanup-design.md` (уже создан, не закоммичен).

**Interfaces:**
- Consumes: `~/bb-workspace/college/course-template/.agents/skills/` — источник правды для всех 10 записей.
- Produces: глобальный каталог, в котором каждый из 9 скиллов и `_shared` — симлинк; закоммиченный дизайн-документ.

- [ ] **Step 1: Сделать резервную копию глобальных каталогов**

Run:

```bash
mkdir -p /tmp/opencode/skills-backup-2026-11-27
mv /home/user1/.config/opencode/skills/assemble-umk /home/user1/.config/opencode/skills/build-course-plan /home/user1/.config/opencode/skills/build-presentation /home/user1/.config/opencode/skills/create-ktp /home/user1/.config/opencode/skills/create-practice /home/user1/.config/opencode/skills/create-rp /home/user1/.config/opencode/skills/init-course-repository /home/user1/.config/opencode/skills/make-visuals /home/user1/.config/opencode/skills/write-lecture /home/user1/.config/opencode/skills/_shared /tmp/opencode/skills-backup-2026-11-27/
```

Expected: каталог `/home/user1/.config/opencode/skills/` пуст; копии лежат в `/tmp/opencode/skills-backup-2026-11-27/`.

- [ ] **Step 2: Создать символические ссылки**

Run:

```bash
for name in assemble-umk build-course-plan build-presentation create-ktp create-practice create-rp init-course-repository make-visuals write-lecture _shared; do
  ln -s "/home/user1/bb-workspace/college/course-template/.agents/skills/$name" "/home/user1/.config/opencode/skills/$name"
done
```

Expected: `ls -la /home/user1/.config/opencode/skills/` показывает 10 записей со стрелкой `->`.

- [ ] **Step 3: Проверить адреса ссылок и совпадение содержимого**

Run:

```bash
for name in assemble-umk build-course-plan build-presentation create-ktp create-practice create-rp init-course-repository make-visuals write-lecture; do
  readlink -f "/home/user1/.config/opencode/skills/$name"
  cmp "/home/user1/.config/opencode/skills/$name/SKILL.md" "/home/user1/bb-workspace/college/course-template/.agents/skills/$name/SKILL.md"
done
readlink -f /home/user1/.config/opencode/skills/_shared
cmp /home/user1/.config/opencode/skills/_shared/course-contract.md /home/user1/bb-workspace/college/course-template/.agents/skills/_shared/course-contract.md
```

Expected: все `readlink -f` указывают в `/home/user1/bb-workspace/college/course-template/.agents/skills/`; `cmp` без вывода и с кодом 0.

- [ ] **Step 4: Подтвердить, что расхождения устранены**

Run: `grep -R 'ИП-243' /home/user1/.config/opencode/skills/ || true`
Expected: совпадений нет (`ИБ-243` теперь берётся из репозитория).

- [ ] **Step 5: Commit дизайн-документа**

```bash
git add course-template/docs/agent-pipeline-cleanup-design.md
git commit -m "docs: record skills single-source design"
```

---

### Task 2: Правило измерения инструментов и инструкция пересоздания ссылок

**Files:**
- Modify: `course-template/AGENTS.md` (раздел 3 «Роли и скиллы», после строк 70–72).
- Modify: `course-template/README.md` (после абзаца про `.agents/skills/` в строках 27–28).

**Interfaces:**
- Consumes: решение дизайна — методист остаётся единственным проверяющим, этапы 4–5 не получают новых ролей.
- Produces: две правки в шаблоне курса, не затрагивающие syllabus, часы и состав занятий.

- [ ] **Step 1: Добавить правило в `AGENTS.md`**

После абзаца `Начальный контур реализован: ...` в разделе `## 3. Роли и скиллы` вставить:

```markdown
Новый инструмент или агент вводится только после измерения «с ним / без него».
Проверка остаётся на границе этапа, а не после каждого действия агента;
методист — единственный независимый проверяющий.
```

- [ ] **Step 2: Добавить инструкцию в `README.md`**

После абзаца про `.agents/skills/` вставить:

```markdown
Глобальные скиллы OpenCode — симлинки на`.agents/skills/`; на новой машине их
пересоздают командой `for name in assemble-umk build-course-plan build-presentation create-ktp create-practice create-rp init-course-repository make-visuals write-lecture _shared; do ln -s "$PWD/.agents/skills/$name" ~/.config/opencode/skills/$name; done` из каталога шаблона.
```

- [ ] **Step 3: Проверить формат и границы правок**

Run: `git diff --check && git diff --stat`
Expected: без ошибок; в diff только `course-template/AGENTS.md` и `course-template/README.md`.

- [ ] **Step 4: Commit**

```bash
git add course-template/AGENTS.md course-template/README.md
git commit -m "docs: add tool-measurement rule and symlink re-create command"
```

---

### Финальная верификация (после обеих задач)

- [ ] `git diff --check` — без вывода.
- [ ] `git status --short` — только ожидаемые файлы и неотслеживаемая папка `_exports/` (не трогать).
- [ ] `git log --oneline -5` — два новых коммита в ветке `refactor/skills-single-source`.
- [ ] Повторно: все симлинки указывают в репозиторий, `cmp` по каждому `SKILL.md` и `_shared/course-contract.md` без расхождений.
- [ ] QA шаблона автоматической сборки не имеет — дополнительных команд не требуется.
- [ ] Merge — по правилам репозитория `college`, после отдельного запроса пользователя.

## Self-review

- Spec coverage: замена 10 записей, разрешение расхождений, правило измерения, инструкция пересоздания, неизменность методиста — все пункты дизайна покрыты задачами 1–2.
- Step scan: команды замены и проверки записаны полностью; формулировки двух вставок фиксируются дизайном.
- Type consistency: имена 10 записей и путь источника одинаковы во всех шагах.
- Review Focus: пять пунктов закреплены в шагах проверки задач 1–2.
- Proportion: план немного длиннее дизайна только за счёт явных команд, которые нельзя вывести из спецификации.
