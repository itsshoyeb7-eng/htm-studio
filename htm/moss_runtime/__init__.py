"""MOSS-TTS-Nano ONNX runtime (OpenMOSS-Team, Apache-2.0).

Vendored from the upstream ONNX inference code so HTM Studio can clone
the reference voice locally and free (~30 min voice per episode on CPU,
vs ~4.5 h for Chatterbox). Model weights are NOT in this repo: they
download once (~728 MB) from Hugging Face on first use, or can be
placed manually — see README "Voice engines".
"""
