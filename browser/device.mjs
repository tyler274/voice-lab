// Run from the lab root. Local Chromium process, no remote inference or browser service.
import {chromium} from '../private/node_modules/playwright-core/index.mjs';
import {readFile, mkdir, writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {execFileSync, spawnSync} from 'node:child_process';

const origin = 'http://127.0.0.1:8163';
const run = process.argv[2] === 'run';
const hash = data => createHash('sha256').update(data).digest('hex');
const pin = JSON.parse(await readFile('browser/evidence.json'));
const git = (...args) => execFileSync('git', args, {encoding:'utf8'}).trim();
const commit = git('rev-parse', 'HEAD');
if (git('status', '--porcelain', '--', 'browser')) throw Error('Commit browser changes before testing');
const artifacts = {};
const versions = {
  node: process.version,
  playwright: JSON.parse(await readFile('private/node_modules/playwright-core/package.json')).version,
};
if (run) {
  const compiler = spawnSync('emcc', ['-v'], {encoding:'utf8'});
  if (compiler.status !== 0) throw Error('Run with the Emscripten flake package');
  const info = compiler.stdout + compiler.stderr;
  versions.emscripten = info.match(/^emcc .* (\S+)$/m)?.[1];
  versions.clang = info.match(/^clang version (\S+)/m)?.[1];
  versions.rustc = execFileSync('rustup', ['run', pin.versions.rustc, 'rustc', '-V'], {encoding:'utf8'}).split(' ')[1];
  if (git('-C', 'private/audio.cpp', 'rev-parse', 'HEAD') !== pin.engine) throw Error('Wrong engine revision');
}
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
await context.route('**/*', async route => {
  const req = route.request();
  const url = new URL(req.url());
  const ok = url.origin === origin && allowed.has(url.pathname) && !url.search &&
    req.method() === 'GET' && !req.postDataBuffer();
  network.push(ok ? url.pathname : 'blocked');
  if (!ok) {
    blocked++;
    return route.abort();
  }
  if (pin.artifacts[url.pathname]) {
    const response = await route.fetch({maxRedirects: 0});
    const body = await response.body();
    artifacts[url.pathname] = hash(body);
    if (!response.ok() || artifacts[url.pathname] !== pin.artifacts[url.pathname]) {
      blocked++;
      return route.abort();
    }
    return route.fulfill({response, body});
  }
  return route.continue();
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
    versions.chromium = browser.version();
    for (const [key, expected] of Object.entries(pin.versions)) {
      if (versions[key] !== expected) throw Error(`Unexpected ${key}: ${versions[key]}`);
    }
    const bytes = await readFile(`${release}/manifest.json`);
    if (hash(bytes) !== pin.manifest) throw Error('Unapproved manifest');
    const manifest = JSON.parse(bytes);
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
    const raw = await readFile(process.argv[4]);
    const control = raw.toString('utf8').trim();
    if (hash(raw) !== pin.control || hash(control) !== pin.control) throw Error('Wrong control transcript');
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
  const report = {commit, versions, artifacts, network, blocked, engine: pin.engine, manifest: pin.manifest,
    log: await status().catch(() => 'Page unavailable')};
  const serialized = JSON.stringify(report, null, 2);
  console.log(directory, hash(serialized), report);
  await writeFile(`${directory}/report.json`, serialized, {flag:'wx'});
  await browser.close();
}
