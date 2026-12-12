"""Chatterbox batch worker: load the clone model once, generate all jobs.

Usage: python3 chatterbox_worker.py jobs.json ref.wav
jobs.json: [{"text": ..., "out": "/path/to/line.wav"}, ...]
Prints "DONE <out>" per finished line. Run with PYTHONPATH pointing at the
user site-packages where chatterbox/torch live (voice.py sets this up).
"""
import json
import sys


def main():
    jobs = json.load(open(sys.argv[1]))
    ref_wav = sys.argv[2]
    import torch
    torch.set_num_threads(3)
    from chatterbox import ChatterboxTTS
    print("loading chatterbox model...", flush=True)
    model = ChatterboxTTS.from_pretrained(device="cpu")
    print(f"model loaded, {len(jobs)} lines to generate", flush=True)
    import torchaudio
    for job in jobs:
        wav = model.generate(job["text"], audio_prompt_path=ref_wav)
        torchaudio.save(job["out"], wav, model.sr)
        print(f"DONE {job['out']}", flush=True)


if __name__ == "__main__":
    main()
