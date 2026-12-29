"""The reviewer guide names files, settings and tests: each of them must exist, so the guide can't quietly go out of date."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "docs" / "START-HERE-for-reviewers.md").read_text(encoding="utf-8")
CODE = {p: p.read_text(encoding="utf-8") for d in ("solar", "premium", "tests", "tools") for p in (ROOT / d).glob("*.py")}
CODE.update({ROOT / n: (ROOT / n).read_text(encoding="utf-8") for n in ("app.py", "launch.py")})


def test_everything_the_guide_names_exists():
    named = set(re.findall(r"`([^`\n]+)`", GUIDE))
    everything = "\n".join(CODE.values())
    for n in sorted(named):
        if n.startswith("test_"):
            assert f"def {n}(" in everything, n
        elif re.fullmatch(r"[\w/. ]+\.(?:py|md|bat|vbs|txt)", n):
            assert (ROOT / n).exists() or any(p.name == n for p in CODE), n
        elif re.fullmatch(r"[a-z]+/", n):
            assert (ROOT / n).is_dir(), n
        elif re.fullmatch(r"\w+", n):
            assert re.search(rf"\b{n}\b", everything), n


def test_the_limits_in_the_guide_are_the_ones_in_the_code():
    from premium import team, users
    from solar import analysis, ingest
    for value, words in ((analysis.DEFAULTS["pin_far_m"], "Pin more than {} m"), (analysis.DEFAULTS["pin_same_m"], "within {} m of each other"),
                         (analysis.DEFAULTS["name_match"], "close spelling ({}"), (round(ingest.ACCEPT_SCORE * 100), "at least {}%"),
                         (team.EVERY, "every {} seconds"), (users.IDLE_HOURS, "after {} hours"), (f"{users.ROUNDS:,}", "{} rounds")):
        assert words.format(value) in GUIDE, words
