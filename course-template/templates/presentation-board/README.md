# Презентация-доска Excalidraw

Этот каталог — не тема и не шаблон слайдов, а памятка о формате. Доска
собирается скриптом из готовой markdown-презентации занятия:

```bash
python3 scripts/build_board.py \
  --source course/chapter-01/presentation-01.md \
  --output presentations/1-l1/board.excalidraw \
  --plan plan.yml --lesson 1-l1
```

## Что получается

- один кадр (frame) 1600×900 на каждый слайд;
- кадры стоят вертикально с шагом 96 px;
- титульный кадр — тёмный, остальные — светлые;
- заголовок, тезисы, код и схемы из `presentation-NN.md`;
- футер с кодом курса, id занятия и номером слайда;
- схемы из лекции встроены в `.excalidraw` как PNG/SVG.

## Публикация

Рядом с `board.excalidraw` кладутся:

- `board.png` — предпросмотр всей доски (для README и телефона);
- `board.url` — публичная share-ссылка excalidraw.com.

Файлы лежат в `presentations/built/<lesson-id>/`, чтобы попасть на GitHub
Pages вместе с HTML-колодой.

## Зависимости

Для растеризации SVG в PNG нужен `rsvg-convert` из пакета `librsvg2-bin`:
`sudo apt-get install librsvg2-bin` (Debian/Ubuntu). Без него генератор не
падает: встраивает SVG как есть и предупреждает, но PNG-схемы в доске могут
отображаться по-разному в разных просмотрщиках.

## Границы

- Доска не придумывает тезисы: источник — `presentation-NN.md`.
- Схемы только из лекции.
- Ручные правки JSON теряются при следующей сборке: меняйте markdown или
  генератор.
