"""Compare a folder of runs against one good run and group them by where they first split off."""

import json
import os

from .diff import CHANGED, ONLY_B, diff_traces
from .load import TraceError, load_trace

EXTENSIONS = (".json", ".jsonl")


def run_files(folder, baseline_path):
    """The trace files directly inside folder, sorted, leaving out the baseline itself."""
    try:
        names = sorted(os.listdir(folder))
    except OSError as error:
        raise TraceError("cannot read %s: %s" % (folder, error.strerror or error))
    paths = []
    for name in names:
        path = os.path.join(folder, name)
        if not name.lower().endswith(EXTENSIONS) or not os.path.isfile(path):
            continue
        if os.path.exists(baseline_path) and os.path.samefile(path, baseline_path):
            continue
        paths.append(path)
    if not paths:
        raise TraceError("%s: no .json or .jsonl files to compare" % folder)
    return paths


def split_point(result):
    """Where a run first leaves the baseline, without the values that vary between runs.

    Two runs belong together when they have the same kind of difference, in the
    same step, at the same place in the baseline, in the same fields.
    """
    first = result["first_difference"]
    row = result["rows"][first]
    if row["status"] == ONLY_B:
        # An extra step has no baseline number, so use the number of the step it follows.
        position = max((r["a_index"] for r in result["rows"][:first] if r["a_index"]), default=0)
    else:
        position = row["a_index"]
    paths = tuple(sorted(c["path"] for c in row["changes"]))
    return row["status"], row["label"], position, paths


def _tally(counts, value):
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    entry = counts.setdefault(text, [0, value])
    entry[0] += 1


def _ranked(counts, keep):
    ordered = sorted(counts.items(), key=lambda item: (-item[1][0], item[0]))
    values = [{"value": value, "runs": runs} for _, (runs, value) in ordered[:keep]]
    return values, max(len(ordered) - keep, 0)


def compare_folder(baseline, paths, ignore=(), tolerance=0.0, keep=5):
    """Compare each file in paths with the baseline steps.

    Returns groups (largest first), the runs that matched, and the files that
    could not be read.
    """
    groups = {}
    matched, unreadable = [], []
    for path in paths:
        name = os.path.basename(path)
        try:
            trace = load_trace(path)
        except TraceError as error:
            unreadable.append({"file": name, "error": str(error)})
            continue
        result = diff_traces(baseline, trace, ignore, tolerance)
        if result["identical"]:
            matched.append(name)
            continue
        key = split_point(result)
        row = result["rows"][result["first_difference"]]
        group = groups.get(key)
        if group is None:
            status, label, position, _ = key
            group = groups[key] = {"status": status, "label": label, "position": position,
                                   "files": [], "example": result, "fields": {}, "details": {}}
        group["files"].append(name)
        if row["status"] == CHANGED:
            for change in row["changes"]:
                field = group["fields"].setdefault(change["path"], {"baseline": change.get("a"), "seen": {}})
                _tally(field["seen"], change["b"] if "b" in change else "(removed)")
        else:
            _tally(group["details"], row["detail"])
    ordered = sorted(groups.values(), key=lambda g: (-len(g["files"]), g["position"], g["label"], g["status"]))
    for group in ordered:
        fields = []
        for path, field in sorted(group["fields"].items()):
            values, more = _ranked(field["seen"], keep)
            fields.append({"path": path, "baseline": field["baseline"], "values": values, "more": more})
        group["fields"] = fields
        group["details"], group["more_details"] = _ranked(group["details"], keep)
    return {
        "runs": len(paths),
        "differing": sum(len(g["files"]) for g in ordered),
        "groups": ordered,
        "matched": matched,
        "unreadable": unreadable,
    }
