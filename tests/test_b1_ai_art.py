"""B1 free AI scene-art mode: prompt, cache, fallback, quota.

No real Cloudflare key needed — the API call is stubbed with a
library art file as the fake generated image.
Run: python3 -m pytest tests/test_b1_ai_art.py  (or plain python3)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
from htm import b1, b1_ai_art  # noqa: E402

CFG = {"b1": {"scene_art": "auto", "seed": 42},
       "cloudflare": {"account_id": "acct", "api_token": "tok",
                      "model": b1_ai_art.MODEL, "steps": 4}}
NO_KEY = {"b1": {"scene_art": "auto", "seed": 42},
          "cloudflare": {"account_id": "", "api_token": ""}}


def _meta(text="Why does your brain love your phone?", idx=0):
    class Ln:
        pass
    ln = Ln()
    ln.id, ln.text, ln.b1, ln.emotions, ln.endcard = \
        f"l{idx}", text, None, {}, False
    return b1.plan_line(ln, idx)


def _fake_image_bytes():
    # a library scene stands in for the FLUX response
    from PIL import Image
    import io
    path = os.path.join(b1._ART_DIR, "phone-trap.webp")
    im = Image.open(path).convert("RGB")
    bg = Image.new("RGB", im.size, (255, 255, 255))
    bg.paste(im, mask=Image.open(path).convert("RGBA").getchannel("A"))
    buf = io.BytesIO()
    bg.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def test_prompt_style():
    p = b1_ai_art.scene_prompt(_meta())
    assert "stick figure" in p and "no text" in p
    assert "smartphone" in p
    ja = b1_ai_art.scene_prompt(_meta("スマホが気になる", 1))
    assert "smartphone" in ja and "スマホ" not in ja


def test_library_and_no_key_fallback():
    for cfg, mode in ((CFG, "library"), (NO_KEY, "auto"),
                      (NO_KEY, "ai")):
        metas = [_meta(idx=i) for i in range(3)]
        stats = b1_ai_art.prepare_scene_art(metas, cfg, mode=mode)
        assert stats["ai"] == 0 and stats["library"] == 3
        assert all(m["art_path"] is None for m in metas)
        assert all(m["art"] for m in metas)   # library pick intact


def test_ai_generate_and_cache():
    calls = []

    def fake(cfg, prompt, seed):
        calls.append(prompt)
        return _fake_image_bytes()

    metas = [_meta("Your phone steals your sleep", 10),
             _meta("Money cannot buy happiness", 11)]
    stats = b1_ai_art.prepare_scene_art(metas, CFG, mode="ai",
                                        _call=fake)
    assert stats["ai"] == 2 and stats["library"] == 0
    assert all(os.path.isfile(m["art_path"]) for m in metas)
    assert all(m["art_source"] == "ai" for m in metas)
    # second run: cache hit, zero new API calls
    metas2 = [_meta("Your phone steals your sleep", 10),
              _meta("Money cannot buy happiness", 11)]
    stats2 = b1_ai_art.prepare_scene_art(metas2, CFG, mode="ai",
                                         _call=fake)
    assert stats2["ai"] == 2 and stats2["ai_cached"] == 2
    assert len(calls) == 2


def test_429_fallback_stops_calling():
    calls = []

    def fake(cfg, prompt, seed):
        calls.append(prompt)
        raise b1_ai_art.ArtAPIError("Cloudflare HTTP 429: quota",
                                    status=429)

    metas = [_meta(f"Unique line number {i} about habits", 20 + i)
             for i in range(4)]
    stats = b1_ai_art.prepare_scene_art(metas, CFG, mode="auto",
                                        _call=fake)
    assert stats["ai"] == 0 and stats["library"] == 4
    assert stats["fallback"] == 4
    assert len(calls) == 1        # quota error: no per-line hammering
    assert all(m["art"] for m in metas)


def test_quota_warning():
    assert b1_ai_art.quota_warning(44, "auto") is None
    assert b1_ai_art.quota_warning(200, "library") is None
    assert "170" in b1_ai_art.quota_warning(200, "ai")


if __name__ == "__main__":
    test_prompt_style()
    test_library_and_no_key_fallback()
    test_ai_generate_and_cache()
    test_429_fallback_stops_calling()
    test_quota_warning()
    print("b1_ai_art tests OK")
