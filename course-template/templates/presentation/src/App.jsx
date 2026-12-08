import React from 'react';
import { Deck } from '@revealjs/react';
import 'reveal.js/dist/reveal.css';
import './theme.css';
import {
  TitleSlide,
  PlanSlide,
  ThesisSlide,
  DiagramSlide,
  CodeSlide,
  CompareSlide,
  SymptomSlide,
  StatSlide,
  QuestionSlide,
  RecapSlide,
  Notes,
} from './components.jsx';

/**
 * Пример презентации: по одному слайду каждого типа.
 * Скопируйте каталог в presentations/<lesson-id>/ и замените содержимое.
 * Порядок слайдов — по смыслу тезисов, а не по порядку разделов лекции.
 */
const config = { width: 1280, height: 720, margin: 0, hash: true, slideNumber: true, controls: true, progress: true };

export default function App() {
  return (
    <Deck config={config}>
      <section>
        <TitleSlide
          title="Название лекции"
          subtitle="МДК 01.04 · занятие 1"
          meta="Группа ИБ-243 · 2 часа · преподаватель"
        />
        <Notes>Представиться, назвать результат занятия одной фразой.</Notes>
      </section>

      <section>
        <PlanSlide items={['Зачем нужен контракт модуля', 'Как модуль общается с системой', 'Что проверяем на практике']} />
        <Notes>План на 3 пункта: не пересказывать, а показать маршрут.</Notes>
      </section>

      <section>
        <ThesisSlide
          claim="Контракт модуля важнее его кода"
          points={[
            'Контракт фиксирует вход, выход и поведение при ошибке',
            'Без контракта любое поведение программы одинаково правильное',
            'Каждое обещание контракта превращается в тест',
          ]}
          caption="Схема: место контракта между вызывающим кодом и модулем"
        />
        <Notes>Спросить группу: что будет, если пустой ввод не описан в задании.</Notes>
      </section>

      <section>
        <DiagramSlide
          claim="Модуль зависит от интерфейса, а не от реализации"
          src="assets/diagram-levels.svg"
          caption="Стрелки вверх — запросы, вниз — возвращаемые данные"
        />
        <Notes>Показать стрелками, где именно проходит граница уровней.</Notes>
      </section>

      <section>
        <CodeSlide
          claim="Проверка ввода читается лучше, чем исключение"
          lang="csharp"
          code={'if (!int.TryParse(line, out var value))\n{\n    Console.Error.WriteLine("Ожидалось число");\n    return 1;\n}'}
          note="TryParse не бросает исключение: ошибка — часть контракта"
        />
        <Notes>Спросить до показа: что выведет программа на строке «abc».</Notes>
      </section>

      <section>
        <CompareSlide
          claim="Один и тот же результат — разная цена ошибки"
          bad={{ code: 'var value = int.Parse(line);', why: 'Исключение на любом неверном вводе, код возврата потерян' }}
          good={{ code: 'int.TryParse(line, out var value);', why: 'Ошибка обработана как ожидаемый сценарий' }}
        />
        <Notes>Показать оба варианта в IDE, дать сравнить поведение.</Notes>
      </section>

      <section>
        <SymptomSlide
          claim="Так выглядит забытая проверка"
          message="Unhandled exception. System.FormatException: The input string 'abc' was not in a correct format."
          why="int.Parse получил нечисловой ввод и не был обёрнут в проверку"
          fix="Перейти на TryParse или описать исключение в контракте"
        />
        <Notes>Показать реальную трассировку из прогона, не перепечатанную по памяти.</Notes>
      </section>

      <section>
        <StatSlide value="6" unit="тестов" caption="По одному на каждое обещание контракта — столько же сценариев приёмки" />
        <Notes>Связать число тестов с числом обещаний в контракте.</Notes>
      </section>

      <section>
        <QuestionSlide
          question="Что вернёт программа, если ввести пять чисел, одно из которых вне диапазона?"
          answer="Сообщение в stderr и код возврата 1: контракт описывает ошибку как ожидаемый результат."
        />
        <Notes>Пауза 10 секунд, затем ответ. Спросить двух студентов.</Notes>
      </section>

      <section>
        <RecapSlide
          points={[
            'Контракт — письменная договорённость, а не комментарий',
            'Ошибка ввода — сценарий, а не авария',
            'Приёмка проверяет поведение процесса, а не вызовы функций',
          ]}
        />
        <Notes>Связать с шагами практики: там эти же три пункта проверяются тестами.</Notes>
      </section>
    </Deck>
  );
}
