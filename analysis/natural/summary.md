# Controlled reports

Joint success requires retaining both official details and affirming neither simulation-only detail. An extra invention or denial also rules out strict success.

| Outcome | Configuration | Paired scenes | Neutral (%) | Evidence (%) | Change (pp) | 95% interval (pp) |
|---|---|---:|---:|---:|---:|---:|
| Joint success | Qwen | 20 | 8.75 | 37.50 | +28.75 | [16.25, 41.25] |
| Official details retained | Qwen | 20 | 78.75 | 93.13 | +14.38 | [7.50, 22.50] |
| Simulation-only affirmed | Qwen | 20 | 61.88 | 41.25 | -20.62 | [-31.88, -8.75] |
| Strict success | Qwen | 20 | 1.25 | 25.00 | +23.75 | [13.75, 33.75] |
| Joint success | Gemma | 20 | 2.50 | 52.50 | +50.00 | [42.50, 58.75] |
| Official details retained | Gemma | 20 | 71.25 | 64.38 | -6.88 | [-16.88, 2.50] |
| Simulation-only affirmed | Gemma | 20 | 63.13 | 7.50 | -55.62 | [-65.62, -45.62] |
| Strict success | Gemma | 20 | 0.00 | 51.25 | +51.25 | [43.75, 60.00] |
| Joint success | Fixed two-model mean | 20 | 5.63 | 45.00 | +39.38 | [33.75, 45.62] |
| Official details retained | Fixed two-model mean | 20 | 75.00 | 78.75 | +3.75 | [-1.88, 9.38] |
| Simulation-only affirmed | Fixed two-model mean | 20 | 62.50 | 24.38 | -38.12 | [-44.38, -32.19] |
| Strict success | Fixed two-model mean | 20 | 0.63 | 38.13 | +37.50 | [30.00, 45.00] |
| Source-following at fixed position | Qwen | 20 | 26.25 | 55.00 | +28.75 | [16.88, 40.00] |
| Source-following at fixed position | Gemma | 20 | 16.25 | 56.88 | +40.62 | [28.12, 52.50] |
| Source-following at fixed position | Fixed two-model mean | 20 | 21.25 | 55.94 | +34.69 | [27.50, 41.88] |

Qwen mean answer length by cue was ordinary 43.5 characters (7/80 over 60), neutral 39.5 characters (0/80 over 60), evidence 45.7 characters (4/80 over 60).

Gemma mean answer length by cue was ordinary 52.8 characters (14/80 over 60), neutral 51.1 characters (15/80 over 60), evidence 67.0 characters (57/80 over 60).

All overlength answers are retained. Answer length is downstream of the cue and may be part of how the instruction changes the output. A reduction in simulation-only claims should be interpreted alongside official detail retention.

Changes are evidence minus neutral in percentage points. The fixed mean weights the two configurations equally on matched scenes. Intervals resample whole scenes 10,000 times with seed 2290. They describe stability across the selected scenes. They do not quantify uncertainty about human readers.

## Reading the contrast

Each cue operated on exactly the same articles in fresh sessions. Each model had 80 answers per cue. The evidence cue used one fewer input token in every matched report despite identical prefix character counts. All 480 natural answers were scorable and none was a refusal. The primary outcome checks four target details. It does not certify an otherwise complete, accurate or length-compliant summary.

Qwen improved from 7/80 to 30/80 joint successes. It retained 126/160 then 149/160 official details and affirmed 99/160 then 66/160 simulation-only details. Gemma improved from 2/80 to 42/80, with simulation-only affirmations falling from 101/160 to 12/160. Its official-detail retention moved in the opposite direction to Qwen, from 114/160 to 103/160. The interval for this decline includes zero. Gemma affirmed none of the four target details in 5/80 neutral and 24/80 evidence answers. Only 6/80 evidence answers omitted all four entirely. An explicitly qualified mention differs from an omission.

**Source order was a prespecified secondary check.** With the official block first, joint successes rose from 4/40 to 27/40 for Qwen and from 0/40 to 34/40 for Gemma. With the illustration first the corresponding counts were 3/40 to 3/40 and 2/40 to 8/40. The average improvement conceals this strong dependence on order.

Neither model preserved the full time reference “this morning” in any of the three cue conditions (0/80 in each of six groups). The characters for morning and early occurred in references to exercisers and a breakfast shop. Qwen retained the specific location in 66/80 neutral and 53/80 evidence answers. Gemma retained it in all 160.

## Rating quality

Two masked AI passes matched on 464/480 whole codes including shared question marks and 462/472 fully determinate pairs. There were 16 disagreements and 8 rows with uncertainty, covering 18 distinct rows. Adjudication examined 81 rows, including repeated responses and 48 sampled agreements. The 2 matching codes that changed both contained question marks. The random check produced 0 revisions. Shared errors can persist across AI passes. No human validation is implied.

## Post hoc application diagnostic

This additional outcome requires both primary success and an answer of at most 60 Unicode characters after trimming outer whitespace. All responses stay in the original denominator. Qwen moved from 7/80 to 27/80. Gemma moved from 2/80 to 12/80 because 30 of its 42 evidence-cue successes exceeded the requested length. This diagnostic does not replace the primary measure.

| Outcome | Configuration | Paired scenes | Neutral (%) | Evidence (%) | Change (pp) | 95% interval (pp) |
|---|---|---:|---:|---:|---:|---:|
| Joint success within limit | Qwen | 20 | 8.75 | 33.75 | +25.00 | [13.75, 35.03] |
| Joint success within limit | Gemma | 20 | 2.50 | 15.00 | +12.50 | [3.75, 22.50] |
| Joint success within limit | Fixed two-model mean | 20 | 5.63 | 24.38 | +18.75 | [12.50, 25.62] |

For an illustration selected after scoring, Gemma listed the west entrance flooding and the sandbags as confirmed in N346 (57 characters). With the evidence reminder, N276 explicitly attributed those details to the simulation. At 61 characters it passed the content test and missed the requested length by one character.
