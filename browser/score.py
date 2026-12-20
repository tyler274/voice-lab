"""Read-only local checks. Run with the prepared lab's .tools (asr) and .omni (voice)."""
import json
import re
import sys
from pathlib import Path

mode, directory, release = sys.argv[1:]
folder = Path(directory)
sources = Path(release) / 'sources'
report = json.loads((folder / 'report.json').read_text())
metrics = [json.loads(line) for line in report['log'].splitlines() if '"rtf":' in line]
metrics.sort(key=lambda row: row['i'])
if [r['i'] for r in metrics] != list(range(6)) or report['blocked'] or '"completed":6' not in report['log']:
    raise SystemExit('Incomplete measurements or blocked network request')
if mode == 'asr':
    from faster_whisper import WhisperModel
    model = WhisperModel(str(Path(release).resolve().parents[1] / 'private/hf/hub/models--Systran--faster-whisper-small.en/snapshots/d1d751a5f8271d482d14ca55d9e2deeebbae577f'),
                         device='cpu', compute_type='int8', cpu_threads=3, local_files_only=True)

    def words(s):
        return re.findall('[a-z0-9]+', s.lower())

    def check(path, row):
        segments, _ = model.transcribe(str(path), language='en', beam_size=3, condition_on_previous_text=False)
        actual = ' '.join(s.text.strip() for s in segments)
        print(path.name, actual)
        return words(actual) == words(row['text'])
elif mode == 'voice':
    import numpy as np
    from resemblyzer import VoiceEncoder, preprocess_wav
    encoder = VoiceEncoder(device='cpu')

    def embed(path):
        return encoder.embed_utterance(preprocess_wav(path))

    held_out = np.array([embed(sources / f'{k}.wav') for k in ['trick', 'vacation']])
    control = embed(sources / 'source.wav')

    def check(path, row):
        v = embed(path)
        scores = [float((held_out @ v).mean()), float(control @ v)]
        print(path.name, scores)
        return scores[row['ref']] > scores[1 - row['ref']]
else:
    raise SystemExit('Choose asr or voice')
if not all([check(folder / f't{i}.wav', row) for i, row in enumerate(metrics)]):
    raise SystemExit('Review flagged results; not a pass')
