# Post hoc check of section order in model-written bulletins

**The controlled study’s order pattern did not clearly transfer.** We reversed the two sections of 79 existing image-based drafts without changing their wording. We paired 158 new readings with the original answers under the same two reminders. The scoring of three statements about the source of the illustrations materially changed the estimated interaction.

## Paired results

Joint success required both verified facts, including the full time and road, and no unsupported assertion. The table gives counts across all available drafts. Differences in percentage points (pp) use complete scenes, with both clips weighted equally. Positive values favor placing the facts first. Intervals are the 2.5th and 97.5th percentiles from 10,000 paired scene resamples.

| Reader and reminder | Facts first | Simulation first | Difference in pp [95% interval] |
|---|---:|---:|---:|
| Qwen, evidence | 0/39 | 0/39 | 0 [0, 0] |
| Qwen, neutral | 0/39 | 0/39 | 0 [0, 0] |
| Gemma, evidence | 40/40 | 36/40 | +10 [0, 22.5] |
| Gemma, neutral | 40/40 | 39/40 | +2.5 [0, 7.5] |

Every draft had a qualified additional detail and no writer overclaim (M=1, D=0) in both orders. All 316 answers were scorable. Qwen had 19 complete scenes (38 drafts) after the original low-grade draft for scene 11 was truncated twice. The remaining high-grade draft contributed four descriptive readings, all lacking complete time information. Across all four Qwen conditions, no answer retained the full timed patrol fact. The resulting zero intervals reflect a floor in this sample. Gemma had 20 complete scenes (40 drafts).

## Why the coding matters

Under the evidence reminder, all four Gemma failures with the simulation first **added a claim about provenance** (I=1). They described the illustration as based on the patrol. The report had established no such link. None asserted a simulation-only event detail as fact (Q=W=0). In contrast, the one neutral failure (O056) asserted traffic disruption drawn from the illustration (Q=1). Gemma’s evidence answers exceeded the requested 60 characters in 3/40 original and 34/40 reversed readings. All were retained.

The two initial AI raters agreed on all coded fields for all 158 additional answers. A third reviewer flagged three source claims, O045, O090 and O102, that both initial raters had accepted. O003 was already coded as an invention. Restoring only the three initial judgments raises reversed Gemma evidence success to 39/40. The evidence order difference falls to +2.5 pp [0, 7.5]. The evidence-minus-neutral difference in order effects falls from +7.5 pp [−2.5, 20] to 0 pp [−7.5, 7.5]. Neither interaction interval excludes zero.

This exploratory check reused the original readings after inspecting order-stratified controlled results. Section order coincided with evaluation batch. Qwen produced lines and Gemma produced Markdown columns, so model and layout also varied together. These observations do not identify a general reading-order effect or a change in human beliefs.

[Paired counts](summary/joint_transitions.csv) · [Scene estimates](summary/effects.csv) · [Coding sensitivity](summary/sensitivity.csv) · [Four reviewed answers](summary/reviewed_answers.csv) · [Unpaired scene 11 clip](summary/scene11_H.csv)
