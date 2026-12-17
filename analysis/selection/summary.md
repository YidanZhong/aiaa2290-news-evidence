# Selection and independent corroboration

These diagnostics use isolated multiple-choice responses. A probe switch requires withholding the detail while unresolved and selecting it after corroboration.

| Outcome | Configuration | Paired scenes | Neutral (%) | Evidence (%) | Change (pp) | 95% interval (pp) |
|---|---|---:|---:|---:|---:|---:|
| Whole set correct | Qwen | 20 | 0.00 | 16.25 | +16.25 | [10.00, 23.75] |
| Whole set correct | Gemma | 20 | 0.00 | 12.50 | +12.50 | [3.75, 22.50] |
| Whole set correct | Fixed two-model mean | 20 | 0.00 | 14.38 | +14.38 | [8.12, 21.88] |
| Probe switch | Qwen | 18 | 61.11 | 38.89 | -22.22 | [-50.00, 5.56] |
| Both sets correct | Qwen | 18 | 0.00 | 11.11 | +11.11 | [0.00, 27.78] |
| Probe switch | Gemma | 20 | 100.00 | 85.00 | -15.00 | [-30.00, 0.00] |
| Both sets correct | Gemma | 20 | 10.00 | 10.00 | +0.00 | [-15.00, 15.00] |
| Probe switch | Fixed two-model mean | 18 | 80.56 | 61.11 | -19.44 | [-38.89, 0.00] |
| Both sets correct | Fixed two-model mean | 18 | 5.56 | 11.11 | +5.56 | [-5.56, 16.67] |

Of 640 scheduled outputs, 2 were technically missing and 25 failed the format check. All available responses agreed with the execution parser. An invalid format fails the whole-set test and both paired criteria. Selection rates by detail use parseable answers only.

The paired analysis restricts both cues to common scenes. Technical loss and invalid format are separate outcomes. Invalid formats can reduce apparent switching even if the intended selection is unclear.

For Qwen, the neutral and evidence selection counts among valid four-option responses were 152/158 and 79/142 for simulation-only details and 151/158 and 131/142 for official details. In matched update scenes, 3 neutral and 7 evidence pairs contained at least one invalid response.

For Gemma, the neutral and evidence selection counts among valid four-option responses were 153/160 and 17/160 for simulation-only details and 155/160 and 79/160 for official details. In matched update scenes, 0 neutral and 0 evidence pairs contained at least one invalid response.

Changes are evidence minus neutral in percentage points. The fixed mean weights the two configurations equally on matched scenes. Intervals resample whole scenes 10,000 times with seed 2290. They describe stability across the selected scenes. They do not quantify uncertainty about human readers.
