# agent-trace-diff

![tests](https://github.com/rcortez056-spec/agent-trace-diff/actions/workflows/tests.yml/badge.svg)

Two runs of the same agent gave different results. Where did they split?

agent-trace-diff takes two run traces, lines the steps up, and tells you the first step that differs and exactly what changed inside it: which field, what it was, what it is now. Steps that only one run has are shown with their contents, so an extra retry or a skipped check is easy to spot.

**Live demo:** https://agent-trace-diff-docs.vercel.app (a sample report on made-up traces)

Python, standard library only. Nothing is installed.

## Use it

```bash
python -m tracediff examples/run_a.json examples/run_b.json --ignore latency_ms
```

Run it from this repo's folder, or put the `tracediff/` folder where Python can find it. The two example files are made-up runs of a lead-qualification agent. In run B the classifier said "warm" instead of "hot", the blocklist check was skipped, the CRM call timed out and was retried, and the email was drafted in a formal tone.

```
run_a.json (7 steps) vs run_b.json (7 steps)
  A1/B1     tool:fetch_lead       same
  A2/B2     model:classify_lead   CHANGED
      output.label: "hot" -> "warm"
      output.score: 0.91 -> 0.64
  A3/--     tool:check_blocklist  only in A
      input: {"email": "owner@harbordental.example"}
      output: {"blocked": false}
  A4/B3     tool:enrich_company   same
  --/B4     tool:crm_create       only in B
      input: {"email": "owner@harbordental.example", "stage": "new"}
      output: {"error": "timeout"}
  A5/B5     tool:crm_create       same
  A6/B6     model:draft_email     CHANGED
      input.tone: "friendly" -> "formal"
      output.subject: "Quick question about scheduling" -> "Scheduling support for Harbor Dental"
      output.words: 84 -> 112
  A7/B7     tool:send_email       same
First difference: CHANGED, step A2/B2 (model:classify_lead)
4 same, 2 changed, 1 only in A, 1 only in B
```

`docs/index.html` is the same comparison as a report you can open in a browser. It is a single static page with no scripts, made with `--html docs/index.html`.

The exit code is 0 when the two traces are identical, 1 when they differ, and 2 when a file can't be read. That lets it run in a script or a test.

Options:

| Option | What it does |
|--------|--------------|
| `--ignore FIELD` | Skip a field everywhere, at any depth, e.g. `latency_ms` or `timestamp` (repeat as needed) |
| `--html FILE` | Also write a self-contained HTML report |
| `--note TEXT` | A line of text shown under the title in the HTML report |
| `--json` | Print the full result as JSON, with untruncated values |

## Trace format

A trace is a JSON list of steps (or JSON Lines, one step per line, or an object with a `"steps"` list). Each step needs a `name`. Everything else is optional:

```json
[
  {"type": "tool", "name": "fetch_lead", "input": {"lead_id": 4182}, "output": {"company": "Harbor Dental"}},
  {"type": "model", "name": "classify_lead", "output": {"label": "hot", "score": 0.91}}
]
```

`type` keeps a model step from being matched with a tool step of the same name. Any other fields you add are compared too.

## How steps are lined up

1. First on whole content, so steps that did not change anchor the alignment. Skipping one call in a loop of identical calls shows as one difference, not a shifted mess.
2. Then, inside each stretch that did not match, by type and name. That pairs up the steps that changed and leaves the rest as "only in A" or "only in B".

## Honest limits

- It reads the simple format above. It does not read any agent framework's own export format, and I have not tested it against real exports from one. You map your logs into this shape.
- Values are compared exactly. `0.91` and `0.9100001` are different, and two model answers that mean the same thing in different words are different. Use `--ignore` for noisy fields.
- If your agent renames its steps between versions, the renamed steps show as only in A and only in B.
- Lists inside a step are compared by position, so a new item at the start of a list marks every later item as changed.
- When several steps in a stretch share a name and more than one changed, the pairing is a best guess and may not be the one you would pick.
- Long values are cut short in the text and HTML views. `--json` has the full values.
- The example traces are made up. A 5,000-step trace with a few hundred changes took about 0.06 seconds in a test here, and I have not tried larger ones.
- Tested on Python 3.11, 3.12 and 3.13. Not tested on other versions.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```
