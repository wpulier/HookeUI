"""Compare matching microphone modes and test conditions without changing defaults.
Run with python -m bench.voice_journeys.compare /path/to/run /path/to/other/run.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path



def load(path: str) -> dict:
    p = Path(path)
    return json.loads((p / "result.json" if p.is_dir() else p).read_text())


def compare(results: list[dict]) -> str:
    plans = {r["about"].get("plan") for r in results}
    head = [f"{r['about'].get('voice')} ({r['about'].get('talk')}, {r['about'].get('reps')} runs)" for r in results]
    out = ["# Live partner journey: the voices against the standard", "",
           f"Plan {', '.join(sorted(p or '?' for p in plans))}. "
           + "; ".join(f"{h}: {r['about'].get('evidence', '')}, commit {r['about'].get('commit', '?')}, "
                       f"judged by {r['about'].get('judge', 'none')}" for h, r in zip(head, results))
           + ". Recorded audio is not Will in a room.", ""]
    if len({r["about"].get("judge") for r in results}) > 1:
        out += ["**Judged by different judges: the judged lines (false done, outcomes said, partner quality) are not "
                "comparable.**", ""]
    if len(plans) > 1:
        out += ["**Not comparable: the runs used different plans.**", ""]
    out += ["| Area | Line | Standard | " + " | ".join(head) + " |", "|---|---|---|" + "---|" * len(results)]
    boards = [{(l["area"], l["line"]): l for l in r["scoreboard"]} for r in results]
    for key, line in {k: v for board in boards for k, v in board.items()}.items():
        cells = []
        for board in boards:
            got = board.get(key)
            cells.append("missing" if got is None else f"{got['value']} **{got['result']}**")
        out.append(f"| {key[0]} | {key[1]} | {line['threshold']} | " + " | ".join(cells) + " |")
    for mode in ("open", "hold", "press"):
        group = [r for r in results if r["about"].get("talk") == mode]
        if not group:
            continue
        out += ["", f"**{mode.capitalize()} microphone trials**"]
        for r in group:
            missing = sum(1 for line in r["scoreboard"] if line["result"].startswith(("missing", "unknown", "unmeasured", "not measured")))
            label = "meets standard" if r["meets"] and not missing else "incomplete or below standard"
            out.append(f"- {r['about'].get('voice')} {label} · {missing} missing")
    out += ["", "Compare only matching microphone modes, plans, evidence and judges. No default change."]
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", nargs="+", help="run folders (or their result.json), GPT-Live first")
    parser.add_argument("--out", help="also write the board here")
    args = parser.parse_args()
    text = compare([load(p) for p in args.results])
    if args.out:
        Path(args.out).write_text(text)
    print(text)


if __name__ == "__main__":
    main()
