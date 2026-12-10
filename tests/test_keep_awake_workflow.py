"""The keep-awake workflow: schedule, end-date guard, pinned actions, least privilege, no secrets.
Read as text (PyYAML is not a dependency here)."""

import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "keep-awake.yml"
REPRICE = WORKFLOWS / "reprice.yml"


def _text():
    return WORKFLOW.read_text(encoding="utf-8")


def _top_block(key):
    """Lines indented under a top-level `key:` line."""
    lines = _text().splitlines()
    i = lines.index(f"{key}:")
    out = []
    for ln in lines[i + 1:]:
        if ln and not ln.startswith((" ", "#")):
            break
        if ln.strip():
            out.append(ln.strip())
    return out


def _uses(text):
    return re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, re.M)


def test_runs_on_schedule_and_by_hand_only():
    block = _top_block("on")
    assert [b for b in block if b.endswith(":")] == ["schedule:", "workflow_dispatch:"]
    assert any(b.startswith('- cron: "17 */6 * * *"') for b in block)


def test_permissions_are_exactly_contents_read():
    assert _top_block("permissions") == ["contents: read"]


def test_concurrency_group_without_cancelling():
    block = _top_block("concurrency")
    assert "group: keep-awake" in block
    assert "cancel-in-progress: false" in block


def test_job_timeout_and_runner():
    text = _text()
    assert "    timeout-minutes: 10\n" in text
    assert "runs-on: ubuntu-latest" in text


def test_every_action_is_pinned_to_the_same_sha_as_reprice():
    mine = _uses(_text())
    theirs = _uses(REPRICE.read_text(encoding="utf-8"))
    assert len(mine) == 2
    for u in mine:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", u), u
        assert u in theirs, u


def test_checkout_does_not_persist_credentials():
    assert "persist-credentials: false" in _text()


def test_end_date_guard_is_the_first_step_and_gates_the_rest():
    text = _text()
    assert "2026-12-16" in text
    assert "TZ=America/New_York date +%F" in text
    steps = text.split("\n      - ")[1:]
    assert "id: guard" in steps[0] and "2026-12-16" in steps[0]
    assert "active=false" in steps[0]
    assert len(steps) >= 4
    for s in steps[1:]:
        assert "if: steps.guard.outputs.active == 'true'" in s, s[:60]


def test_playwright_is_pinned_exactly_and_the_script_runs():
    text = _text()
    assert re.search(r"pip install playwright==\d+\.\d+\.\d+\s", text)
    assert "python -m playwright install --with-deps chromium" in text
    assert "python tools/wake_app.py" in text


def test_no_secrets_tokens_or_expressions():
    text = _text()
    assert "secrets." not in text
    assert "github.token" not in text
    assert "${{" not in text
