import json

from demo.build_replay_site import build, render_case
from demo.core import load_replay


def test_site_pages_escape_everything_recorded(rig, tmp_path):
    rig.write_replay(provenance="real_run")
    path = rig.cfg.replays_dir / "billing-toy.json"
    data = json.loads(path.read_text())
    evil = "</pre><script>alert(1)</script>"
    data["result"]["records"][0]["attempts"][0]["code"] = evil
    data["result"]["records"][0]["attempts"][0]["verdict"]["message"] = evil
    data["result"]["report_markdown"] = evil
    path.write_text(json.dumps(data))
    out = tmp_path / "site"
    assert build(rig.cfg, out, "https://github.com/o/r") == 0
    page = (out / "billing-toy.html").read_text()
    assert "<script>alert(1)" not in page and "&lt;script&gt;alert(1)" in page
    assert "REPLAY of a real run on 2026-10-20, commit abcdef1" in page
    assert "<script" not in (out / "index.html").read_text() and "billing-toy.html" in (out / "index.html").read_text()
    assert 'href="https://github.com/o/r/blob/main/README.md#limitations"' in page


def test_no_replays_means_no_silent_empty_site(rig, tmp_path, capsys):
    out = tmp_path / "site"
    assert build(rig.cfg, out, "") == 2
    assert not (out / "index.html").exists()
    assert "nothing to publish" in capsys.readouterr().err
    assert build(rig.cfg, out, "", allow_empty=True) == 0
    assert "no replay recorded yet" in (out / "index.html").read_text()


def test_a_page_for_a_case_whose_replay_was_removed_is_deleted(rig, tmp_path):
    rig.write_replay()
    out = tmp_path / "site"
    build(rig.cfg, out, "")
    assert (out / "billing-toy.html").exists()
    (rig.cfg.replays_dir / "billing-toy.json").unlink()
    build(rig.cfg, out, "", allow_empty=True)
    assert not (out / "billing-toy.html").exists()


def test_zero_gap_replays_are_shown_honestly(rig):
    rig.write_replay()
    replay = load_replay(rig.cfg.replays_dir, "billing-toy")
    replay["result"] = {"counts": {"gaps_found": 0, "tests_generated": 0, "verified": 0, "not_verified": 0, "errored": 0},
                        "records": [], "report_markdown": "No gaps found."}
    assert "every new line was already covered" in render_case("A PR with no gaps", replay, "")
