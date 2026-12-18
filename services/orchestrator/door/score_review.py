"""A retrospective describes the available evidence. Only a predeclared Study rule can accept a challenger."""

import csv
import hashlib
import io
import json
import math

from ..matrix_capability_runs import _input
from ..scientific_files import CHUNK_BYTES

METRICS = {
    "pds_cosine": 1,
    "expr_mse_unbiased_capped_norm": -1,
    "de_wilcoxon_lfc_nmae": -1,
    "de_wilcoxon_direction_fidelity_yield_raw": 1,
    "de_wilcoxon_direction_reach_raw": 1,
    "de_wilcoxon_sig_jaccard": 1,
}
FILES = ("aggregate", "targets", "meta")
PORTS = {f"{side}_{file}" for side in ("baseline", "candidate") for file in FILES}
REVIEW_VERSION = "cell-eval2-review-3"


def read_file(store, sid, ref, check, limit=16 << 20):
    source, facts = _input(store.for_session(sid, write=False), sid, ref, check)
    if source.size > limit:
        raise ValueError("Select a smaller file for this bounded review")
    content = bytearray()
    for offset in range(0, source.size, CHUNK_BYTES):
        check()
        content.extend(source.read(offset, min(source.size - offset, CHUNK_BYTES)))
    if hashlib.sha256(content).hexdigest() != facts["sha256"]:
        raise ValueError("The retained file does not match its recorded content")
    return bytes(content), facts


def table(data):
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    if not rows.fieldnames or len(set(rows.fieldnames)) != len(rows.fieldnames):
        raise ValueError("Missing or duplicate report columns")
    for row in rows:
        if None in row or None in row.values():
            raise ValueError("Incomplete or extra fields in report")
        yield row


def external(files):
    meta = json.loads(files["meta"])
    if not isinstance(meta, dict) or meta.get("cell_eval2_version") != "0.20.0":
        raise ValueError("Expected a cell-eval2 0.20.0 run_meta.json")
    means = [r for r in table(files["aggregate"]) if r.get("statistic") == "mean"]
    if len(means) != 1:
        raise ValueError("Expected one mean row in agg_results.csv")
    per = {}
    for row in table(files["targets"]):
        metric, target = row.get("metric"), row.get("perturbation")
        if not metric or not target or "value" not in row or target in per.setdefault(metric, {}):
            raise ValueError("Missing or duplicate per-target measurement")
        value = float(row["value"] or "nan")
        per[metric][target] = value if math.isfinite(value) else None
    return {"aggregate": means[0], "perTarget": per, "runMeta": meta}


class IncompatibleEvidence(ValueError):
    next = "choose complete reports scored on the same reference with matching settings"


def compare_scores(a, b, *, imported):
    def basis(score):
        meta = score["runMeta"]
        return {
            k: meta.get(k)
            for k in (
                "source_fingerprint",
                "config_digest",
                "cell_eval2_version",
                "comparator",
            )
        }

    left, right = basis(a), basis(b)
    missing = [k for k in left if not left[k] or not right[k]]
    changed = [k for k in left if left[k] != right[k]]
    if missing or changed:
        raise IncompatibleEvidence(
            "Incompatible or incomplete comparison evidence — " + ", ".join(sorted(set(missing + changed)))
        )
    metrics, issues, notes = {}, [], []
    constant = {"baseline": [], "candidate": []}
    inspected = set()
    lines = [
        "| Metric | Baseline | Candidate | Change | Usable targets |",
        "|---|---:|---:|---|---|",
    ]
    for key, direction in METRICS.items():
        x, y = a["aggregate"].get(key), b["aggregate"].get(key)
        if x in ("", None) or y in ("", None) or not all(math.isfinite(float(v)) for v in (x, y)):
            raise ValueError("Missing or nonfinite aggregate — " + key)
        x, y = float(x), float(y)
        # The normalised expression metric is derived from two other per-target columns.
        dependencies = (
            ("expr_mse_unbiased_capped", "expr_distance_unbiased")
            if key == "expr_mse_unbiased_capped_norm"
            else (key,)
        )
        counts, coverage = [], {}
        for column in dependencies:
            inspected.add(column)
            ap, bp = (s["perTarget"].get(column, {}) for s in (a, b))
            if not ap or ap.keys() != bp.keys():
                raise ValueError("Different or missing target panels — " + column)
            usable = [
                {t for t, v in rows.items() if v is not None and math.isfinite(float(v))} for rows in (ap, bp)
            ]
            for side, rows, valid in zip(("baseline", "candidate"), (ap, bp), usable):
                if len(valid) > 1 and len({float(rows[t]) for t in valid}) == 1:
                    constant[side].append(column)
            common = usable[0] & usable[1]
            coverage[column] = {"paired": len(common), "total": len(ap)}
            if usable[0] != usable[1]:
                issues.append(column + " has different usable targets")
            counts.append(f"{len(usable[0])} → {len(usable[1])} of {len(ap)}")
            if len(common) != len(ap):
                notes.append(
                    f"{column} has {len(common)}/{len(ap)} usable pairs. Supplied aggregates were not recomputed on those pairs."
                )
                for name, targets in (
                    ("Lost in candidate", usable[0] - usable[1]),
                    ("Gained in candidate", usable[1] - usable[0]),
                    ("Missing in both", ap.keys() - usable[0] - usable[1]),
                ):
                    if targets:
                        sample = [t for t in sorted(targets)[:5] if len(t) <= 80]
                        coverage[column][name] = {"count": len(targets), "sample": sample}
                        notes.append(f"{name} ({len(targets)}, sample as data)\n\n    " + json.dumps(sample))
        delta = y - x
        trend = "unchanged" if delta == 0 else "better" if delta * direction > 0 else "worse"
        metrics[key] = {
            "baseline": x,
            "candidate": y,
            "delta": delta,
            "direction": trend,
            "coverage": counts,
            "perTargetCoverage": coverage,
        }
        lines.append(f"| {key} | {x:.5g} | {y:.5g} | {delta:+.4g} ({trend}) | {', '.join(counts)} |")
    lines.extend(
        [
            "",
            "Development metrics only. No official score or predeclared decision is inferred.",
        ]
    )
    synthetic = any(score["runMeta"].get("synthetic") is True for score in (a, b))
    if synthetic:
        lines[:0] = ["Synthetic example · These reports contain illustrative values.", ""]
    if imported:
        lines.append(
            "Imported reports. The generating code revisions and original decision rules are unverified."
        )
    if all(set(columns) == inspected for columns in constant.values()):
        notes.append(
            "In both reports each checked column is constant across usable targets. There is no observed spread within those columns."
        )
    lines.append("Metric counts alone cannot establish a winner.")
    lines.extend("\n" + note for note in notes)
    lines.extend("- " + warning for warning in issues)
    return {
        "metrics": metrics,
        "basis": left,
        "warnings": issues,
        "imported": imported,
        "synthetic": synthetic,
        "says": "Synthetic example. Compare coverage and error."
        if synthetic
        else (
            "Different usable targets. Review the trade-offs."
            if issues
            else "Compared six development metrics."
        ),
        "markdown": "\n".join(lines),
    }


def compare(store, sid, inputs, operations, check):
    if set(inputs) == {"baseline", "candidate"}:
        scores = []
        for side in ("baseline", "candidate"):
            op = operations(inputs[side])
            result = op["outcome"]
            if result.get("capability") != "vcc-fold-score":
                raise ValueError("Choose two completed fold scores")
            data, _ = read_file(store, sid, result["artifact"], check)
            score = json.loads(data)
            score["runMeta"]["source_fingerprint"] = result["inputs"]["real"]["sha256"]
            score["runMeta"]["comparator"] = [
                score["preset"],
                score["pertCol"],
                score["controlLabel"],
            ]
            scores.append(score)
        return compare_scores(*scores, imported=False)
    if set(inputs) != PORTS:
        raise ValueError(
            "Supply baseline and candidate operation IDs or both sets of aggregate, targets and meta files"
        )
    digests = {}

    def load(side):
        files = {}
        for file in FILES:
            port = f"{side}_{file}"
            files[file], facts = read_file(store, sid, inputs[port], check)
            digests[port] = facts["sha256"]
        return external(files)

    return {
        **compare_scores(load("baseline"), load("candidate"), imported=True),
        "reportSha256": digests,
        "reviewVersion": REVIEW_VERSION,
    }


async def previous(built, session, hashes):
    """An exact match is a read of existing evidence, never another agent's retry key."""
    import asyncio
    import re
    from ..scientific_comparisons import exact
    from ..scientific_projects import InvalidProject

    if (
        type(hashes) is not dict
        or set(hashes) != PORTS
        or not all(
            isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in hashes.values()
        )
    ):
        raise ValueError("Provide all six SHA-256 report fingerprints")

    def match(r):
        result = r.get("outcome") or {}
        return (
            r["project"] == session
            and r["tool"] == "science.compare"
            and r["state"] == "succeeded"
            and result.get("reviewVersion") == REVIEW_VERSION
            and result.get("reportSha256") == hashes
        )

    for record in built.agent_operations.operations(limit=1, visible=match)["operations"]:
        result = record["outcome"]
        try:
            await asyncio.to_thread(exact, built.hub.resources.projects, result["artifact"], session)
        except (InvalidProject, OSError, KeyError, ValueError):
            return None
        return {k: v for k, v in record.items() if k != "requestKey"}
    return None
