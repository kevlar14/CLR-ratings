"""Check the public pages and optionally refresh CSP after editing inline scripts."""
import base64
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def policy(page, scripts):
    hashes = []
    for script in scripts:
        digest = hashlib.sha256(script.encode()).digest()
        hashes.append("'sha256-" + base64.b64encode(digest).decode() + "'")
    rules = ["default-src 'none'", "base-uri 'none'", "object-src 'none'",
             "script-src " + " ".join(hashes), "script-src-attr 'none'"]
    if page == "index.html":
        rules += ["img-src 'self' data:", "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
                  "font-src https://fonts.gstatic.com", "form-action 'none'",
                  "connect-src https://docs.google.com/forms/ https://script.google.com/macros/s/ https://script.googleusercontent.com/"]
    else:
        rules += ["img-src data:", "style-src 'self' 'unsafe-inline'", "form-action 'none'",
                  "connect-src https://docs.google.com/forms/ https://docs.google.com/spreadsheets/"]
    return '<meta http-equiv="Content-Security-Policy" content="' + "; ".join(rules) + '">'


def check(page):
    path = ROOT / page
    html = path.read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert len(scripts) == html.count("<script") > 0
    assert not re.search(r"\b(?:RATINGS|SUPERLATIVE_RATINGS|SUPERLATIVE_WINS|PLAYER_PHOTOS)\s*=", html)
    assert "data:image/" not in html
    if page == "index.html":
        portraits, _ = json.JSONDecoder().raw_decode(html.split("var portraitFiles = ")[1])
        pools, _ = json.JSONDecoder().raw_decode(html.split("var POOLS = ")[1])
        assert set(portraits) <= {name for pool in pools.values() for name in pool}
        header = re.findall(r"background-image: url\((photos/[^)]+)\)", html)
        assert len(header) == 5
        assets = set(portraits.values()) | set(header)
        assert assets == {p.relative_to(ROOT).as_posix() for p in (ROOT / "photos").glob("*.jpg")}
    if page == "teams.html":
        roster, _ = json.JSONDecoder().raw_decode(html.split("const SNAPSHOT = ")[1])
        assert set(roster) == {"players", "sessions", "skills"}
        assert list(roster["players"]) == sorted(roster["players"], key=str.lower)
        for player in roster["players"].values():
            assert set(player) <= {"pool", "ext"}
            assert player["pool"] in ("Men", "Women")
            assert isinstance(player.get("ext", False), bool)
    expected = policy(page, scripts)
    actual = re.search(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">', html)
    assert actual and actual.start() < html.index("<link")
    assert '<meta name="referrer" content="no-referrer">' in html
    if actual.group() != expected:
        if sys.argv[1:] != ["--write"]:
            sys.exit(f"{page} needs updated script hashes. Run python3 tests/check.py --write")
        path.write_text(html.replace(actual.group(), expected), encoding="utf-8")
    print(f"{page} passed")


for filename in ("index.html", "teams.html"):
    check(filename)
