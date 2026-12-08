---
name: build-presentation-board
description: Собирает презентацию-доску Excalidraw из готовой markdown-презентации занятия — фреймы 1600×900, схемы, код, заметки и публичная share-ссылка. Использовать, когда нужна презентация в виде доски, а не HTML-колода.
---

# Презентация-доска Excalidraw

Отвечает за формат и сборку. Содержание берётся из готовой презентации
занятия (`presentation-NN.md`), новые факты не добавляются. Доска — это
альтернативный рендер тех же тезисов, а не второй материал.

## Когда применять

- Есть готовая лекция и markdown-презентация к ней.
- Нужна презентация, которую можно листать как слайды и одновременно
  редактировать в Excalidraw.
- Нужна публичная ссылка на доску для показа с телефона.

## Вход

- `course/<раздел>/presentation-NN.md` — источник слайдов.
- `plan.yml` и `course.yaml` — код, название и группа курса.
- Схемы из `course/<раздел>/assets/` — только те, что уже есть в лекции.
- `scripts/build_board.py`, `docs/visual-style.md`.

## Выход

- `presentations/<lesson-id>/board.excalidraw` — исходник доски.
- `presentations/built/<lesson-id>/board.excalidraw` — опубликованная копия.
- `presentations/built/<lesson-id>/board.png` — предпросмотр всей доски.
- `presentations/built/<lesson-id>/board.url` — публичная share-ссылка
  excalidraw.com (если MCP доступен).

## Порядок

1. Прочитай `AGENTS.md`, `docs/visual-style.md`, `course.yaml`, занятие в
   `plan.yml` и `presentation-NN.md`. Если markdown-презентации ещё нет,
   сначала собери её по скиллу `build-presentation-html`; доска не придумывает
   тезисы сама.
2. Собери доску:
   ```bash
   python3 scripts/build_board.py \
     --source course/chapter-01/presentation-01.md \
     --output presentations/1-l1/board.excalidraw \
     --plan plan.yml --lesson 1-l1
   ```
   Каждый слайд становится фреймом 1600×900; футер и титул берутся из
   `plan.yml`, поэтому вручную их не правь.
3. Включи MCP только на время работы:
   `mcp_lazy.enable name="excalidraw"`.
4. Импортируй доску: `import_scene` с абсолютным путём к
   `presentations/<lesson-id>/board.excalidraw`. Проверь `describe_scene`:
   число фреймов должно совпасть с числом слайдов.
5. Сними предпросмотр: `export_to_image` в
   `presentations/built/<lesson-id>/board.png`, `format="png"`,
   `scale=1`, `padding=40`. Если доска выше лимита 8192 px, экспортируй
   каждый фрейм отдельно (`frameId`, `scale=1`) и склей PNG через `ffmpeg`.
6. Получи share-ссылку: `export_to_excalidraw_url`; запиши её в
   `presentations/built/<lesson-id>/board.url` одной строкой.
7. Скопируй `board.excalidraw` в `presentations/built/<lesson-id>/`.
8. Выключи MCP: `mcp_lazy.disable name="excalidraw"`.
9. Пересобери README: `python3 scripts/build_readme.py`.
10. Прогони `python3 scripts/check_materials.py .` — ворота должны быть
    зелёными.

## Проверка

- [ ] Число фреймов равно числу слайдов; каждый фрейм 1600×900.
- [ ] Заголовок — утверждение; на слайде не больше 6 пунктов.
- [ ] Код не выходит за фрейм, строки не длиннее 80 символов.
- [ ] Схемы из лекции, не выдуманные; подпись есть.
- [ ] Нет наложений текста на схемы и выхода за границы фрейма.
- [ ] `board.png` открывается и читается без зума.
- [ ] `board.url` открывается в браузере и показывает ту же доску.
- [ ] README содержит ссылки на доску и предпросмотр.

## Запреты

- Рисовать новую схему вместо схемы из лекции.
- Добавлять факты, которых нет в лекции.
- Оставлять «висячие» стрелки и блоки вне фреймов.
- Коммитить `node_modules/`, `dist/` и временные PNG.
- Менять `board.excalidraw` руками, если его можно пересобрать скриптом:
  ручная правка теряется при следующей сборке.
