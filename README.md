# agent-trace-diff

![tests](https://github.com/rcortez056-spec/agent-trace-diff/actions/workflows/tests.yml/badge.svg)

Your agent worked once and failed forty times. Are those forty different failures, or three?

agent-trace-diff compares a whole folder of runs with one good run and groups them by where they first split off. It can also take two runs, line the steps up, and tells you the first step that differs and exactly what changed inside it: which field, what it was, what it is now. Steps that only one run has are shown with their contents, so an extra retry or a skipped check is easy to spot.

**Live demo:** https://agent-trace-diff-docs.vercel.app (a sample two-run report on made-up traces)

Python, standard library only. Nothing is installed.

## Compare a folder of runs

```bash
python -m tracediff examples/run_a.json examples/runs --ignore latency_ms --tolerance 0.01
```

```
run_a.json vs the runs in runs
8 runs compared: 6 differ, in 3 groups; 2 match

1. 3 runs: baseline step 2 (model:classify_lead) changed: output.label, output.score
     output.label: baseline "hot"
         "warm" in 2 runs
         "cold" in 1 run
     output.score: baseline 0.91
         0.22 in 1 run
         0.61 in 1 run
         0.64 in 1 run
     files: run_01.json, run_02.json, run_03.json

2. 2 runs: baseline step 3 (tool:check_blocklist) is missing
     {"input": {"email": "owner@harbordental.example"}, "output": {"blocke… in 2 runs
     files: run_04.json, run_05.json

3. 1 run: extra step tool:crm_create after baseline step 4
     {"input": {"email": "owner@harbordental.example", "stage": "new"}, "o… in 1 run
     files: run_06.json
```

Runs are grouped together when their **first** difference is the same kind, in the same step, at the same place in the good run, in the same fields. The values can differ, and each group lists what it saw. Add `--html report.html` for a page with each group and a full comparison of one run from it (`docs/folder.html` is an example).

In folder mode the exit code is 0 when every run matches, 1 when any differ, and 2 when a file can't be read.

## Compare two runs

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
| `--tolerance N` | Treat numbers that differ by no more than N as equal, e.g. `0.01` |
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

### Chat message logs

A list of chat messages, or an object with a `"messages"` list, is read directly. OpenAI-style `tool_calls` with `tool` replies and Anthropic-style `tool_use` / `tool_result` blocks become one tool step each, with its input and output. Call ids are dropped, since they differ on every run. This is written from the documented message shapes and tested with made-up logs, not with real exports.

## How steps are lined up

1. First on whole content, so steps that did not change anchor the alignment. Skipping one call in a loop of identical calls shows as one difference, not a shifted mess.
2. Then, inside each stretch that did not match, by type and name. That pairs up the steps that changed and leaves the rest as "only in A" or "only in B".

## Honest limits

- It reads the step format and chat message logs described above. It does not read any tracing tool's or agent framework's own export format, and none of it has been tested against real exports.
- Folder groups describe where runs first split, not why. Two runs in one group can still have different causes, and runs that changed different sets of fields land in different groups even if the cause is the same.
- Later differences in a run don't affect its group. The full comparison shows them.
- Text is compared exactly, so two model answers that mean the same thing in different words are different. Numbers are compared exactly unless you pass `--tolerance`, which applies to every number, ids included. Use `--ignore` for noisy fields.
- If your agent renames its steps between versions, the renamed steps show as only in A and only in B.
- Lists inside a step are compared by position, so a new item at the start of a list marks every later item as changed.
- When several steps in a stretch share a name and more than one changed, the pairing is a best guess and may not be the one you would pick.
- Long values are cut short in the text and HTML views. `--json` has the full values.
- The example traces are made up. A 5,000-step trace with a few hundred changes took about 0.06 seconds in a test here, and I have not tried larger ones.
- Tested on Python 3.11, 3.12 and 3.13. Not tested on other versions.

## Tests

```bash
python3 -m unittest discover -s tests -t .
python3 scripts/mutation_check.py   # breaks the code 25 ways and checks a test fails each time
```
