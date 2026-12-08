// Печать презентации в PDF: reveal.js + headless Chrome.
// Запуск из каталога презентации после `npm run build`:  node print-pdf.mjs
//
// Сборка Vite — ES-модули, поэтому Chrome не открывает её по file:// (CORS).
// Скрипт поднимает локальный HTTP-сервер над dist/ и печатает уже его.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { extname, join, resolve, sep } from 'node:path';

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

const root = resolve(existsSync('dist/index.html') ? 'dist' : '.');
const types = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.json': 'application/json',
  '.woff2': 'font/woff2',
};

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://127.0.0.1');
    let file = join(root, decodeURIComponent(url.pathname));
    if (url.pathname.endsWith('/')) file = join(file, 'index.html');
    if (!file.startsWith(root + sep) && file !== root) throw new Error('outside root');
    const data = await readFile(file);
    res.writeHead(200, { 'Content-Type': types[extname(file)] || 'application/octet-stream' });
    res.end(data);
  } catch {
    res.writeHead(404);
    res.end('not found');
  }
});

await new Promise((resolveListen) => server.listen(0, '127.0.0.1', resolveListen));
const port = server.address().port;

try {
  await new Promise((resolveExit, rejectExit) => {
    const child = spawn(
      chrome,
      [
        '--headless',
        '--disable-gpu',
        '--no-sandbox',
        '--run-all-compositor-stages-before-draw',
        '--virtual-time-budget=15000',
        '--print-to-pdf=course.pdf',
        '--no-pdf-header-footer',
        `http://127.0.0.1:${port}/index.html?print-pdf`,
      ],
      { stdio: 'inherit' },
    );
    child.on('exit', (code) => (code === 0 ? resolveExit() : rejectExit(new Error(`Chrome exited with ${code}`))));
    child.on('error', rejectExit);
  });
} finally {
  server.close();
}

console.log('PDF: course.pdf');
