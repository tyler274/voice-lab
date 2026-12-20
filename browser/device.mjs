// Run from the lab root. Local Chromium process, no remote inference or browser service.
import {chromium} from '../private/node_modules/playwright-core/index.mjs';
import {readFile, mkdir, writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';

const origin = 'http://127.0.0.1:8163';
const run = process.argv[2] === 'run';
const directory = `private/proof-${Date.now()}`;
await mkdir(directory, {mode: 0o700});
const browser = await chromium.launch({
  executablePath: execFileSync('which', ['chromium'], {encoding:'utf8'}).trim(),
  headless: false, chromiumSandbox: true,
  ignoreDefaultArgs: ['--disable-dev-shm-usage'],
});
const context = await browser.newContext({serviceWorkers:'block'});
const page = await context.newPage();
const network = [];
const allowed = new Set(['/', '/page.js', '/worker.js', '/controller.wasm', '/audiocpp_cli.js', '/audiocpp_cli.wasm']);
let blocked = 0;
await context.route('**/*', route => {
  const req = route.request();
  const url = new URL(req.url());
  const ok = url.origin === origin && allowed.has(url.pathname) && !url.search &&
    req.method() === 'GET' && !req.postDataBuffer();
  network.push(ok ? url.pathname : 'blocked');
  if (!ok) blocked++;
  return ok ? route.continue() : route.abort();
});
page.on('pageerror', e => console.error(e.message));
page.on('console', m => { if (m.type() === 'error') console.error(m.text()); });
const status = () => page.locator('#status').innerText({timeout: 3000});
try {
  await page.goto(origin);
  await page.waitForFunction(() => /ready|error/.test(document.querySelector('pre').textContent));
  if (!(await status()).includes('"ready":true')) throw Error(await status());
  if (!run) {
    await page.click('#run');
    await page.waitForFunction(() => document.querySelector('pre').textContent.includes('Wrong GGUF byte count'));
    if (network.some(x => x.includes('audiocpp'))) throw Error('Premature engine load');
  } else {
    const release = resolve(process.argv[3]);
    const manifest = JSON.parse(await readFile(`${release}/manifest.json`, 'utf8'));
    if (manifest.version !== 1 || manifest.baseline !== '405aaebe903ed74113e088046658fdcb3a37bf41') {
      throw Error('Expected VL1 release');
    }
    async function verified(path) {
      const bytes = await readFile(`${release}/${path}`);
      if (createHash('sha256').update(bytes).digest('hex') !== manifest.sha256[path]) throw Error(`Invalid ${path}`);
      return bytes;
    }
    const refs = JSON.parse(await verified('references.json'));
    const primary = refs.find(r => r.clip === 'sources/target.wav').text;
    const control = (await readFile(process.argv[4], 'utf8')).trim();
    if (!primary || !control) throw Error('Missing transcript');
    for (const [key, file] of [['primary', 'target'], ['control', 'source']]) {
      const name = `${file}.wav`;
      await page.setInputFiles(`#${key}`, {name, mimeType:'audio/wav', buffer:await verified(`sources/${name}`)});
    }
    await page.fill('#a', primary);
    await page.fill('#b', control);
    await page.setInputFiles('#model', resolve('private/weights/OmniVoice-GGUF/omnivoice-q8_0.gguf'));
    await page.click('#run');
    await page.waitForFunction(() => {
      const log = document.querySelector('pre').textContent;
      return log.includes('"error"') || (log.includes('"completed":6') && log.includes('Review speech'));
    }, null, {timeout: 600000});
    if ((await status()).includes('"error"')) throw Error('Inference failed');
    for (const link of await page.locator('#results a').all()) {
      const pending = page.waitForEvent('download');
      await link.click();
      const download = await pending;
      await download.saveAs(`${directory}/${download.suggestedFilename()}`);
    }
  }
  if (blocked) throw Error('Unexpected request');
} finally {
  const commit = execFileSync('git', ['rev-parse', 'HEAD'], {encoding:'utf8'}).trim();
  const report = {commit, browser: browser.version(), network, blocked, log: await status().catch(() => 'Page unavailable')};
  console.log(directory, report);
  await writeFile(`${directory}/report.json`, JSON.stringify(report, null, 2));
  await browser.close();
}
