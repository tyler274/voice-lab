"""Export aggregate results only. Never copy source text, identifiers, or audio."""

import csv
import json
import sys
from pathlib import Path
from statistics import median

batch = Path(sys.argv[1])
rows = json.loads((batch / "scores.json").read_text())
sim = json.loads((batch / "similarity.json").read_text())
with Path("dialogue.csv").open("w", newline="") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        [
            "engine",
            "case",
            "runs",
            "failures",
            "asr_mismatches",
            "clipped_files",
            "min_first_s",
            "median_first_s",
            "max_first_s",
            "median_rtf",
            "median_pause_ms",
            "median_similarity",
        ]
    )
    for engine in sorted({r["engine"] for r in rows}):
        scores = {s["wav"]: s["cosine"] for s in sim[engine]}
        for case in sorted({r["case"] for r in rows}):
            group = [r for r in rows if r["engine"] == engine and r["case"] == case]
            good = [r for r in group if not r["error"]]
            times = [r["first_s"] for r in good]
            cosine = [scores[r["wav"]] for r in good if r["wav"] in scores]
            writer.writerow(
                [
                    engine,
                    case,
                    len(group),
                    len(group) - len(good),
                    sum(r["wer"] > 0 for r in good),
                    sum(r["clipped"] > 0 for r in good),
                    *[round(fn(times), 3) for fn in (min, median, max)],
                    round(median(r["rtf"] for r in good), 3),
                    median(r["pause_ms"] for r in good),
                    round(median(cosine), 3) if cosine else "",
                ]
            )
with Path("live.csv").open("w", newline="") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        [
            "configuration",
            "seconds",
            "matched",
            "missed",
            "median_ms",
            "p95_ms",
            "max_ms",
            "over_500_ms",
            "underruns",
            "queue_growth_10ms_frames",
            "rss_change_mib",
            "pass",
        ]
    )
    for arg in sys.argv[2:]:
        name, path = arg.split("=", 1)
        m = json.loads((Path(path) / "summary.json").read_text())
        writer.writerow(
            [
                name,
                m["seconds"],
                m["matched"],
                len(m["missed"]),
                *m["delay_ms"],
                sum(r["delay_ms"] > 500 for r in m["onsets"] if r),
                len(m["failures"]),
                m["queue_growth_frames"],
                m["rss_change_mib"],
                m["pass"],
            ]
        )
