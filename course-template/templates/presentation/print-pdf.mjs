// Печать презентации в PDF: reveal.js + headless Chrome через DevTools Protocol.
// Запуск из каталога презентации после `npm run build`:  node print-pdf.mjs
//
// Сборка Vite — ES-модули, поэтому Chrome не открывает её по file:// (CORS).
// Скрипт поднимает локальный HTTP-сервер над dist/, ждёт готовности Reveal
// и только потом печатает: CLI-флаг --print-to-pdf срабатывает слишком рано
// и отдаёт пустую страницу.
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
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

const delay = (ms) => new Promise((resolveDelay) => setTimeout(resolveDelay, ms));

async function waitFor(check, timeout, label) {
  const started = Date.now();
  while (Date.now() - started < timeout) {
    if (await check()) return;
    await delay(150);
  }
  throw new Error(`Не дождались: ${label}`);
}

class Cdp {
  constructor(url) {
    this.ws = new WebSocket(url);
    this.nextId = 1;
    this.pending = new Map();
  }

  async open() {
    await new Promise((resolveOpen, rejectOpen) => {
      this.ws.addEventListener('open', resolveOpen, { once: true });
      this.ws.addEventListener('error', rejectOpen, { once: true });
    });
    this.ws.addEventListener('message', (event) => {
      const message = JSON.parse(event.data);
      if (!message.id) return;
      const pending = this.pending.get(message.id);
      if (!pending) return;
      this.pending.delete(message.id);
      if (message.error) pending.reject(new Error(message.error.message));
      else pending.resolve(message.result);
    });
  }

  send(method, params = {}, sessionId) {
    const id = this.nextId++;
    const payload = { id, method, params };
    if (sessionId) payload.sessionId = sessionId;
    return new Promise((resolveSend, rejectSend) => {
      this.pending.set(id, { resolve: resolveSend, reject: rejectSend });
      this.ws.send(JSON.stringify(payload));
    });
  }

  close() {
    this.ws.close();
  }
}

await new Promise((resolveListen) => server.listen(0, '127.0.0.1', resolveListen));
const port = server.address().port;
const profile = await mkdtemp(join(tmpdir(), 'deck-pdf-'));
let child;
let cdp;

try {
  child = spawn(
    chrome,
    [
      '--headless=new',
      '--disable-gpu',
      '--no-sandbox',
      '--disable-dev-shm-usage',
      '--hide-scrollbars',
      '--no-first-run',
      '--remote-debugging-port=0',
      `--user-data-dir=${profile}`,
      'about:blank',
    ],
    { stdio: ['ignore', 'ignore', 'pipe'] },
  );

  let browserWs;
  child.stderr.on('data', (chunk) => {
    const match = /DevTools listening on (ws:\/\/\S+)/.exec(chunk.toString());
    if (match) browserWs = match[1];
  });
  await waitFor(() => browserWs, 15000, 'DevTools Protocol');

  cdp = new Cdp(browserWs);
  await cdp.open();

  const { targetId } = await cdp.send('Target.createTarget', {
    url: `http://127.0.0.1:${port}/index.html?print-pdf`,
  });
  const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
  await cdp.send('Page.enable', {}, sessionId);
  await cdp.send('Runtime.enable', {}, sessionId);

  await waitFor(
    async () => {
      const result = await cdp.send(
        'Runtime.evaluate',
        {
          expression: `(() => {
            const root = document.querySelector('#root');
            const reveal = document.querySelector('.reveal');
            return document.readyState === 'complete'
              && !!reveal && reveal.classList.contains('ready')
              && !!root && root.clientHeight > 0
              && document.querySelectorAll('.reveal .slides section').length > 0;
          })()`,
          returnByValue: true,
        },
        sessionId,
      );
      return result.result.value === true;
    },
    20000,
    'готовности Reveal',
  );

  await cdp.send(
    'Runtime.evaluate',
    { expression: 'document.fonts.ready.then(() => true)', awaitPromise: true, returnByValue: true },
    sessionId,
  );
  await delay(1200);

  const { data } = await cdp.send(
    'Page.printToPDF',
    {
      printBackground: true,
      preferCSSPageSize: true,
      marginTop: 0,
      marginBottom: 0,
      marginLeft: 0,
      marginRight: 0,
    },
    sessionId,
  );
  const pdf = Buffer.from(data, 'base64');
  if (pdf.length < 10_000) throw new Error(`PDF слишком маленький: ${pdf.length} байт`);
  await writeFile('course.pdf', pdf);

  const pages = (pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g) || []).length;
  console.log(`PDF: course.pdf (${pages} страниц, ${pdf.length} байт)`);
} finally {
  try {
    await cdp?.send('Browser.close');
  } catch {
    // Браузер мог уже закрыться.
  }
  cdp?.close();
  child?.kill('SIGTERM');
  server.close();
  await rm(profile, { recursive: true, force: true });
}
