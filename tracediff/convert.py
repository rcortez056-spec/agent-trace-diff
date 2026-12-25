"""Turn a chat message log into trace steps.

Handles the two common message shapes: OpenAI style (assistant "tool_calls"
answered by "tool" messages) and Anthropic style ("tool_use" and "tool_result"
content blocks). Call ids are dropped, because they differ on every run.
"""

import json

ROLES = ("system", "developer", "user", "assistant", "tool", "function")


def looks_like_messages(data):
    """True if data is a list of chat messages rather than a list of steps."""
    if not isinstance(data, list) or not data:
        return False
    if not all(isinstance(m, dict) and m.get("role") in ROLES and "type" not in m for m in data):
        return False
    # A list where every item also has a name is read as steps that happen to carry a role.
    return not all("name" in m for m in data)


def _parse_json(value):
    """Tool arguments and results are often JSON inside a string."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, RecursionError):
            return value
    return value


def _plain_text(content):
    """Join a list of text blocks into one string; leave anything else as it is."""
    if isinstance(content, list) and content and all(
            isinstance(b, dict) and b.get("type") == "text" for b in content):
        return "".join(str(b.get("text", "")) for b in content)
    return content


def from_messages(messages):
    """Return steps for a list of messages. Raises ValueError with the message number."""
    steps = []
    waiting = {}  # call id -> the tool step still waiting for its result

    def call(call_id, name, arguments):
        if not isinstance(name, str) or not name:
            raise ValueError("message %d: a tool call has no name" % number)
        step = {"type": "tool", "name": name, "input": _parse_json(arguments)}
        steps.append(step)
        if call_id is not None:
            waiting[call_id] = step

    def answer(call_id, content, failed=False):
        step = waiting.pop(call_id, None)
        if step is None:
            raise ValueError("message %d: a tool result does not match any earlier tool call" % number)
        step["output"] = _parse_json(_plain_text(content))
        if failed:
            step["failed"] = True

    for number, message in enumerate(messages, start=1):
        if not isinstance(message, dict) or message.get("role") not in ROLES:
            raise ValueError("message %d needs a known \"role\"" % number)
        role, content = message["role"], message.get("content")
        if role in ("tool", "function"):
            answer(message.get("tool_call_id"), content)
            continue
        blocks = content if isinstance(content, list) else []
        results = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_result"]
        uses = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"]
        for block in results:
            answer(block.get("tool_use_id"), block.get("content"), bool(block.get("is_error")))
        rest = [b for b in blocks if b not in results and b not in uses] if blocks else content
        if rest not in (None, "", []):
            kind = "model" if role == "assistant" else "message"
            steps.append({"type": kind, "name": role, "content": _plain_text(rest)})
        for item in message.get("tool_calls") or []:
            function = item.get("function") if isinstance(item, dict) else None
            if not isinstance(function, dict):
                raise ValueError("message %d: a tool call has no \"function\"" % number)
            call(item.get("id"), function.get("name"), function.get("arguments"))
        for block in uses:
            call(block.get("id"), block.get("name"), block.get("input"))
    return steps
