"""Exercise rejection on temporary copies, never modify the measured cohort."""
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from verify import digest, verify

source, release, control = map(Path, sys.argv[1:4])
expected = sys.argv[4]
verify(source, release, control, expected)

with TemporaryDirectory() as tmp:
    folder = Path(tmp) / 'copies'
    shutil.copytree(source, folder)
    report = folder / 'report.json'
    original = report.read_bytes()

    def reject(reason, checksum=expected, transcript=control):
        try:
            verify(folder, release, transcript, checksum)
        except ValueError as error:
            if str(error) != reason:
                raise
            print('Rejected:', reason)
            return
        raise AssertionError(f'Accepted tampering: {reason}')

    one, three = folder / 't1.wav', folder / 't3.wav'
    a, b = one.read_bytes(), three.read_bytes()
    one.write_bytes(b)
    three.write_bytes(a)
    reject('PCM hash')
    three.write_bytes(b)
    one.write_bytes(a[:-1] + bytes([a[-1] ^ 1]))
    reject('PCM hash')
    one.write_bytes(a)
    fake = folder / 'changed.txt'
    fake.write_bytes(control.read_bytes() + b'\n')
    reject('control transcript', transcript=fake)
    report.write_bytes(original + b' ')
    reject('report digest')
    # Even with a fresh digest, altered schedule or input labels must fail.
    for key, value, reason in [('seed', 777, 'schedule'), ('ref', 1, 'schedule'),
                               ('text', 'changed', 'schedule'), ('i', 3, 'schedule'),
                               ('pcm16le', '0'*64, 'PCM hash'), ('rtf', -1, 'timing')]:
        obj = json.loads(original)
        lines = obj['log'].splitlines()
        row = json.loads(lines[6])
        row[key] = value
        lines[6] = json.dumps(row)
        obj['log'] = '\n'.join(lines)
        report.write_text(json.dumps(obj))
        reject(reason, digest(report.read_bytes()))
    for key in ('artifacts', 'engine', 'manifest', 'versions', 'network'):
        obj = json.loads(original)
        obj[key] = []
        report.write_text(json.dumps(obj))
        reject(key, digest(report.read_bytes()))
