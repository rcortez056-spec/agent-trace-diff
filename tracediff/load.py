"""Read an agent run trace from a JSON or JSONL file."""

import json


class TraceError(Exception):
    """The trace file could not be read or is not shaped like a trace."""


def parse_trace(text, source="trace"):
    """Return the list of step dicts in text.

    Accepted: a JSON list of steps, a JSON object with a "steps" list,
    or JSON Lines with one step per line.
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = _parse_lines(text, source)
    if isinstance(data, dict) and isinstance(data.get("steps"), list):
        data = data["steps"]
    if not isinstance(data, list):
        raise TraceError('%s: expected a list of steps or an object with a "steps" list' % source)
    for index, step in enumerate(data, start=1):
        if not isinstance(step, dict):
            raise TraceError("%s: step %d is not an object" % (source, index))
        if not isinstance(step.get("name"), str) or not step["name"]:
            raise TraceError('%s: step %d needs a "name" (text)' % (source, index))
    return data


def _parse_lines(text, source):
    steps = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            steps.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise TraceError("%s: line %d is not valid JSON (%s)" % (source, number, error.msg))
    if not steps:
        raise TraceError("%s: file is empty" % source)
    return steps


def load_trace(path):
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as error:
        raise TraceError("cannot read %s: %s" % (path, error.strerror or error))
    return parse_trace(text, path)
