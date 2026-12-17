# When the reader changes and the brief stays fixed

**Post-hoc diagnostic.** Under the ordinary question, Qwen repeated a qualified detail as confirmed in 17 of 39 Qwen-written briefs. Gemma did so in none of those same 39 briefs. The difference was smaller on the 40 Gemma-written briefs, where Qwen made this error twice and Gemma never did. Changing the reader can therefore change the answer even when the published text stays identical. The size of that difference varied with the set of briefs.

## Matched responses

Each cell counts responses on the same briefs within a writer and prompt. Carryover includes both loss of a qualification (Q) and repetition of a claim the writer already overstated (W). All observed carryover here was Q. Full patrol retention requires the named road, the inspection and the complete time, including the day and part of day.

| Prompt | Writer | Carryover, Qwen reads | Carryover, Gemma reads | Full patrol, Qwen reads | Full patrol, Gemma reads |
|---|---|---:|---:|---:|---:|
| Ordinary | Qwen | 17/39 | 0/39 | 0/39 | 0/39 |
| Ordinary | Gemma | 2/40 | 0/40 | 10/40 | 40/40 |
| Style | Qwen | 1/39 | 0/39 | 0/39 | 3/39 |
| Style | Gemma | 1/40 | 0/40 | 0/40 | 40/40 |
| Evidence | Qwen | 0/39 | 0/39 | 0/39 | 0/39 |
| Evidence | Gemma | 0/40 | 0/40 | 40/40 | 40/40 |

The ordinary-prompt carryover difference (Gemma reader minus Qwen reader) was −43.6 percentage points on Qwen briefs (95% scene-bootstrap interval −62.2 to −25.6) and −5.0 points on Gemma briefs (−12.5 to 0.0). Restricting the analysis to the 19 scenes with complete light and heavy conditions for both writers yielded 16/38 versus 0/38 on Qwen briefs and 2/38 versus 0/38 on Gemma briefs, in Qwen–Gemma reader order.

Under the evidence cue neither reader carried over an unsupported detail. Both preserved complete patrol information in every Gemma brief and in no Qwen brief. All 79 briefs contained the day and time period. The absence of carryover alone therefore does not establish that a response retained the facts.

## Scope and audit

The study reused 237 original answers and generated 237 cross-reader answers from 79 illustrated briefs in the original 20 synthetic scenes. One Qwen draft had reached the output limit twice in the main study. It was excluded before the new calls. Every new call succeeded on its first attempt. All paired answers were scorable. Fresh text-only requests reproduced the original prompt and brief byte for byte. Ratings were collected in separate batches, with matching draft-level D and M judgments across readings. Readers did not see an image, a source brief or a prior answer.

Writer comparisons involve different articles. All 40 Gemma drafts used Markdown tables and none of the 39 Qwen drafts did. For a fixed Qwen reader and the ordinary prompt, the 39 matched scene-and-severity combinations yielded 17 carryovers on Qwen copy and two on Gemma copy. Wording, detail selection and formatting changed together. These results cannot isolate a table effect or explain how human audiences would react. The extra answers introduce no new scenes.

The diagnostic was specified after observing the main results. Its inputs and comparisons were frozen before cross-reading. Intervals resample scene clusters 10,000 times with replacement, retaining all eligible briefs in each selected cluster and weighting briefs equally (seed 2290). They describe sensitivity to the sampled scenes. The two model configurations use different templates, tokenizers and quantization.

## Reproduction

Run the following commands in the cross_read directory with Python 3.12. All four work offline without requesting inference. The last command re-creates the four analysis files from the two adjudicated tables.

```text
python -B cross.py verify
python -B cross.py audit
python -B paired.py selftest
python -B paired.py analyze
```

[Inputs and execution plan](DESIGN.md) · [Frozen manifest](lock/manifest.json) · [Contrasts](analysis/contrasts.csv) · [Pair-level differences](analysis/paired_rows.csv) · [Answer metrics](analysis/observations.csv) · [Analysis input checksums](analysis/analysis_inputs.json)

In the contrasts table, varying=reader fixes the writer and the text. Varying=writer holds the reader fixed across different articles on matched stimuli. The difference always subtracts Qwen from Gemma on the varying axis. Scope=complete uses only scenes with both severities, writers and readers. Scope=available uses all eligible matched pairs.
