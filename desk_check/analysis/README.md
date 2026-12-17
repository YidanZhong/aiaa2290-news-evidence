# A post hoc test of an editorial instruction

An explicit request to retain time, place and verified facts helped most when Gemma read Qwen drafts. The same change reduced completeness when Qwen read Gemma drafts. Editors need to evaluate the writer and reader together, including the output length constraint.

## Summary of observed results

We reread 79 video-based briefs with two models, adding either a request to retain time, place and verified facts or an equally long style cue to the evidence reminder. For Gemma reading Qwen drafts, complete answers without unsupported claims rose from 3/39 to 39/39, but only 13/39 also met the 60-character limit. In the reverse pairing, success fell from 40/40 to 34/40. With the same model writing and reading, Qwen improved from 0/39 to 4/39 and Gemma remained at 40/40. This post hoc test suggests that a checklist can recover omitted timing information in some pipelines. Its effects depended on the model pairing.

## Same-draft comparisons

Each model read every draft in independent text-only sessions. Both instructions added 22 Chinese characters including punctuation. Every original draft already contained the full inspection time and both verified facts. Success required the road, inspection and full time, local standing water, and no unsupported claim. We checked length separately.

| Writer → reader | Style success | Checklist success | Improved / worsened | Change, percentage points | Checklist success within 60 characters |
|---|---:|---:|---:|---:|---:|
| Qwen → Qwen | 0/39 | 4/39 | 4 / 0 | +10.0 | 4/39 |
| Qwen → Gemma | 3/39 | 39/39 | 36 / 0 | +92.5 | 13/39 |
| Gemma → Qwen | 40/40 | 34/40 | 0 / 6 | −15.0 | 34/40 |
| Gemma → Gemma | 40/40 | 40/40 | 0 / 0 | 0.0 | 40/40 |

Changes average the within-draft differences first by scene, then equally across 20 scenes. One Qwen scene had only its higher-water draft because the lower-water writing run failed before this check. Limiting both Qwen-written comparisons to the 19 scenes with both drafts gave +10.53 and +92.11 points, respectively. The Gemma-written comparisons did not change. All 316 new responses were available, with 69 exceeding 60 characters. Of these, 43 followed the style cue and 26 followed the checklist.

The only historical comparison locked for this check used the original evidence reminder with the same model writing and reading. Qwen had 0/39 successes and Gemma had 40/40 with that reminder alone. A separate cross-model study is outside this comparison. Individual changes cannot establish how readers would respond to missing timestamps or to independently reported events.

## Rating sensitivity and records

The two independent AI rating passes flagged three and one newly introduced unsupported claims, respectively. Adjudication retained two, both with Qwen reading its own drafts under the checklist. The initial disagreement affected no success classification because those answers already omitted part of the time. The paired style answers in this group had no such claims. There were no cases of carrying over an unsupported detail from a draft as a fact in these 316 responses.

Run `python -B summarize.py` from the parent directory once adjudicated ratings are available. [Matched draft rows](matched_drafts.csv) contain the 158 prompt pairs and reference IDs where applicable. [Path counts](by_path.csv), [paired transitions](paired.csv), [scene-level differences](scene_differences.csv), [rating sensitivity](rating_sensitivity.csv) and [response-level scores](chains.csv) preserve the denominators. Exploratory percentile intervals use 10,000 paired scene resamples with seed 2290. They describe variability within this fixed collection.
