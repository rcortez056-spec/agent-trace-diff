"""Turn a diff result into text or a self-contained HTML page."""

import html
import json

from .diff import CHANGED, ONLY_A, ONLY_B, SAME

STATUS_TEXT = {SAME: "same", CHANGED: "CHANGED", ONLY_A: "only in A", ONLY_B: "only in B"}


def show(value, limit=70):
    """A short one-line JSON rendering of a value."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def change_line(change):
    if change["kind"] == "changed":
        return "%s: %s -> %s" % (change["path"], show(change["a"]), show(change["b"]))
    if change["kind"] == "added":
        return "%s: added %s" % (change["path"], show(change["b"]))
    return "%s: removed %s" % (change["path"], show(change["a"]))


def detail_lines(row):
    """For a step that exists in only one trace, what it contained."""
    return ["%s: %s" % (key, show(value)) for key, value in sorted(row["detail"].items())]


def _where(row):
    a = "A%d" % row["a_index"] if row["a_index"] else "--"
    b = "B%d" % row["b_index"] if row["b_index"] else "--"
    return "%s/%s" % (a, b)


def summary_line(result):
    c = result["counts"]
    return "%d same, %d changed, %d only in A, %d only in B" % (c[SAME], c[CHANGED], c[ONLY_A], c[ONLY_B])


def first_difference_line(result):
    if result["first_difference"] is None:
        return None
    row = result["rows"][result["first_difference"]]
    return "First difference: %s, step %s (%s)" % (STATUS_TEXT[row["status"]], _where(row), row["label"])


def render_text(result, name_a="A", name_b="B"):
    lines = ["%s (%d steps) vs %s (%d steps)" % (name_a, result["steps_a"], name_b, result["steps_b"])]
    width = max([len(r["label"]) for r in result["rows"]] + [4])
    for row in result["rows"]:
        lines.append("  %-9s %-*s  %s" % (_where(row), width, row["label"], STATUS_TEXT[row["status"]]))
        for change in row["changes"]:
            lines.append("      %s" % change_line(change))
        for text in detail_lines(row):
            lines.append("      %s" % text)
    if result["identical"]:
        lines.append("Identical: every step matches.")
    else:
        lines.append(first_difference_line(result))
        lines.append(summary_line(result))
    return "\n".join(lines)


_CSS = """
:root{--bg:#fbfbf9;--fg:#1d1f23;--muted:#666b73;--line:#d9dbd6;--same:#eef0ec;--chg:#fff2cc;--a:#fde0df;--b:#dcf0e0;--accent:#1f5fd1}
@media (prefers-color-scheme:dark){:root{--bg:#14161a;--fg:#e8e9ec;--muted:#9aa0a8;--line:#2d3138;--same:#1c1f24;--chg:#3b3315;--a:#3d1f21;--b:#1b3322;--accent:#7aa7ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;
padding-block:24px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
main{max-width:860px;margin:0 auto}
h1{font-size:1.35rem;margin:0 0 4px}
.sub{color:var(--muted);margin:0 0 16px;overflow-wrap:anywhere}
.callout{border-left:4px solid var(--accent);background:var(--same);padding:10px 14px;margin:0 0 16px;border-radius:4px}
.row{border:1px solid var(--line);border-radius:6px;margin:0 0 8px;padding:8px 12px;background:var(--same)}
.row.changed{background:var(--chg)}.row.only_a{background:var(--a)}.row.only_b{background:var(--b)}
.head{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:baseline}
.where{font-family:ui-monospace,Menlo,Consolas,monospace;color:var(--muted);min-width:5.5em}
.name{font-weight:600;overflow-wrap:anywhere}
.tag{margin-left:auto;font-size:.8rem;letter-spacing:.03em;text-transform:uppercase;color:var(--muted)}
.changes{margin:6px 0 0;padding:0;list-style:none;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.85rem}
.changes li{overflow-wrap:anywhere;padding:2px 0;white-space:pre-wrap}
.changes b{font-weight:600}
"""


def _page_start(title):
    return [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
        "<title>agent-trace-diff: %s</title>" % html.escape(title),
        "<style>%s</style></head><body><main>" % _CSS,
        "<h1>agent-trace-diff</h1>",
    ]


def render_html(result, name_a="A", name_b="B", note=None):
    esc = html.escape
    parts = _page_start("%s vs %s" % (name_a, name_b))
    parts.append("<p class=\"sub\">A: %s (%d steps) &nbsp;&middot;&nbsp; B: %s (%d steps)</p>"
                 % (esc(name_a), result["steps_a"], esc(name_b), result["steps_b"]))
    if note:
        parts.append("<p class=\"sub\">%s</p>" % esc(note))
    if result["identical"]:
        parts.append("<p class=\"callout\">Identical: every step matches.</p>")
    else:
        parts.append("<p class=\"callout\">%s<br>%s</p>" % (esc(first_difference_line(result)), esc(summary_line(result))))
    parts.extend(_row_blocks(result["rows"]))
    parts.append("</main></body></html>")
    return "".join(parts)


def _row_blocks(rows):
    esc = html.escape
    parts = []
    for row in rows:
        parts.append("<div class=\"row %s\"><div class=\"head\"><span class=\"where\">%s</span>"
                     "<span class=\"name\">%s</span><span class=\"tag\">%s</span></div>"
                     % (row["status"], esc(_where(row)), esc(row["label"]), esc(STATUS_TEXT[row["status"]])))
        lines = [change_line(c) for c in row["changes"]] + detail_lines(row)
        if lines:
            parts.append("<ul class=\"changes\">")
            for text in lines:
                parts.append("<li>%s</li>" % esc(text))
            parts.append("</ul>")
        parts.append("</div>")
    return parts


def _plural(count, word):
    return "%d %s%s" % (count, word, "" if count == 1 else "s")


def group_title(group):
    name = group["label"]
    if group["status"] == CHANGED:
        fields = ", ".join(f["path"] for f in group["fields"])
        return "baseline step %d (%s) changed: %s" % (group["position"], name, fields)
    if group["status"] == ONLY_A:
        return "baseline step %d (%s) is missing" % (group["position"], name)
    where = "after baseline step %d" % group["position"] if group["position"] else "at the start"
    return "extra step %s %s" % (name, where)


def group_lines(group):
    """What the runs in a group did at the split, most common first."""
    lines = []
    for field in group["fields"]:
        lines.append("%s: baseline %s" % (field["path"], show(field["baseline"])))
        for item in field["values"]:
            lines.append("    %s in %s" % (show(item["value"]), _plural(item["runs"], "run")))
        if field["more"]:
            lines.append("    and %s" % _plural(field["more"], "other value"))
    for item in group["details"]:
        content = show(item["value"]) if item["value"] else "(no fields)"
        lines.append("%s in %s" % (content, _plural(item["runs"], "run")))
    if group["more_details"]:
        lines.append("and %s" % _plural(group["more_details"], "other version"))
    return lines


def folder_summary(summary):
    text = "%s compared: %d differ, in %s; %d match" % (
        _plural(summary["runs"], "run"), summary["differing"],
        _plural(len(summary["groups"]), "group"), len(summary["matched"]))
    if summary["unreadable"]:
        text += "; %s could not be read" % _plural(len(summary["unreadable"]), "file")
    return text


def _file_list(files, limit=5):
    text = ", ".join(files[:limit])
    return text + (" and %d more" % (len(files) - limit) if len(files) > limit else "")


def render_folder_text(summary, baseline_name, folder_name):
    lines = ["%s vs the runs in %s" % (baseline_name, folder_name), folder_summary(summary)]
    for number, group in enumerate(summary["groups"], start=1):
        lines.append("")
        lines.append("%d. %s: %s" % (number, _plural(len(group["files"]), "run"), group_title(group)))
        lines.extend("     %s" % line for line in group_lines(group))
        lines.append("     files: %s" % _file_list(group["files"]))
    for bad in summary["unreadable"]:
        lines.append("")
        lines.append("could not read %s: %s" % (bad["file"], bad["error"]))
    return "\n".join(lines)


def render_folder_html(summary, baseline_name, folder_name, note=None):
    esc = html.escape
    parts = _page_start("%s vs %s" % (baseline_name, folder_name))
    parts.append("<p class=\"sub\">Good run: %s &nbsp;&middot;&nbsp; Folder: %s</p>"
                 % (esc(baseline_name), esc(folder_name)))
    if note:
        parts.append("<p class=\"sub\">%s</p>" % esc(note))
    parts.append("<p class=\"callout\">%s</p>" % esc(folder_summary(summary)))
    for number, group in enumerate(summary["groups"], start=1):
        parts.append("<div class=\"row %s\"><div class=\"head\"><span class=\"name\">%d. %s</span>"
                     "<span class=\"tag\">%s</span></div><ul class=\"changes\">"
                     % (group["status"], number, esc(group_title(group)),
                        esc(_plural(len(group["files"]), "run"))))
        for line in group_lines(group):
            parts.append("<li>%s</li>" % esc(line))
        parts.append("<li><b>files:</b> %s</li></ul>" % esc(", ".join(group["files"])))
        example = group["example"]
        parts.append("<details><summary>Full comparison with %s</summary>" % esc(group["files"][0]))
        parts.extend(_row_blocks(example["rows"]))
        parts.append("</details></div>")
    for bad in summary["unreadable"]:
        parts.append("<div class=\"row only_a\">Could not read %s: %s</div>"
                     % (esc(bad["file"]), esc(bad["error"])))
    parts.append("</main></body></html>")
    return "".join(parts)
