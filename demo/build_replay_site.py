"""Phase 4: write docs/replay/ (plain HTML, no server, no JavaScript) from demo/replays/*.json.

    python demo/build_replay_site.py [--out docs/replay] [--repo-url https://github.com/<owner>/<repo>]

Every page is labelled as a replay. All recorded text (model-written code, tool output) is
HTML-escaped. Exits 2 if there are no replays to publish (pass --allow-empty to write a page that
says so). Nothing here calls a model or needs a key.
"""

from __future__ import annotations

import argparse
import html
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from demo.core import Config, load_allowlist, load_replay, replay_banner  # noqa: E402

CSS = """body{margin:0;font:16px/1.5 system-ui,sans-serif;background:#fbfbfa;color:#1d2327}
main{max-width:56rem;margin:0 auto;padding:1.5rem 1rem 3rem}
.banner{margin:.75rem 0;padding:.6rem .8rem;border-left:5px solid #1f4e8c;background:#fff;font-weight:600}
.card{background:#fff;border:1px solid #d9dde0;border-radius:8px;padding:.6rem .9rem;margin:.6rem 0}
pre{padding:.6rem;overflow:auto;background:#f3f4f2;border:1px solid #d9dde0;border-radius:6px;font:13px/1.45 ui-monospace,Menlo,Consolas,monospace;white-space:pre-wrap;word-break:break-word}
.ok{color:#14683a}.warn{color:#8a5a00}.bad{color:#a3262a}.muted{color:#5b6670;font-size:.92rem}
footer{margin-top:2.5rem;padding-top:1rem;border-top:1px solid #d9dde0;font-size:.9rem;color:#5b6670}
summary{cursor:pointer}a{color:#1f4e8c}"""


def e(x) -> str:
    return html.escape("" if x is None else str(x))


def footer(repo_url: str) -> str:
    base = repo_url.rstrip("/")
    if base.startswith(("https://", "http://")):
        links = (f'<a href="{e(base)}/tree/main/docs/evidence">eval reports</a> &middot; '
                 f'<a href="{e(base)}/blob/main/README.md#limitations">Limitations</a>')
    else:
        links = "eval reports (docs/evidence in the repository) &middot; Limitations (README, Limitations section)"
    return (f"<footer><p>This is a static replay: no server, no live runs. Inference: Nemotron models on Nebius Token "
            f"Factory (inference only); generated tests ran in a local bubblewrap sandbox. Details: {links}.</p></footer>")


def page(title: str, body: str, repo_url: str) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{e(title)}</title><style>{CSS}</style></head><body><main>{body}{footer(repo_url)}</main></body></html>\n")


def verdict_label(v) -> tuple:
    if not v:
        return "rejected before running", "warn"
    if v.get("verified"):
        return "verified: passed and executed the gap", "ok"
    if v.get("status") == "pass":
        return "passed but never executed the gap", "warn"
    return ("failed", "bad") if v.get("status") == "fail" else ("error", "bad")


def render_case(case_label: str, replay: dict, repo_url: str) -> str:
    res = replay["result"]
    parts = [f"<p><a href=\"index.html\">&larr; all cases</a></p><h1>{e(case_label)}</h1>",
             f'<div class="banner">{e(replay_banner(replay))} (static copy)</div>', "<h2>1. Gaps</h2>"]
    recs = res.get("records", [])
    counts = res.get("counts")
    if counts and counts.get("gaps_found") == 0:
        parts.append("<p>No gaps found: every new line was already covered. Nothing to generate.</p>")
    for rec in recs:
        g = rec["gap"]
        closed = rec.get("final_status") == "verified_pass"
        parts.append(f'<div class="card"><strong>{e(g.get("label") or g.get("file"))}</strong> '
                     f'<span class="{"ok" if closed else "warn"}">[{"closed" if closed else "not closed"}]</span></div>')
    parts.append("<h2>2. Attempts</h2>")
    for rec in recs:
        g = rec["gap"]
        parts.append(f'<div class="card"><strong>{e(g.get("label") or g.get("file"))}</strong>')
        for a in rec.get("attempts", []):
            label, cls = verdict_label(a.get("verdict"))
            msg = a["verdict"]["message"] if a.get("verdict") else "The generated code failed the static checks and was not run."
            parts.append(f'<details><summary class="{cls}">Attempt {e(a.get("attempt"))} ({e(a.get("tier"))}): {e(label)}</summary>'
                         f"<pre>{e(msg)}</pre><pre>{e(a.get('code'))}</pre></details>")
        parts.append("</div>")
    if counts:
        parts.append(f'<p class="muted">{e(counts["gaps_found"])} gap(s), {e(counts["tests_generated"])} test(s) generated, {e(counts["verified"])} verified.</p>')
    parts.append(f"<h2>3. Final report</h2><pre>{e(res.get('report_markdown'))}</pre>")
    return page(f"Replay: {case_label}", "".join(parts), repo_url)


def build(cfg: Config, out: Path, repo_url: str, allow_empty: bool = False) -> int:
    cases = load_allowlist(cfg.allowlist_path)
    out.mkdir(parents=True, exist_ok=True)
    rows, written = [], 0
    for cid, case in cases.items():
        replay = load_replay(cfg.replays_dir, cid)
        target = out / f"{cid}.html"
        if replay is None:
            target.unlink(missing_ok=True)
            rows.append(f"<li>{e(case.label)} <span class=\"muted\">(no replay recorded yet)</span></li>")
            continue
        target.write_text(render_case(case.label, replay, repo_url))
        written += 1
        rows.append(f'<li><a href="{e(cid)}.html">{e(case.label)}</a> <span class="muted">[{e(case.kind)}] '
                    f"{e(replay_banner(replay))}</span></li>")
    if written == 0 and not allow_empty:
        print("no replays recorded: nothing to publish (run demo/record_replays.py, or pass --allow-empty)", file=sys.stderr)
        return 2
    body = ("<h1>Verified Test-Gap Agent: replays</h1>"
            "<p>Recorded runs of the agent on the demo cases. Each page shows the gaps found, every attempt and the final report. "
            "These are replays, not live runs. A test counts as verified only if it passes, executes the gap and asserts something; "
            "that does not mean it catches every bug.</p><ul>" + "".join(rows) + "</ul>")
    (out / "index.html").write_text(page("Verified Test-Gap Agent: replays", body, repo_url))
    print(f"wrote {written} case page(s) and index.html to {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cfg = Config.from_env()
    ap.add_argument("--out", default=str(cfg.repo_root / "docs" / "replay"))
    ap.add_argument("--repo-url", default=os.environ.get("VTGA_REPO_URL", ""))
    ap.add_argument("--allow-empty", action="store_true")
    a = ap.parse_args()
    return build(cfg, Path(a.out), a.repo_url, a.allow_empty)


if __name__ == "__main__":
    sys.exit(main())
