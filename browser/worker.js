async function probe() {
  const adapter = await navigator.gpu?.requestAdapter();
  const caps = {
    browser: navigator.userAgent, isolated: self.crossOriginIsolated,
    jspi: !!(WebAssembly.Suspending && WebAssembly.promising),
    webgpu: !!navigator.gpu, adapter: !!adapter,
    vendor: adapter?.info.vendor, architecture: adapter?.info.architecture,
    fallback: adapter?.info.isFallbackAdapter,
    f16: adapter?.features.has('shader-f16') ?? false,
    maxBuffer: adapter?.limits.maxBufferSize,
    maxBinding: adapter?.limits.maxStorageBufferBindingSize,
    wasm32: false,
  };
  try {
    new WebAssembly.Memory({initial: 1, maximum: 65536, shared: true});
    caps.wasm32 = true;
  } catch {}
  postMessage({caps});
  for (const k of ['isolated', 'jspi', 'webgpu', 'adapter', 'f16', 'wasm32']) {
    if (!caps[k]) throw Error(`Unsupported: ${k}`);
  }
  if (caps.fallback || caps.maxBinding < 128 * 1024 ** 2 || caps.maxBuffer < 256 * 1024 ** 2) {
    throw Error('Fallback device or insufficient GPU buffer limits');
  }
  const {instance} = await WebAssembly.instantiateStreaming(fetch('controller.wasm'));
  self.onmessage = ({data}) => {
    self.onmessage = null;
    run(data, instance.exports).catch(e => postMessage({error: String(e)}));
  };
  postMessage({ready: true});
}
probe().catch(e => postMessage({error: e.message}));

const digest = async bytes => new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)).toHex();
const prompts = [
  'A silver canoe drifted past the lighthouse just before noon.',
  'Please put seven yellow pencils beside the green notebook.',
];

async function run({model, refs, transcripts}, controller) {
  if (model?.size !== 1350296096) throw Error('Wrong GGUF byte count');
  if (refs.some(f => !f?.size || f.size > 16 * 1024 ** 2) || transcripts.some(t => !t)) {
    throw Error('Select two reference WAVs (up to 16 MiB each) and transcripts');
  }
  const wavs = await Promise.all(refs.map(f => f.arrayBuffer()));
  const hashes = await Promise.all(wavs.map(digest));
  if (hashes[0] === hashes[1]) throw Error('Identical control');
  const transcriptsSha256 = await Promise.all(transcripts.map(t => digest(new TextEncoder().encode(t))));
  postMessage({phase: 'Checking model SHA-256', hashes, transcriptsSha256});
  const bytes = new Uint8Array(await model.arrayBuffer());
  const sha256 = await digest(bytes);
  if (sha256 !== '0e5a721edd1b08d9067ef66f40ded609a6b14f5a8445c703f9869736cabd350a') {
    throw Error('Wrong GGUF checksum');
  }
  const requests = Array.from({length: controller.count()}, (_, i) => ({
    id: `t${i}`, language: 'en', text: prompts[controller.prompt(i)], seed: controller.seed(i),
    voice_ref: `/ref${controller.reference(i)}.wav`, reference_text: transcripts[controller.reference(i)],
  }));
  postMessage({phase: 'Cold start', modelBytes: bytes.length, sha256});
  const cold = performance.now();
  importScripts('audiocpp_cli.js');
  let mod, wall, start, completed = 0, prepare, lastError;
  function print(line) {
    const timing = line.match(/^\[TIMING\] request\.t(\d+)\.wall_ms (\S+)/);
    if (timing && +timing[1] === completed) {
      wall = +timing[2];
      start = performance.timeOrigin + performance.now() - wall;
    }
    if (line.startsWith('[TIMING] session.prepare_ms ')) prepare = +line.split(' ').at(-1);
    if (line !== `audio_out=/out/t${completed}.wav`) return;
    const i = completed++;
    if (!Number.isFinite(wall)) throw Error('Missing CLI timing');
    const audio = mod.FS.readFile(`/out/t${i}.wav`);
    postMessage({i, start, wall, audio, text: requests[i].text, seed: requests[i].seed,
      ref: controller.reference(i), heap: mod.HEAPU8?.byteLength ?? null,
      coldInitMs: i === 0 ? start - performance.timeOrigin - cold : undefined}, [audio.buffer]);
    wall = undefined;
  }
  mod = await createAudioCpp({locateFile: () => 'audiocpp_cli.wasm', mainScriptUrlOrBlob: new URL('audiocpp_cli.js', location.href).href,
    print, printErr: line => { lastError = line; }});
  mod.FS.mkdir('/out');
  mod.FS.writeFile('/model.gguf', bytes, {canOwn: true});
  wavs.forEach((wav, i) => mod.FS.writeFile(`/ref${i}.wav`, new Uint8Array(wav)));
  mod.FS.writeFile('/requests.json', JSON.stringify(requests));
  const status = await mod.callMain(['--task', 'tts', '--family', 'omnivoice', '--model', '/model.gguf',
    '--backend', 'webgpu', '--threads', '1', '--request-sequence', '/requests.json', '--out-dir', '/out', '--log']);
  if (status !== 0 || completed !== requests.length) throw Error(`CLI status ${status}, ${completed} WAVs: ${lastError}`);
  postMessage({completed, prepareMs: prepare});
}
