// Печать презентации в PDF: reveal.js + headless Chrome.
// Запуск из каталога презентации после `npm run build`:  node print-pdf.mjs
import { execFileSync } from 'node:child_process';
import { existsSync, realpathSync } from 'node:fs';
import { resolve } from 'node:path';

const CANDIDATES = [
  '/opt/google/chrome/chrome',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
];

const chrome = CANDIDATES.find((path) => existsSync(path));
if (!chrome) {
  console.error('Не найден Chrome/Chromium. Укажите путь в CANDIDATES.');
  process.exit(1);
}

const entry = existsSync('dist/index.html') ? 'dist/index.html' : 'index.html';
const source = new URL(`file://${realpathSync(resolve(entry))}`);
source.search = 'print-pdf';

execFileSync(
  chrome,
  [
    '--headless',
    '--disable-gpu',
    '--no-sandbox',
    '--run-all-compositor-stages-before-draw',
    '--virtual-time-budget=10000',
    '--print-to-pdf=course.pdf',
    '--no-pdf-header-footer',
    source.toString(),
  ],
  { stdio: 'inherit' },
);

console.log('PDF: course.pdf');
