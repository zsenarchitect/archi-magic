// One command: model JSON to a public page, a tour video and a PDF of
// stills (issue #324). It never publishes. The user does that step.
// Usage: node share-pack.mjs <model.json> <out folder> [--title T] [--deny WORD]... [--browser PATH]
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join, resolve } from 'node:path';
import { execFileSync } from 'node:child_process';
import { validateData } from '../viewer/build.mjs';
import { publicModel, privateWords, findLeaks, modelStrings, pdfTexts } from './public_model.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const NO_BROWSER = 'No local browser: install Playwright and Chromium (npm install -g playwright; npx playwright install chromium), then run this command again.';
const fail = message => { console.error(message); process.exit(1); };

const args = process.argv.slice(2);
const deny = [];
const files = [];
let title = 'Model', executablePath;
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--title') title = args[++i] || title;
  else if (args[i] === '--deny') deny.push(args[++i] || '');
  else if (args[i] === '--browser') executablePath = args[++i];
  else files.push(args[i]);
}
if (files.length !== 2) fail('Usage: node share-pack.mjs <model.json> <out folder> [--title T] [--deny WORD]... [--browser PATH]');
const [input, outDir] = files.map(f => resolve(f));

const data = JSON.parse(readFileSync(input, 'utf8'));
const problems = validateData(data);
if (problems.length) fail('Invalid model JSON: ' + problems.join(' '));
const { model, dropped } = publicModel(data, { title });
const leaks = findLeaks(modelStrings(model), { words: privateWords(data), deny });
if (leaks.length) fail('Stopped, no output written. Private text is in the public model: ' + leaks.join(', '));

async function openBrowser() {
  let chromium;
  for (const name of ['playwright', 'playwright-core']) {
    try { ({ chromium } = createRequire(import.meta.url)(name)); break; } catch { /* try the next name */ }
  }
  if (!chromium) return null;
  const gl = ['--ignore-gpu-blocklist', '--enable-unsafe-swiftshader'];
  // Chrome and Edge can record MP4. The bundled Chromium records WebM.
  const tries = executablePath ? [{ executablePath }] : [{ channel: 'chrome' }, { channel: 'msedge' }, {}];
  for (const options of tries) {
    try { return await chromium.launch({ ...options, args: gl }); } catch { /* try the next browser */ }
  }
  return null;
}
const browser = await openBrowser();
if (!browser) fail(NO_BROWSER);

const written = [];
try {
  mkdirSync(outDir, { recursive: true });
  const publicJson = join(outDir, 'public.json');
  const pageFile = join(outDir, 'page.html');
  writeFileSync(publicJson, JSON.stringify(model)); written.push(publicJson);
  const build = join(here, 'build-viewer.mjs');
  let offline = true;
  try { createRequire(import.meta.url).resolve('three'); } catch { offline = false; }
  execFileSync(process.execPath, [build, ...(offline ? ['--offline'] : []), publicJson, pageFile], { stdio: 'pipe' });
  written.push(pageFile);

  const context = await browser.newContext({ viewport: { width: 1280, height: 720 }, acceptDownloads: true });
  // The page follows the time of day. Pin the light theme, so a night run looks the same.
  await context.addInitScript(() => {
    localStorage.setItem('am-theme-override', JSON.stringify({ theme: 'paper', until: Date.now() + 36e5 }));
  });
  const page = await context.newPage();
  await page.goto(pathToFileURL(pageFile).href);
  await page.waitForFunction('window.__bim && window.__bim.stills', null, { timeout: 60000 });

  const save = async (button, timeout, name) => {
    const [download] = await Promise.all([page.waitForEvent('download', { timeout }), page.click(button)]);
    const ext = download.suggestedFilename().split('.').pop();
    const target = join(outDir, name + '.' + ext);
    await download.saveAs(target); written.push(target);
    return target;
  };
  const pdf = await save('#slidesbtn', 120000, 'stills');
  const pdfLeaks = findLeaks(pdfTexts(readFileSync(pdf)), { deny });
  if (pdfLeaks.length) throw new Error('Private text is in the PDF: ' + pdfLeaks.join(', '));

  console.log('recording the tour, about 75 s...');
  const started = Date.now();
  const video = await save('#recordbtn', 600000, 'tour');
  const seconds = Math.round((Date.now() - started) / 1000);
  await browser.close();

  console.log('page:   ' + pageFile + (offline ? '' : ' (loads Three.js from the internet)'));
  console.log('video:  ' + video + ' (about ' + seconds + ' s)');
  console.log('stills: ' + pdf);
  if (!video.endsWith('.mp4')) console.log('WARNING: this browser recorded WebM, not MP4. Use Chrome or Edge for MP4.');
  if (seconds < 60 || seconds > 90) console.log('WARNING: the video is not 60-90 s. A slow GPU makes the tour longer.');
  if (dropped.paths || dropped.kindChanged) {
    console.log('dropped: ' + dropped.paths + ' path(s) of unknown kind, ' + dropped.kindChanged + ' surface kind(s)');
  }
  console.log('Text check passed. Look at the video and the stills before you share them: the check reads no pixels.');
  console.log('Nothing is published. To get a public link, publish page.html yourself (recipes/public-embed.md).');
} catch (error) {
  await browser.close().catch(() => {});
  for (const file of written) if (existsSync(file)) rmSync(file);
  fail('Stopped, outputs removed. ' + String(error.message || error).split('\n')[0]);
}
