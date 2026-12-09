"""The daily reprice workflow: schedule, end-date guard, pinned actions, least privilege, push to main.
Read as text (PyYAML is not a dependency here)."""

import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "reprice.yml"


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


def test_runs_on_a_weekday_schedule_and_by_hand_only():
    block = _top_block("on")
    assert [b for b in block if b.endswith(":")] == ["schedule:", "workflow_dispatch:"]
    assert any(b.startswith('- cron: "30 21 * * 1-5"') for b in block)


def test_permissions_are_exactly_contents_write():
    assert _top_block("permissions") == ["contents: write"]


def test_a_concurrency_group_stops_overlapping_runs():
    assert any(b.startswith("group:") for b in _top_block("concurrency"))


def test_every_action_is_pinned_to_a_40_hex_sha():
    uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", _text(), re.M)
    assert len(uses) == 2
    for u in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", u), u


def test_end_date_guard_is_the_first_step_and_gates_the_rest():
    text = _text()
    assert 'REPRICE_UNTIL: "2026-12-16"' in text
    assert "runs-on: ubuntu-latest" in text
    parts = text.split("\n      - ")
    steps = parts[1:]
    assert "REPRICE_UNTIL" in steps[0] and "id: guard" in steps[0]
    for s in steps[1:]:
        assert "if: steps.guard.outputs.active == 'true'" in s, s[:60]


def _step(name):
    """Text of one step, from its `- name: <name>` line to the next step."""
    parts = _text().split("\n      - ")
    for p in parts:
        if p.startswith(f"name: {name}\n"):
            return p
    raise AssertionError(f"no step named {name!r}")


def test_job_runs_only_on_main():
    text = _text()
    job = text.split("  reprice:\n", 1)[1].split("    steps:", 1)[0]
    assert "\n    if: github.ref == 'refs/heads/main'\n" in "\n" + job


def test_checkout_uses_main_ref():
    assert "        with:\n          ref: main\n" in _step("Check out")


def test_checkout_does_not_persist_credentials():
    assert "          persist-credentials: false" in _step("Check out")


def test_commit_step_gets_token_from_github_token_env():
    step = _step("Commit and push changed docs")
    assert "        env:\n          GH_TOKEN: ${{ github.token }}\n" in step
    assert step.index("        env:") < step.index("        run: |")


def test_push_uses_token_url_to_head_main():
    assert (
        '          git push "https://x-access-token:${GH_TOKEN}'
        '@github.com/${GITHUB_REPOSITORY}.git" HEAD:main\n'
    ) in _text()


def test_commit_message_and_push_to_main():
    text = _text()
    assert "Reprice sample shadow numbers (as of" in text
    assert "python tools/reprice_sample.py" in text
    assert "docs/PRICES-AS-OF.md" in text and "docs/WRITEUP.md" in text
    assert "secrets." not in text


def test_no_expression_inside_run_scripts():
    runs = re.findall(r"run: \|\n((?:\s{10,}.*\n?)+)", _text())
    assert runs
    assert not any("${{" in r for r in runs)
