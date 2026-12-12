"""MOSS-TTS-Nano batch worker: one model load, lines sequential.

Run by htm/voice.py as a subprocess (keeps the ~4.8 GB peak RAM out of
the dashboard process):

    python3 moss_worker.py jobs.json ref.wav model_dir threads

jobs.json: [{"text": ..., "out": ...}, ...]
Prints "DONE <out>" per finished line, "DOWNLOADING ..." while the
one-time model download (~728 MB) runs, errors to stderr + exit 1.

The reference voice is read locally only — never uploaded anywhere.
Model weights download once from Hugging Face (OpenMOSS-Team,
Apache-2.0) into model_dir; they are git-ignored, never committed.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

REPOS = {
    "MOSS-TTS-Nano-100M-ONNX": "OpenMOSS-Team/MOSS-TTS-Nano-100M-ONNX",
    "MOSS-Audio-Tokenizer-Nano-ONNX":
        "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX",
}


def models_present(model_dir):
    return os.path.isfile(os.path.join(
        model_dir, "MOSS-TTS-Nano-100M-ONNX", "browser_poc_manifest.json"))


def ensure_models(model_dir):
    if models_present(model_dir):
        return
    print("DOWNLOADING MOSS voice model (~728 MB, first time only) — "
          "this can take a few minutes", flush=True)
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        raise SystemExit(
            "MOSS model files are missing and huggingface_hub is not "
            "installed. Install the free-voice dependencies:\n"
            "  python -m pip install -r requirements-moss.txt\n"
            "then Generate again (the model downloads automatically), "
            "or download manually from:\n"
            + "\n".join(f"  https://huggingface.co/{r}"
                        for r in REPOS.values())
            + f"\ninto: {model_dir}")
    for folder, repo in REPOS.items():
        snapshot_download(repo_id=repo,
                          local_dir=os.path.join(model_dir, folder))
    if not models_present(model_dir):
        raise SystemExit(f"MOSS model download did not complete in "
                         f"{model_dir}")
    print("DOWNLOADED MOSS voice model ready", flush=True)


def main():
    job_file, ref_wav, model_dir = sys.argv[1], sys.argv[2], sys.argv[3]
    threads = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    with open(job_file) as f:
        jobs = json.load(f)
    ensure_models(model_dir)
    try:
        from htm.moss_runtime.onnx_tts_runtime import OnnxTtsRuntime
    except ImportError as e:
        raise SystemExit(
            f"MOSS dependencies missing ({e}). Install them with:\n"
            "  python -m pip install -r requirements-moss.txt")
    # Sequential, one line at a time: peak RAM ~4.8 GB (measured).
    rt = OnnxTtsRuntime(model_dir=model_dir, thread_count=threads,
                        output_dir=os.path.join(model_dir, "..",
                                                "moss-output"))
    for job in jobs:
        rt.synthesize(text=job["text"], prompt_audio_path=ref_wav,
                      output_audio_path=job["out"],
                      sample_mode="fixed", do_sample=True, streaming=True,
                      enable_wetext=False, seed=42)
        print(f"DONE {job['out']}", flush=True)


if __name__ == "__main__":
    main()
