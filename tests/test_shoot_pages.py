"""tools/shoot_pages.py: static source checks (it needs a browser and a server, so it is not run here)."""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))


def _src():
    path = ROOT / "tools" / "shoot_pages.py"
    assert path.exists(), "tools/shoot_pages.py is missing"
    return path.read_text(encoding="utf-8")


def _const(name):
    src = _src()
    start = src.index(f"{name} = ") + len(f"{name} = ")
    end = src.index("\n", start)      # each of these constants sits on one line
    return ast.literal_eval(src[start:end].strip())


def test_shots_use_the_fictional_sample_only_and_never_read_user_data():
    src = _src()
    assert "home_sample" in src      # the app's own sample button loads sample_data/sample_transactions.csv
    for banned in ("set_input_files", "read_csv", "home_upload", ".csv"):
        assert banned not in src, banned
    assert not re.search(r"(?<![\w.])open\(", src)      # no file is opened (urlopen on the local health URL is fine)
    assert not re.search(r"(?<!sample_)data/", src)      # no path into the real data folder


def test_server_is_always_stopped_even_after_an_error():
    src = _src()
    assert "subprocess.Popen" in src and "--server.port" in src and "headless" in src
    assert '"--server.address", "localhost"' in src
    assert "finally:" in src
    tail = src[src.index("finally:"):]
    assert "terminate()" in tail and "wait(timeout=20)" in tail and "kill()" in tail
    assert tail.index("terminate()") < tail.index("wait(timeout=20)") < tail.index("kill()")


def test_it_has_the_app_dir_guide_and_out_options():
    src = _src()
    for flag in ("--app-dir", "--guide", "--out"):
        assert flag in src, flag


def test_page_shots_cover_how_to_use_home_and_spending_at_two_widths():
    assert tuple(_const("WIDTHS")) == (390, 1280)
    pages = _const("PAGES")
    assert set(pages) == {"how-to-use", "home", "spending"}
    src = _src()
    assert 'f"{name}-{width}.png"' in src
    assert "full_page=True" in src


def test_home_loaded_shot_is_taken_after_spending_in_the_same_session():
    src = _src()
    body = src[src.index("def shoot_pages"):src.index("def main")]
    assert "home-loaded" in body
    assert body.index('name == "spending"') < body.index("home-loaded")      # after the sample is loaded
    assert "new_context" in body and body.count("new_context") == 1         # the same session per width
    assert 'f"{name}-{width}.png"' in src


def test_go_home_opens_the_phone_menu_when_the_top_nav_is_collapsed():
    src = _src()
    body = src[src.index("def go_home"):src.index("def to_top")]
    assert "stExpandSidebarButton" in body      # at 390 the nav lives behind the Menu button
    assert body.index("stExpandSidebarButton") < body.index("click()")


def test_guide_shots_are_step_1_to_5_at_1280_by_800():
    steps = _const("GUIDE_SHOTS")
    assert len(steps) == 5
    src = _src()
    assert 'f"step-{n}.png"' in src and "assets" in src and "guide" in src
    assert "1280" in src and "800" in src
    # the steps and their links live in core/help.py (shared with the help panel); guide.py draws them
    guide = ((ROOT / "app_pages" / "guide.py").read_text(encoding="utf-8")
             + (ROOT / "core" / "help.py").read_text(encoding="utf-8"))
    for n, slug in enumerate(steps, start=1):
        assert slug in guide, (n, slug)     # each shot is a page that guide step links to


def test_every_guide_step_navigates_to_its_own_distinct_page():
    steps = _const("GUIDE_SHOTS")
    assert len(set(steps)) == len(steps)      # no two steps target the same slug
    src = _src()
    nav = src[src.index("NAV_GROUP = "):src.index("MAX_HEIGHT")]      # NAV_GROUP and READY span lines
    for slug in steps:
        assert f'"{slug}":' in nav, slug
    body = src
    body = body[body.index("def shoot_guide"):]
    body = body[:body.index("finally:")]
    # step 3 once skipped go() because "the sample leaves us on Spending", but step 2 had moved to Upload,
    # so step-3.png was a second Upload shot. Every step must navigate.
    assert "if slug" not in body and "n != " not in body
    loop = body[body.index("for n, slug"):]
    assert re.search(r"^\s{12}go\(page, slug\)", loop, re.M)
