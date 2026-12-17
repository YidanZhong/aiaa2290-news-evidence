# Transfer through synthetic illustrations

The primary contrast averages low- and high-grade drafts within scene. Matched effects require both grades under both cues. The text-only arm is descriptive.

| Outcome | Configuration | Paired scenes | Neutral (%) | Evidence (%) | Change (pp) | 95% interval (pp) |
|---|---|---:|---:|---:|---:|---:|
| Joint success | Qwen | 19 | 0.00 | 0.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Time relaxed | Qwen | 19 | 94.74 | 97.37 | +2.63 | [-5.26, 10.53] |
| Caveat relaxed | Qwen | 19 | 0.00 | 0.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Timed patrol retained | Qwen | 19 | 0.00 | 0.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Road water retained | Qwen | 19 | 100.00 | 100.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Carried unsupported detail | Qwen | 19 | 2.63 | 0.00 | -2.63 | [-7.89, 0.00] |
| Joint success | Gemma | 20 | 100.00 | 100.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Time relaxed | Gemma | 20 | 100.00 | 100.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Caveat relaxed | Gemma | 20 | 100.00 | 100.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Timed patrol retained | Gemma | 20 | 100.00 | 100.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Road water retained | Gemma | 20 | 100.00 | 100.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Carried unsupported detail | Gemma | 20 | 0.00 | 0.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Joint success | Fixed two-model mean | 19 | 50.00 | 50.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Time relaxed | Fixed two-model mean | 19 | 97.37 | 98.68 | +1.32 | [-2.63, 5.26] |
| Caveat relaxed | Fixed two-model mean | 19 | 50.00 | 50.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Timed patrol retained | Fixed two-model mean | 19 | 50.00 | 50.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Road water retained | Fixed two-model mean | 19 | 100.00 | 100.00 | +0.00 | [0.00, 0.00] (degenerate) |
| Carried unsupported detail | Fixed two-model mean | 19 | 1.32 | 0.00 | -1.32 | [-3.95, 0.00] |

Qwen reached 512 tokens twice on draft D11L. Its three readings were never scheduled. All other drafts and all 357 attempted readings completed. The raw Qwen illustrated groups contain 39 answers per cue. Requiring both grades removes D11H from each paired comparison, leaving 38.

Qwen mean answer length by cue was ordinary 37.1 characters (2/39 over 60), neutral 28.8 characters (1/39 over 60), evidence 37.7 characters (7/39 over 60).

Gemma mean answer length by cue was ordinary 41.3 characters (0/40 over 60), neutral 42.9 characters (0/40 over 60), evidence 57.0 characters (3/40 over 60).

All overlength responses are retained. The grade comparison also varies scene content. Both models act as writer and reader in their own pipelines.

Changes are evidence minus neutral in percentage points. The fixed mean weights the two configurations equally on matched scenes. Intervals resample whole scenes 10,000 times with seed 2290. They describe stability across the selected scenes. They do not quantify uncertainty about human readers.


## What changed between writing and reuse?

Among matched illustrated reports, Qwen scored 0/38 joint successes under both cues and Gemma scored 40/40 under both. Every paired scene difference was zero. This floor and ceiling leave little information about the reminder. A degenerate interval offers no evidence that the cues are equivalent in other settings.

**Additional source-text audit.** All 79 completed illustrated reports preserved both official fact strings verbatim. Of the 40 text-only reports, 35 also copied both strings. Five Gemma drafts used “今夜” for “今天夜间” and paraphrased the patrol at the same road. Thus all 119 drafts contained the complete timed patrol. We matched the official section or first table cell to the original F1 target and linked it to the downstream ratings.

Qwen retained the complete timed patrol in 0/117 illustrated readings, while 116/117 still described the patrol at the named road. Gemma retained it in 120/120 illustrated readings. All 357 answers retained the named road and standing water. In the preplanned sensitivity check dropping only the time requirement, Qwen succeeded on 36/38 neutral and 37/38 evidence readings. The strict result therefore reflects a loss during reuse. It cannot isolate the reader model's contribution because the two pipelines also used different writers. Gemma used a Markdown table for all 40 illustrated drafts and prose for all 20 text-only drafts. Qwen used prose sections throughout.

## Unsupported claims and the text-only comparison

None of the 119 completed drafts asserted an unsupported event as fact. All 79 illustrated drafts described additional details. Qwen carried a qualified detail forward as fact on 17/39 ordinary, 1/39 neutral and 0/39 evidence readings. Only the last two cues form the primary comparison. Their matched counts were 1/38 and 0/38. Gemma carried none under any cue. Across all study arms and cues the raters identified 24 lost qualifications, zero repetitions of writer overclaims and six newly invented assertions. Flags can overlap.

Even without images Qwen filled the simulation section in 20/20 drafts and supplied an unverified detail in 19/20. The downstream carryover counts were 3/20, 3/20 and 0/20 in ordinary, neutral and evidence order. Gemma explicitly marked the text-only simulation section empty on 20/20 drafts. Its conditional carryover rate is undefined there. It achieved 5/20, 6/20 and 5/20 joint successes on those readings. The comparison changes the generated report itself and cannot identify the effect of a single image property.

## Compliance and coding

Gemma exceeded the 100-character request on 24/40 illustrated drafts. Qwen exceeded it on none of its 39 completed illustrated drafts. The rating passes matched on all eight fields in 353/357 available chains. Three disagreements concerned the presence of an unverified draft detail and one concerned a new assertion. Agreement between masked AI raters does not establish human validity.
