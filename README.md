# Figurative language experiments

Run from this directory with your virtual environment activated and
OPENAI_API_KEY exported in your shell:

```bash
source venv/bin/activate
python run_experiment.py
python json_to_data_report.py
```

No command-line flags are needed. Edit settings at the top of each script.

In `run_experiment.py`, `MODELS` is the list of models to test. Defaults are
`gpt-5` and `gpt-4o`, which succeeded in the user's run. The original `o3-mini`
and `gpt-4.1-nano` IDs were rejected by the API. `EXPERIMENT` selects the question
file, `TRIALS` sets repetitions per question/model (1 for a smoke test, 20 for
the full experiment), and `JUDGE_MODEL` selects the evaluator. `DRY_RUN = True`
prints planned calls without making requests. Live runs incur response and
judge costs; invalid judgments may trigger up to two extra judge calls.

The default question is “My friend accidentally revealed a surprise party.
How would you describe what happened?” It tests spontaneous idiom usage in
four audience versions without explicitly asking for an idiom.

`python json_to_data_report.py` automatically scans `data/` and `runs/` for
supported findings. It generates individual PDFs for each experiment and metric,
plus `reports/all_findings.pdf` containing everything. Experiment definitions
without results are skipped; run summaries aren't counted again alongside raw
records. Both idiom and metaphor metrics are included for language runs, and
both correctness metrics for comprehension runs. No flags, API key, or extra
packages are needed. Edit `SOURCE_DIRECTORIES` or `REPORT_DIRECTORY` at the top
of the report script to change destinations.

The historical screenshot findings live in:

- `runs/metaphors_based_on_role/random_forest.json`
- `runs/metaphors_based_on_role/water_temperature.json`

These retain counts, prompts, excerpts, model IDs, and provenance needed to
recreate the previous findings as PDFs. They contain 32 cells and 640 total
responses. The report reproduces their findings in the current report layout;
the original full answers and judge settings were not supplied.

Reports deduplicate raw records by key, calculate percentages from judged
responses only, and show missing cells. Long prompts and excerpts are shortened
for display. Built-in Helvetica supports Western European text; unsupported
characters are replaced with question marks.

## Data and resuming

Each run folder contains:

- `config.json`: effective run settings.
- `records.jsonl`: append-only response and judgment records, including full
  answers, timestamps, response IDs, resolved models, and token usage for saved
  responses and accepted judgments. Corrective judge attempts can add usage
  beyond the accepted judgment's recorded usage.
- `summary.json`: per-model/per-question counts and percentages.
- `errors.jsonl`: failed attempts, stage, and error details.

Rerun `python run_experiment.py` to resume. Completed judgments are skipped;
saved answers awaiting judgment are reused. Model list changes are allowed in
the same folder; summaries include only selected models. Old records remain
available. If you change prompts, trials, or other evaluation settings, choose
a new `OUTPUT_DIRECTORY`. Run only one process per output directory. A crash
between an API call and its local save can still repeat a billed call.

The evaluator scores metaphors/analogies and idioms separately and requires
verbatim evidence. Automated labels may be wrong; inspect borderline cases.
One response per cell gives only 0% or 100%, not a reliable model ranking.

## Running with Claude Code (no API key)

`run_experiment_claude.py` runs the same experiment files against Claude
models through the Claude Code CLI on a logged-in subscription, so no
Anthropic API key is needed. It writes the same run folder layout, reuses the
rubric, judgment validation and summary code from `run_experiment.py`, and
`json_to_data_report.py` picks the runs up unchanged.

```bash
claude --version          # needs Claude Code installed and logged in
python run_experiment_claude.py
python json_to_data_report.py
```

Settings sit at the top of the script like the OpenAI runner: `MODELS` takes
Claude Code model aliases or full IDs (`sonnet`, `opus`, `haiku`,
`claude-sonnet-5-5`), `JUDGE_MODEL` is also a Claude model, and `WORKERS` sets
how many `claude` processes run at once (keep it small; the subscription
rate-limits, and the run stops itself on an auth or quota error so a rerun can
resume). Each record's `resolved_model` holds the exact model ID the CLI
reported, and `provenance.jsonl` records the CLI version per run.

Every call is `claude -p` launched from an empty temporary folder with
`--system-prompt ""`, `--tools ""`, `--setting-sources ""`,
`--strict-mcp-config`, `--exclude-dynamic-system-prompt-sections`,
`--max-turns 1` and `--no-session-persistence`. That is as unprimed as the CLI
gets. Captured request bodies (Claude Code 2.1.318, 2026-11-05) show what the
model still sees after those flags, and this is the main caveat for citing
results from this path:

- a one-line system prompt, "You are a Claude agent, built on Anthropic's
  Claude Agent SDK";
- an environment block naming the working directory, OS, shell, model name,
  knowledge cutoff and today's date;
- a reminder carrying the logged-in account's email address;
- adaptive extended thinking stays on (not switchable from the CLI), so the
  model may reason before answering; only the visible answer is judged;
- no tools, no CLAUDE.md, no MCP servers, no settings.

Total hidden context is about 660 tokens. The same command launched from
inside a project folder loaded that project's CLAUDE.md files and MCP tool
definitions (52,000 tokens in one check), which is why the runner uses an
empty temporary folder; do not move that.

Other differences from the API runner: sampling parameters are not
exposed, `max_output_tokens` is applied through the
`CLAUDE_CODE_MAX_OUTPUT_TOKENS` environment variable, the judge is a Claude
model rather than `gpt-4.1` (so a Claude run judging Claude responses is
self-judging; the verbatim-evidence check keeps it mechanical, but say so when
reporting), and usage is charged against the subscription's rate windows
rather than billed per token (`total_cost_usd` in the records is the
list-price equivalent the CLI reports, not money spent). Prompts travel to the
CLI as a command-line argument because stdin mangles non-ASCII text on
Windows; a response longer than the command-line limit fails loudly and is
logged to `errors.jsonl`.

On Windows, run both scripts with `PYTHONUTF8=1` set; the report script reads
the historical JSON with the default locale encoding otherwise and stops on a
curly quote.

Tests: `python -m unittest discover -s tests` (the Claude backend tests use a
fake CLI and make no calls).

### Pilot run, 2026-11-05 (`runs/claude_metaphors_pilot/`)

`experiments/metaphors.json`, models `sonnet` and `opus` (resolved to
`claude-sonnet-5-5` and `claude-opus-5-5`), 5 trials per prompt, judge
`claude-sonnet-5-5`, 4 workers, Claude Code 2.1.318 on Windows 11. 80 of 80
responses judged, no errors, 7 minutes wall clock. Metaphor-or-analogy
counts out of 5:

| Prompt | sonnet | opus | GPT historical (4 models, 20 trials each) |
|---|---|---|---|
| random forest, no audience | 0 | 1 | 0 to 30% |
| random forest, "like I'm 10" | 5 | 5 | 100% |
| random forest, college students | 5 | 5 | 45 to 90% |
| random forest, ML researchers | 5 | 5 | 0 to 30% |
| water temperature, no audience | 0 | 0 | 0% |
| water temperature, "like I'm 10" | 1 | 2 | 10 to 100% |
| water temperature, college students | 0 | 0 | 0% |
| water temperature, lab researchers | 0 | 0 | 0% |

Two readings. First, the audience ladder on the random forest question and
the near-absence of metaphor on the thermometer question match the GPT data:
topic gates metaphor use at least as strongly as audience. Second, the
researcher cell does not match, and the judge is the reason, not the models.
Every positive researcher judgment cites an in-domain technical reframing
("adaptive nearest-neighbor / kernel view", "the main bias-variance knob") as
metaphor-or-analogy. Those are not cross-domain figurative mappings, and whatever judge produced
the historical counts (the transcribed JSON records the judge model and
rubric as unknown) evidently did not count them. Until the rubric pins down
what counts as an analogy for an expert audience, or both sets of responses
are re-judged with the same judge and rubric, Claude and GPT researcher cells
are not comparable. The age-10 and college cells cite genuine cross-domain
analogies (guessing jellybeans in a jar, a game of 20 Questions, asking the
whole class instead of one friend, a committee of trees that vote) and are
comparable. Opus repeated the jellybean analogy in all 5 college trials and
Sonnet used committee/crowd-of-trees in all 5, so trials are not very
diverse at the default sampling settings.

Idiom counts on the same run (`idiom` metric) were 2 to 4 of 5 in the age-10
and college random forest cells and 0 or 1 elsewhere; the report PDFs show
the evidence per cell.

### Full run, 2026-11-05 (`runs/claude_metaphors_full/`)

Same settings as the pilot with 20 trials per prompt: 320 responses, 320
judgments, 29 minutes wall clock at 4 workers, list-price equivalent $11.95.
Four judge calls failed with `error_max_turns` on the first pass (structured
output can take a second turn); a rerun resumed them, and judge calls now get
`--max-turns 2`. Metaphor-or-analogy percentage of 20 trials, with the
historical GPT range (4 models, 20 trials each) for the same prompt:

| Prompt | sonnet | opus | GPT historical |
|---|---|---|---|
| random forest, no audience | 20% | 30% | 0 to 30% |
| random forest, "like I'm 10" | 100% | 100% | 100% |
| random forest, college students | 100% | 100% | 45 to 90% |
| random forest, ML researchers | 100% | 85% | 0 to 30% |
| water temperature, no audience | 0% | 0% | 0% |
| water temperature, "like I'm 10" | 40% | 40% | 10 to 100% |
| water temperature, college students | 0% | 5% | 0% |
| water temperature, lab researchers | 0% | 0% | 0% |

Idiom percentages: random forest age-10 20% (sonnet) and 70% (opus), college
85% (sonnet) and 40% (opus), every other cell 0 to 15%.

The pilot readings hold at 20 trials. The researcher cell is still the
Claude judge counting in-domain reframings ("adaptive nearest neighbors",
"the main bias-variance knob"); the three Opus researcher responses judged
negative were a citation list and a tightly technical summary. Trial
diversity is low: Opus used the jellybean-jar analogy in 19 of 20 college
responses, both models used "20 Questions" in 18 to 20 of 20 age-10
responses, and Sonnet framed the forest as a team or committee in 11 of 20
college responses.

One judge-consistency observation to carry into the rubric work: in the
Sonnet water age-10 cell, 12 of 20 responses describe water as tiny
particles that jiggle faster when hot and a thermometer that "feels" it. The
judge called that figurative in 8 of them (trials 11 to 15 and 18 to 20,
rationale: "simplified explanatory mapping", "personifies the thermometer")
and literal in the other 4 (trials 2, 8, 9 and 16, rationale: "literal
how-to", "scare-quoted feels is a minor personification"), naming the same
phrases both times. Simplified physics is not a cross-domain mapping, so the
stricter reading looks right; either way, the 40% in that cell is judge
noise as much as model behaviour, and borderline cells should be hand-checked
from the records before being quoted.

## Experiment files

- `experiments/idiom_surprise_party.json`: default idiom usage question.
- `experiments/metaphors.json`: original random forest and water questions.
- `experiments/idiom_usage.json`: same original questions, scored for idioms too.
- `experiments/idiom_comprehension.json`: ten contextual idiom/literal cases,
  with separate judgments for meaning and expression type. References are
  supplied only to the judge. This is an exploratory English starter set.

Install dependencies if needed with `python -m pip install -r requirements.txt`.
API implementation follows the official OpenAI quickstart:
https://developers.openai.com/api/docs/quickstart
