import React from 'react';
import { Fragment } from '@revealjs/react';

/**
 * Компоненты слайдов презентации курса.
 * Стиль — docs/visual-style.md: палитра, типографика, 16:9.
 * Каждый слайд — один тезис. Второй компонент того же типа на слайде не нужен.
 */

export function Notes({ children }) {
  return <aside className="notes">{children}</aside>;
}

export function Caption({ children }) {
  return <p className="caption">{children}</p>;
}

export function Points({ items }) {
  if (!items || items.length === 0) return null;
  return (
    <ul className="points">
      {items.map((item, i) => (
        <li key={i}>{item}</li>
      ))}
    </ul>
  );
}

export function TitleSlide({ title, subtitle, meta }) {
  return (
    <div className="slide-title">
      <h1>{title}</h1>
      {subtitle ? <p className="subtitle">{subtitle}</p> : null}
      {meta ? <p className="meta">{meta}</p> : null}
    </div>
  );
}

export function PlanSlide({ claim = 'План занятия', items }) {
  return (
    <div className="slide-plan">
      <h2>{claim}</h2>
      <ol>
        {items.map((item, i) => (
          <Fragment key={i} animation="fade-up">
            <li>{item}</li>
          </Fragment>
        ))}
      </ol>
    </div>
  );
}

/** Тезис: утверждение в заголовке + до 6 пунктов + необязательный визуал справа. */
export function ThesisSlide({ claim, points, visual, caption }) {
  return (
    <div className={visual ? 'slide-thesis split' : 'slide-thesis'}>
      <div className="text">
        <h2>{claim}</h2>
        <ul>
          {points.map((point, i) => (
            <Fragment key={i} animation="fade-up">
              <li>{point}</li>
            </Fragment>
          ))}
        </ul>
      </div>
      {visual ? (
        <figure className="visual">
          <img src={visual} alt={caption || claim} />
          {caption ? <figcaption>{caption}</figcaption> : null}
        </figure>
      ) : null}
    </div>
  );
}

/** Схема во всю ширину: один визуал, одна подпись, что на нём смотреть. */
export function DiagramSlide({ claim, src, caption, points = [] }) {
  return (
    <figure className={points.length ? 'slide-diagram has-points' : 'slide-diagram'}>
      <h2>{claim}</h2>
      <img src={src} alt={caption || claim} />
      {caption ? <figcaption>{caption}</figcaption> : null}
      <Points items={points} />
    </figure>
  );
}

/** Код: до 12 строк, с языком и подписью, что именно происходит. */
export function CodeSlide({ claim, lang, code, note, points = [] }) {
  return (
    <div className="slide-code">
      <h2>{claim}</h2>
      <pre>
        <code className={`language-${lang}`}>{code}</code>
      </pre>
      {note ? <Caption>{note}</Caption> : null}
      <Points items={points} />
    </div>
  );
}

/** Сравнение: «так нельзя» и «так нужно» рядом. */
export function CompareSlide({ claim, bad, good, points = [] }) {
  return (
    <div className="slide-compare">
      <h2>{claim}</h2>
      <div className="columns">
        <div className="card bad">
          <h3>Так ломается</h3>
          <pre>
            <code>{bad.code}</code>
          </pre>
          <p>{bad.why}</p>
        </div>
        <div className="card good">
          <h3>Так работает</h3>
          <pre>
            <code>{good.code}</code>
          </pre>
          <p>{good.why}</p>
        </div>
      </div>
      <Points items={points} />
    </div>
  );
}

/** Симптом: сообщение об ошибке и что оно значит. */
export function SymptomSlide({ claim, message, why, fix }) {
  return (
    <div className="slide-symptom">
      <h2>{claim}</h2>
      <pre className="error-line">
        <code>{message}</code>
      </pre>
      <ul>
        <li>
          <strong>Что значит:</strong> {why}
        </li>
        <li>
          <strong>Что делать:</strong> {fix}
        </li>
      </ul>
    </div>
  );
}

/** Цифра: одно число, которое запоминают. */
export function StatSlide({ claim, value, unit, caption }) {
  return (
    <div className="slide-stat">
      {claim ? <h2>{claim}</h2> : null}
      <p className="value">
        {value}
        {unit ? <span className="unit">{unit}</span> : null}
      </p>
      <Caption>{caption}</Caption>
    </div>
  );
}

/** Вопрос с ответом: ответ появляется фрагментом после паузы. */
export function QuestionSlide({ claim = 'Проверьте себя', question, answer }) {
  return (
    <div className="slide-question">
      <h2>{claim}</h2>
      <p className="question">{question}</p>
      <Fragment animation="fade-up">
        <p className="answer">{answer}</p>
      </Fragment>
    </div>
  );
}

export function RecapSlide({ claim = 'Что унести с занятия', points }) {
  return (
    <div className="slide-recap">
      <h2>{claim}</h2>
      <ul>
        {points.map((point, i) => (
          <Fragment key={i} animation="fade-up">
            <li>{point}</li>
          </Fragment>
        ))}
      </ul>
    </div>
  );
}
