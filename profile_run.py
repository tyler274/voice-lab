import asyncio
import cProfile
import json
import pstats
import sys
from pathlib import Path

import torch

p = Path("private").resolve()
text = json.loads((p / "clips.json").read_text())["trick"]["text"]
ref = json.loads((p / "clips.json").read_text())["target"]["text"]


async def profile():
    if sys.argv[1] == "box":
        sys.path.insert(0, str(Path("voicebox").resolve()))
        from backend import config

        config.set_data_dir(p / "data")
        from backend.database.session import get_db, init_db
        from backend.models import GenerationRequest
        from backend.routes.generations import stream_speech

        init_db()
        db = get_db()
        conn = next(db)
        req = GenerationRequest(
            profile_id=(p / "profile").read_text(),
            text=text,
            language="en",
            engine="omnivoice",
            seed=42,
            normalize=False,
            effects_chain=[],
        )

        async def call():
            response = await stream_speech(req, conn)
            return sum([len(b) async for b in response.body_iterator])
    else:
        from omnivoice import OmniVoice

        m = OmniVoice.from_pretrained(
            "k2-fsa/OmniVoice", device_map="cuda", dtype=torch.float16, load_asr=False
        )
        prompt = m.create_voice_clone_prompt(
            ref_audio=str(p / "target.wav"), ref_text=ref
        )

        async def call():
            torch.manual_seed(42)
            return len(
                m.generate(
                    text=text,
                    language="English",
                    voice_clone_prompt=prompt,
                    num_step=32,
                )[0]
            )

    print(await call())
    with cProfile.Profile() as pr:
        print(await call())
    pr.dump_stats(str(p / (sys.argv[1] + ".prof")))
    pstats.Stats(pr).strip_dirs().sort_stats("cumulative").print_stats(12)


asyncio.run(profile())
