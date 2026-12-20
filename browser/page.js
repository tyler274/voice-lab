const el = id => document.getElementById(id);
const worker = new Worker('worker.js');
const log = data => el('status').textContent += '\n' + JSON.stringify(data);
const seen = new Set();
const controller = WebAssembly.instantiateStreaming(fetch('controller.wasm'));
let count = 0, failed = false;
function fail(error) {
  failed = true;
  worker.terminate();
  el('inputs').disabled = true;
  log({error: String(error)});
}
worker.onerror = e => fail(e.message);
worker.onmessage = async ({data}) => {
  try {
    if (data.error) return fail(data.error);
    if (!data.audio) {
      log(data);
      if (data.ready) el('inputs').disabled = false;
      return;
    }
    const {audio, start, ...metrics} = data;
    const player = document.createElement('audio');
    player.controls = true;
    const ready = new Promise((resolve, reject) => {
      player.oncanplay = resolve;
      player.onerror = () => reject(Error('Undecodable output'));
    });
    player.src = URL.createObjectURL(new Blob([audio], {type: 'audio/wav'}));
    await ready;
    const playableMs = performance.timeOrigin + performance.now() - start;
    // audio.cpp emits a canonical 44-byte header followed by mono PCM16LE.
    const pcm16le = new Uint8Array(await crypto.subtle.digest('SHA-256', audio.subarray(44))).toHex();
    const decoded = await new OfflineAudioContext(1, 1, 24000).decodeAudioData(audio.buffer);
    const pcm = decoded.getChannelData(0);
    if (seen.has(pcm16le)) throw Error('Duplicate PCM');
    seen.add(pcm16le);
    const rms = Math.sqrt(pcm.reduce((s, x) => s + x * x, 0) / pcm.length);
    const rtf = (await controller).instance.exports.rtf(metrics.wall, decoded.duration, rms);
    if (rtf < 0) throw Error('Invalid timing, short or silent output');
    if (failed) return;
    const row = document.createElement('p');
    const download = document.createElement('a');
    download.href = player.src;
    download.download = `t${metrics.i}.wav`;
    download.textContent = 'Save WAV';
    row.append(`Trial ${metrics.i} (ref ${metrics.ref}): ${metrics.text} `, player, download);
    el('results').append(row);
    log({...metrics, playableMs, seconds: decoded.duration, rms, rtf, pcm16le,
      pageJsHeapBytes: performance.memory?.usedJSHeapSize ?? null});
    if (++count === 6) log('Review speech, speaker identity and network trace manually. Not a pass.');
  } catch (e) { fail(e); }
};
el('run').onclick = () => {
  el('inputs').disabled = true;
  worker.postMessage({model: el('model').files[0], refs: ['primary', 'control'].map(k => el(k).files[0]),
    transcripts: ['a', 'b'].map(k => el(k).value.trim())});
};
