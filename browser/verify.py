"""Verify the pinned device cohort before running either offline scorer."""
import hashlib
import json
import math
import struct
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = json.loads((HERE / 'evidence.json').read_bytes())
MODEL = json.loads((HERE / 'checkpoints.json').read_bytes())['omnivoice_q8_0']
PROMPTS = ('A silver canoe drifted past the lighthouse just before noon.',
           'Please put seven yellow pencils beside the green notebook.')
# Independent oracle: (prompt, reference, seed), not labels from the report.
SCHEDULE = [(0, 0, 500), (0, 0, 501), (1, 0, 502), (0, 1, 501), (1, 1, 502), (0, 0, 503)]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(folder, release, control, expected_digest):
    raw = (folder / 'report.json').read_bytes()
    require(digest(raw) == expected_digest, 'report digest')
    report = json.loads(raw)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=HERE, text=True).strip()
    require(report['commit'] == head, 'commit')
    for field in ('versions', 'artifacts', 'engine', 'manifest'):
        require(report[field] == PIN[field], field)
    routes = ['/', '/page.js', '/worker.js', '/controller.wasm', *PIN['artifacts']]
    require(report['blocked'] == 0 and sorted(report['network']) == sorted(routes), 'network')
    raw = (release / 'manifest.json').read_bytes()
    require(digest(raw) == PIN['manifest'], 'release digest')
    files = json.loads(raw)['sha256']
    for name in ('references.json', 'sources/target.wav', 'sources/source.wav',
                 'sources/trick.wav', 'sources/vacation.wav'):
        require(digest((release / name).read_bytes()) == files[name], name)
    refs = json.loads((release / 'references.json').read_bytes())
    primary = next(r['text'] for r in refs if r['clip'] == 'sources/target.wav')
    require(digest(control.read_bytes()) == PIN['control'], 'control transcript')
    lines = report['log'].splitlines()
    require(lines[0] == 'Checking worker…' and len(lines) == 13, 'event count')
    events = [json.loads(line) for line in lines[1:]]
    caps, ready, inputs, model = events[:4]
    require(ready == {'ready': True} and caps['caps']['fallback'] is False and
            all(caps['caps'][k] is True for k in ('f16', 'webgpu', 'adapter', 'isolated', 'jspi', 'wasm32')), 'caps')
    require(inputs == {'phase': 'Checking model SHA-256',
                       'hashes': [files['sources/target.wav'], files['sources/source.wav']],
                       'transcriptsSha256': [digest(primary.encode()), PIN['control']]}, 'conditioning inputs')
    require(model == {'phase': 'Cold start', 'modelBytes': MODEL['bytes'],
                      'sha256': next(iter(MODEL['sha256'].values()))}, 'model')
    # Decoding the last blob can finish after the worker reports completion.
    require({'completed': 6} in events[4:] and
            'Review speech, speaker identity and network trace manually. Not a pass.' in events[-2:], 'completion')
    events.remove({'completed': 6})
    rows = events[4:10]
    for i, (prompt, ref, seed) in enumerate(SCHEDULE):
        row = rows[i]
        require((row['i'], row['text'], row['ref'], row['seed']) == (i, PROMPTS[prompt], ref, seed), 'schedule')
        wav = (folder / f't{i}.wav').read_bytes()
        pcm = wav[44:]
        header = struct.pack('<4sI8sIHHIIHH4sI', b'RIFF', len(wav)-8, b'WAVEfmt ', 16,
                             1, 1, 24000, 48000, 2, 16, b'data', len(pcm))
        require(wav[:44] == header and len(pcm) % 2 == 0, 'PCM16 header')
        require(digest(pcm) == row['pcm16le'] == PIN['pcm16le'][i], 'PCM hash')
        seconds = len(pcm) / 48000
        require(seconds >= .25 and seconds == row['seconds'], 'duration')
        rms = math.sqrt(sum(x*x for x, in struct.iter_unpack('<h', pcm)) / (len(pcm)/2)) / 32768
        require(rms >= .001 and math.isclose(row['rms'], rms, rel_tol=.0001), 'RMS')
        require(math.isfinite(row['playableMs']) and row['playableMs'] >= row['wall'] > 0 and
                math.isclose(row['rtf'], row['wall'] / (seconds * 1000)), 'timing')
        require(('coldInitMs' in row) == (i == 0) and
                (i or 0 < row['coldInitMs'] < math.inf), 'cold start')
    return rows
