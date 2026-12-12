"""Parser regression tests. Run: python3 tests/test_script_parse.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from htm import script_parse

# The exact script that failed on Shoyeb's PC (0 scenes / 0 lines):
FAILING = '''# Test Script — 30 seconds

## SCENE 1 — KITCHEN — MORNING

[NARRATION] {guilty} I forgot our anniversary. Again. Sarah said nothing all morning. {Sarah:cold} That silence scared me more than shouting.

[THOUGHT: Sarah] He forgot. Like always.

[NARRATION] So I cooked her favourite breakfast. Burnt the toast. Spilled the coffee. {Mia:laughing} Mia laughed so hard she fell off her chair.

[DIALOGUE: Sarah] Daniel... you never cook.

[NARRATION] {hopeful} Then she smiled. The first real smile in months.

[THOUGHT: Sarah] Maybe he is trying. Maybe I stay.

[NARRATION] {shocked} That night, I found the divorce papers in her drawer. Already signed.
'''
p = script_parse.parse_script(FAILING)
assert p["scenes"] == [1], p["scenes"]
assert len(p["lines"]) == 7, len(p["lines"])
assert p["lines"][0].template == "kitchen"
assert p["lines"][0].time_of_day == "morning"

# Header variants: hashes, case, separators
for hdr in ("### Scene 2 — The call (evening, dining room)",
            "## scene 2: hallway",
            "#### SCENE 2 - office - night",
            "## Scene 2 – bedroom"):
    p = script_parse.parse_script(hdr + "\n[NARRATION] Hello there.\n")
    assert p["scenes"] == [2] and len(p["lines"]) == 1, hdr
assert script_parse.parse_script(
    "## scene 2: hallway\n[NARRATION] Hi.\n")["lines"][0].template == "hallway"

# No scene header at all -> one implicit scene
p = script_parse.parse_script(
    "[NARRATION] No header here.\n[DIALOGUE: Sarah] None at all.\n")
assert p["scenes"] == [1] and len(p["lines"]) == 2

# Empty / junk -> zero lines (dashboard guard relies on this)
assert script_parse.parse_script("")["lines"] == []
assert script_parse.parse_script("just some notes\n")["lines"] == []
print("parser tests OK")
