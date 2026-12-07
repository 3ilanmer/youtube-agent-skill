"""Checks on the pack itself: skill metadata, the shared blocks, and hooks.json."""
import glob, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = sorted(glob.glob(os.path.join(ROOT, "skills", "yt-*", "SKILL.md")))


def front(path):
    s = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n", s, re.S)
    assert m, f"{path} has no frontmatter"
    return m.group(1), s


def test_eleven_skills():
    assert len(SKILLS) == 11


def test_frontmatter_name_matches_folder():
    for p in SKILLS:
        fm, _ = front(p)
        name = re.search(r"^name:\s*(\S+)", fm, re.M).group(1)
        assert name == os.path.basename(os.path.dirname(p))
        assert re.search(r"^description:", fm, re.M)


def block(s, heading):
    i = s.find(heading)
    if i < 0: return None
    j = s.find("\n## ", i + 1)
    return s[i:j if j > 0 else None]


def test_shared_blocks_are_identical():
    # The pack copies these blocks into every skill so that each one works when copied alone.
    # This keeps the copies from drifting apart.
    for heading in ("## Before you write", "## The gate"):
        seen = {b for b in (block(front(p)[1], heading) for p in SKILLS) if b}
        assert len(seen) == 1, f"{heading} differs between skills"


def test_every_skill_ends_with_the_gate():
    for p in SKILLS:
        assert "**ship it, or change it?**" in open(p, encoding="utf-8").read()


def test_hooks_json():
    d = json.load(open(os.path.join(ROOT, "skills", "yt-script", "hooks.json"), encoding="utf-8"))
    assert len(d["hooks"]) == 21
    for h in d["hooks"]:
        for k in ("id", "name", "shape", "example", "fails_when", "match", "match_tr", "example_tr"):
            assert h.get(k), f"{h.get('id')} is missing {k}"
        for p in h["match"] + h["match_tr"]:
            re.compile(p)


def test_plugin_manifests_point_at_this_repo():
    for p in glob.glob(os.path.join(ROOT, ".claude-plugin", "*.json")):
        s = open(p, encoding="utf-8").read()
        json.loads(s)
        assert "Jakeschincariol/youtube-agent-skill" not in s
