"""Line up the steps of two traces and find what changed between them."""

import difflib
import json

SAME, CHANGED, ONLY_A, ONLY_B = "same", "changed", "only_a", "only_b"


def step_key(step):
    """Steps are matched by type and name, so a model step never lines up with a tool step."""
    return (step.get("type"), step["name"])


def step_label(step):
    return "%s:%s" % (step["type"], step["name"]) if step.get("type") else step["name"]


def _differs_in_type(a, b):
    # True == 1 in Python, but in a trace they are different values.
    return isinstance(a, bool) != isinstance(b, bool)


def diff_values(a, b, path="", ignore=frozenset()):
    """Return the differences between two JSON values as a list of dicts.

    Each has a path and a kind: changed (a and b), added (b) or removed (a).
    """
    changes = []
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            if key in ignore:
                continue
            here = "%s.%s" % (path, key) if path else key
            if key not in a:
                changes.append({"path": here, "kind": "added", "b": b[key]})
            elif key not in b:
                changes.append({"path": here, "kind": "removed", "a": a[key]})
            else:
                changes.extend(diff_values(a[key], b[key], here, ignore))
    elif isinstance(a, list) and isinstance(b, list):
        for index in range(max(len(a), len(b))):
            here = "%s[%d]" % (path, index)
            if index >= len(a):
                changes.append({"path": here, "kind": "added", "b": b[index]})
            elif index >= len(b):
                changes.append({"path": here, "kind": "removed", "a": a[index]})
            else:
                changes.extend(diff_values(a[index], b[index], here, ignore))
    elif a != b or type(a) is not type(b) and _differs_in_type(a, b):
        changes.append({"path": path or "(value)", "kind": "changed", "a": a, "b": b})
    return changes


def _body(step, ignore):
    return {k: v for k, v in step.items() if k not in ("name", "type") and k not in ignore}


def _strip(value, ignore):
    """A copy of value without the ignored fields, at any depth."""
    if isinstance(value, dict):
        return {k: _strip(v, ignore) for k, v in value.items() if k not in ignore}
    if isinstance(value, list):
        return [_strip(v, ignore) for v in value]
    return value


def _content_key(step, ignore):
    return json.dumps(_strip(step, ignore), sort_keys=True, ensure_ascii=False)


def _opcodes(keys_a, keys_b):
    return difflib.SequenceMatcher(None, keys_a, keys_b, autojunk=False).get_opcodes()


def _pair_row(trace_a, trace_b, index_a, index_b, ignore):
    step_a, step_b = trace_a[index_a], trace_b[index_b]
    changes = diff_values(_body(step_a, ignore), _body(step_b, ignore), ignore=ignore)
    return {
        "status": CHANGED if changes else SAME,
        "label": step_label(step_a),
        "a_index": index_a + 1,
        "b_index": index_b + 1,
        "changes": changes,
        "detail": {},
    }


def _only_row(status, trace, index, ignore):
    return {
        "status": status,
        "label": step_label(trace[index]),
        "a_index": index + 1 if status == ONLY_A else None,
        "b_index": index + 1 if status == ONLY_B else None,
        "changes": [],
        "detail": _body(trace[index], ignore),
    }


def diff_traces(trace_a, trace_b, ignore=()):
    """Return the result of comparing two traces.

    Steps are lined up in two passes. First on their whole content, so steps
    that did not change anchor the alignment. Then, inside each stretch that
    did not match, by type and name, which pairs up the steps that changed.

    rows: one per step, in order, each with a status of same, changed,
    only_a or only_b. first_difference is the index into rows of the first
    row that is not the same, or None.
    """
    ignore = frozenset(ignore)
    rows = []
    content_a = [_content_key(s, ignore) for s in trace_a]
    content_b = [_content_key(s, ignore) for s in trace_b]
    for tag, i1, i2, j1, j2 in _opcodes(content_a, content_b):
        if tag == "equal":
            for offset in range(i2 - i1):
                rows.append(_pair_row(trace_a, trace_b, i1 + offset, j1 + offset, ignore))
            continue
        names_a = [step_key(s) for s in trace_a[i1:i2]]
        names_b = [step_key(s) for s in trace_b[j1:j2]]
        for tag2, k1, k2, l1, l2 in _opcodes(names_a, names_b):
            if tag2 == "equal":
                for offset in range(k2 - k1):
                    rows.append(_pair_row(trace_a, trace_b, i1 + k1 + offset, j1 + l1 + offset, ignore))
                continue
            for index in range(i1 + k1, i1 + k2):
                rows.append(_only_row(ONLY_A, trace_a, index, ignore))
            for index in range(j1 + l1, j1 + l2):
                rows.append(_only_row(ONLY_B, trace_b, index, ignore))
    first = next((i for i, row in enumerate(rows) if row["status"] != SAME), None)
    counts = {status: sum(1 for r in rows if r["status"] == status) for status in (SAME, CHANGED, ONLY_A, ONLY_B)}
    return {
        "steps_a": len(trace_a),
        "steps_b": len(trace_b),
        "rows": rows,
        "first_difference": first,
        "counts": counts,
        "identical": first is None,
    }
