/**
 * Drives the real screen against the real Python service (with a test folder for reviews and,
 * optionally, invented models), using synthetic pictures only.
 *
 *   npm run e2e            the built page in Edge
 *   npm run e2e -- app     the built desktop app (npm run tauri build -- --no-bundle first)
 *
 * A story by its name:    node e2e/run.mjs app 'the real models'
 * That one needs the stored models and the graphics card, so it only runs when asked for.
 *
 * Both kinds can run at the same time. E2E_APP names another app to drive, such as release/RadGround.exe.
 *
 * Needs uv, Edge, and a finished `npm run build`. Everything it writes goes to e2e/work.
 */
import { spawn, spawnSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';
import { preview } from 'vite';

const path = (relative) => fileURLToPath(new URL(relative, import.meta.url));
const REPO = path('../..');
const inApp = process.argv[2] === 'app';
/** One folder per kind of run, so that both can run at the same time. */
const WORK = inApp ? 'work/app' : 'work/page';
const HOME = path(`${WORK}/home`);
const FILES = path(`${WORK}/files`);
const SAVED = path(`${WORK}/saved`);
const WEBVIEW = path(`${WORK}/webview`);
const APP_DATA = path(`${WORK}/appdata`);
const SHOTS = path(`${WORK}/shots`);
const PYTHON = `${HOME}/.venv/Scripts/python.exe`;
const APP = process.env.E2E_APP ?? path('../src-tauri/target/release/cxr-app.exe');
const NO_GPU = '--disable-gpu';

function run(command, ...args) {
  const { status } = spawnSync(command, args, { stdio: 'inherit' });
  if (status !== 0) throw new Error(`${command} ${args.join(' ')}`);
}

function prepare() {
  for (const folder of [FILES, SAVED, WEBVIEW, APP_DATA, `${HOME}/cxr`]) rmSync(folder, { recursive: true, force: true });
  cpSync(path('home'), HOME, { recursive: true });
  if (!process.argv[3]) rmSync(SHOTS, { recursive: true, force: true }); // one flow keeps the pictures of the others
  mkdirSync(SHOTS, { recursive: true });
  if (!existsSync(PYTHON)) {
    run('uv', 'venv', '--no-project', `${HOME}/.venv`);
    const packages = ['fastapi', 'uvicorn', 'python-multipart', 'pydantic', 'pydicom>=3', 'pillow', 'numpy', 'pyyaml'];
    run('uv', 'pip', 'install', '--python', PYTHON, ...packages);
  }
  run(PYTHON, path('files.py'), FILES);
}

const environment = (extra) => ({ ...process.env, E2E_REPO: REPO, E2E_FOUND: `${FILES}/found.json`, E2E_SAVED: SAVED, CXR_APP_DATA: APP_DATA, PYTHONDONTWRITEBYTECODE: '1', ...extra });

const opened = [];

/** A page that is connected to a service, and a way to stop both. */
async function open(extra = {}, size = { width: 1280, height: 720 }, scale = 1) {
  const all = await (inApp ? openApp(extra) : openBrowser(extra, size, scale));
  opened.push(all);
  return all;
}

async function openApp(extra) {
  const port = 19000 + Math.floor(Math.random() * 900);
  const app = spawn(APP, {
    env: environment({ CXR_HOME: HOME, WEBVIEW2_USER_DATA_FOLDER: `${WEBVIEW}/${port}`, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${port} ${NO_GPU}`, ...extra }),
  });
  const ended = new Promise((resolve) => app.on('exit', resolve));
  let browser;
  for (let i = 0; i < 60 && !browser; i++) {
    await new Promise((done) => setTimeout(done, 250));
    browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`).catch(() => undefined);
  }
  if (!browser) {
    app.kill();
    throw new Error(`no window, exit code ${app.exitCode}`);
  }
  const page = browser.contexts()[0].pages()[0];
  await page.waitForSelector('main');
  return { page, app, ended, stop: async () => (app.kill(), await ended) };
}

async function openBrowser(extra, viewport, deviceScaleFactor) {
  const token = randomBytes(32).toString('hex');
  const service = spawn(PYTHON, ['-m', 'cxr.api', '--port', '0'], { cwd: HOME, env: environment({ CXR_TOKEN: token, ...extra }) });
  service.stderr.pipe(process.stderr);
  const [line] = await new Promise((resolve) => createInterface(service.stdout).once('line', (text) => resolve([text])));
  const browser = await chromium.launch({ channel: 'msedge', args: [NO_GPU] });
  const page = await browser.newPage({ viewport, deviceScaleFactor });
  await page.goto('http://127.0.0.1:1420/');
  await page.waitForSelector('text=Layanan tidak berjalan');
  await page.getByRole('button', { name: 'Pengaturan' }).click();
  await page.getByText('Untuk pengembang').click();
  await page.getByLabel('Alamat').fill(`http://127.0.0.1:${JSON.parse(line).port}`);
  await page.getByLabel('Token (CXR_TOKEN)').fill(token);
  await page.getByRole('button', { name: 'Sambungkan' }).click();
  await page.waitForSelector('text=Terhubung.');
  await page.getByRole('button', { name: 'Tutup' }).click();
  return { page, stop: async () => (await browser.close(), service.stdin.end(), service.kill()) };
}

/** Like a click on the X of the window, which a page cannot do. */
const clickClose = (app) => run('powershell', '-NoProfile', '-Command', `[void](Get-Process -Id ${app.pid}).CloseMainWindow()`);

/** Types a path into the Windows dialog that is open, or cancels it. */
const answerDialog = (app, text = '') => run('powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', path('dialog.ps1'), String(app.pid), text);

/** Services of this test that are still running. */
function servicesLeft() {
  const query = "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object CommandLine -like '*cxr.api*' | ForEach-Object CommandLine";
  const { stdout } = spawnSync('powershell', ['-NoProfile', '-Command', query], { encoding: 'utf8' });
  return stdout.split(/\r?\n/).filter((line) => line.toLowerCase().includes(HOME.toLowerCase()));
}

const { flows } = await import('./flows.mjs');
let failures = 0;
const tools = {
  open,
  inApp,
  repo: REPO,
  clickClose,
  answerDialog,
  servicesLeft,
  killServices: () => run('powershell', '-NoProfile', '-Command', `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*cxr.api*' -and $_.CommandLine -like '*${HOME}*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }`),
  file: (name) => `${FILES}/${name}`,
  found: () => Object.values(JSON.parse(readFileSync(`${FILES}/found.json`, 'utf8'))),
  shot: (page, name) => page.screenshot({ path: `${SHOTS}/${inApp ? 'app-' : ''}${name}.png` }),
  reviews: () => readdirSync(SAVED, { recursive: true }).filter((name) => /^reviews.*\.json$/.test(String(name))),
  check(name, ok, detail = '') {
    if (!ok) failures++;
    console.log(ok ? '  ok  ' : '  FAIL', name, ok ? '' : detail);
  },
};

prepare();
const server = inApp ? null : await preview({ root: path('..'), logLevel: 'error' });
const wanted = process.argv[3];
for (const [name, flow] of Object.entries(flows)) {
  if (wanted ? name !== wanted : name.startsWith('the real models')) continue;
  console.log(name);
  rmSync(SAVED, { recursive: true, force: true }); // each story starts without reviews
  rmSync(APP_DATA, { recursive: true, force: true }); // and without recent files
  mkdirSync(SAVED);
  await flow(tools).catch((error) => tools.check(name, false, error.stack));
  await Promise.all(opened.splice(0).map(({ stop }) => stop().catch(() => {}))); // after a failure
}
await server?.close();
console.log(failures ? `${failures} failed` : 'all passed');
process.exit(failures ? 1 : 0);
