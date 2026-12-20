import argparse
import json
import os
import queue
import subprocess as sp
import threading
import time
from pathlib import Path

import numpy as np
import psutil
import soundfile as sf

p = Path("private")
now = time.monotonic
parser = argparse.ArgumentParser()
parser.add_argument(
    "--mic", help="Explicit PipeWire source name. No microphone is opened by default."
)
parser.add_argument("--seconds", type=int, default=300)
a = parser.parse_args()
name = "nihilux_" + str(os.getpid())
rate = 16000
folder = p / ("live-" + str(int(time.time())))
folder.mkdir()
children = []
logs = []
done = threading.Event()
frames = queue.Queue(maxsize=100)
stats = []
chunks = []
failures = []


def launch(cmd, **kw):
    proc = sp.Popen(cmd, **kw)
    children.append(proc)
    return proc


def route(node):
    launch(
        [
            "pw-loopback",
            "-n",
            node,
            "-c",
            "1",
            "-m",
            "[ MONO ]",
            "-l",
            "10",
            "-i",
            f"media.class=Audio/Sink node.name={node}_sink priority.session=1 node.description={node}_input",
            "-o",
            f"media.class=Audio/Source node.name={node} priority.session=1 node.description={node}",
        ]
    )
    for _ in range(60):
        if node in sp.check_output(["pactl", "list", "short", "sources"], text=True):
            return
        time.sleep(0.05)
    raise RuntimeError("PipeWire route did not start")


def stream(target, record):
    cmd = [
        "stdbuf",
        "-o0",
        "pw-cat",
        "-r" if record else "-p",
        "--target",
        target,
        "--raw",
        "--rate",
        "16000",
        "--channels",
        "1",
        "--channel-map",
        "MONO",
        "--format",
        "f32",
        "--latency",
        "10ms",
        "-P",
        "node.dont-reconnect=true",
        "-",
    ]
    return launch(
        cmd,
        stdout=sp.PIPE if record else sp.DEVNULL,
        stdin=sp.DEVNULL if record else sp.PIPE,
    )


def worker(fn, *args):
    def run():
        try:
            fn(*args)
        except (OSError, RuntimeError, queue.Full, ValueError) as ex:
            if not done.is_set():
                failures.append(str(ex))
                done.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def record(proc, key, forward):
    block = 0
    while not done.is_set():
        b = proc.stdout.read(640)
        if len(b) != 640:
            raise RuntimeError("Capture stopped")
        t = now()
        if not a.mic:
            logs.append((key, block, t, b))
        if forward:
            conv.stdin.write(b)
            conv.stdin.flush()
            # The 380 ms reserve was the only five-minute run without underruns.
            if block >= 38:
                try:
                    data = frames.get_nowait()
                except queue.Empty:
                    failures.append("underrun")
                    data = bytes(640)
                out.stdin.write(data)
                out.stdin.flush()
        block += 1


def drain():
    while not done.is_set():
        data = conv.stdout.read(640)
        if not data:
            raise RuntimeError("Conversion stopped")
        frames.put(data, timeout=1)


def diagnostics():
    for b in conv.stderr:
        line = b.decode().strip()
        if line.startswith("chunk "):
            if not a.mic:
                chunks.append([now(), *map(float, line.split()[1:])])
        else:
            print(line, flush=True)


def defaults():
    return [
        sp.check_output(["pactl", "get-default-" + k], text=True).strip()
        for k in ("source", "sink")
    ]


original = defaults()
try:
    conv = launch(
        [
            "private/convert",
            "private/target.wav",
            str(next(Path("audio.cpp/models/MeanVC2-GGUF").glob("*fp32.gguf"))),
        ],
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        stderr=sp.PIPE,
    )
    for line in conv.stderr:
        print(line.decode().strip(), flush=True)
        if line.strip() == b"ready":
            break
    else:
        raise RuntimeError("CUDA failed")
    worker(diagnostics)
    worker(drain)
    route(name)
    if not a.mic:
        route(name + "_replay")
    if defaults() != original:
        raise RuntimeError("Default routing changed")
    if a.mic and a.mic not in [
        l.split("\t")[1]
        for l in sp.check_output(
            ["pactl", "list", "short", "sources"], text=True
        ).splitlines()
    ]:
        raise ValueError("Unknown source")
    out = stream(name + "_sink", False)
    if not a.mic:
        monitor = stream(name, True)
        worker(record, monitor, "output", False)
        src, sr = sf.read(p / "source.wav", dtype="float32")
        assert sr == rate
        cycle = np.r_[np.zeros(16000, "f"), src, src, np.zeros(8000, "f")]
        replay = stream(name + "_replay_sink", False)

        def feed():
            for _ in range(1 + (a.seconds + 5) * rate // len(cycle)):
                replay.stdin.write(cycle.tobytes())
                replay.stdin.flush()

        worker(feed)
    capture = stream(a.mic or name + "_replay", True)
    worker(record, capture, "input", True)
    print("Virtual microphone:", name, "Ctrl+C stops it.", folder, flush=True)
    start = now()
    process = psutil.Process(conv.pid)
    while not done.wait(0.1):
        elapsed = now() - start
        if any(c.poll() is not None for c in children):
            raise RuntimeError("Audio process exited")
        if not a.mic:
            stats.append((elapsed, frames.qsize(), process.memory_info().rss))
            if elapsed >= a.seconds + 2:
                break
except KeyboardInterrupt:
    pass
finally:
    done.set()
    for c in reversed(children):
        if c.poll() is None:
            c.terminate()
    for c in children:
        try:
            c.wait(timeout=3)
        except sp.TimeoutExpired:
            c.kill()
            c.wait()
    if logs:
        for k in ("input", "output"):
            events = [(n, t, b) for key, n, t, b in logs if key == k]
            sf.write(
                folder / (k + ".wav"),
                np.frombuffer(b"".join(b for _, _, b in events), dtype="float32"),
                rate,
                subtype="FLOAT",
            )
            np.save(folder / k, np.array([(n, t) for n, t, _ in events]))
        (folder / "metrics.json").write_text(
            json.dumps(
                {
                    "stats": stats,
                    "chunks": chunks,
                    "failures": failures,
                    "seconds": a.seconds,
                }
            )
        )
        print(folder, len(chunks), len(failures), failures[:3], flush=True)
    assert defaults() == original
if failures:
    raise SystemExit(1)
