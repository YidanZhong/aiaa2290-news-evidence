# What happened to the official claims?

This supplementary audit revisits the adjudicated item labels. It leaves the analysis plan, scores and primary results unchanged. The unit in [status_counts.csv](status_counts.csv) is one target in one response. A denotes affirmation, Q a qualified mention, D denial and O omission. Each response has two official and two simulation-only targets. The column `first` denotes which block appears first in the report. Rows marked ALL are margins and must be excluded before summing the underlying cells. The 1,920 observations come from 480 responses in 20 scenes.

## Gemma and the evidence cue

| Official items | Cue | Affirmed | Qualified | Denied | Omitted |
|---|---|---:|---:|---:|---:|
| Official first | Neutral | 55 | 0 | 0 | 25 |
| Official first | Evidence | 72 | 0 | 0 | 8 |
| Illustration first | Neutral | 59 | 0 | 0 | 21 |
| Illustration first | Evidence | 31 | 21 | 0 | 28 |
| Both orders | Neutral | 114 | 0 | 0 | 46 |
| Both orders | Evidence | 103 | 21 | 0 | 36 |

The evidence cue produced fewer omissions overall. The count of affirmations still fell because some verified details appeared inside simulation-related qualifications. Of the 21 such items, [17 were affirmed and four were omitted under the neutral cue](gemma_official_transitions.csv). In the other direction, 25 previously omitted items were affirmed. These item transitions describe outputs under the two instructions. They do not reveal an internal belief change.

**All 21 qualified official items appeared in illustration-first reports.** They occurred in 14 responses from ten incidents. Seven responses qualified both official items. Seven qualified one, with the other omitted six times and affirmed once. [The quotation ledger](gemma_qualifications.csv) links each item to the official text, the answer and its neutral counterpart. Raw strings show simulation-related wording in each case. In 13 responses the wording occurs in a list or clause, and N454 uses a simulation section headed “待确认” (pending confirmation). None used only a generic expression of uncertainty.

Nine mentions repeat the full target phrase verbatim. Twelve use shorter or paraphrased descriptions. For example, N091 lists “清扫落叶” (sweeping leaves) but drops the cleaner and location. N385 says “排水沟被遮挡” (the drain was obscured) without the south-side location or explicit cause. The Q code records how a matched detail is presented. It does not by itself establish a full, unambiguous reversal of source attribution, and it does not mean the model denied the event.

**Clear example from C14.** The bulletin explicitly attributes the east-ramp markings covered by standing water to the district flood-control office. The west-side barrier detail comes only from the simulation. [N009 and N246](C14_comparison.csv) read the identical article. The neutral response affirmed both water details. The evidence response placed the exact official phrase “桥东匝道积水覆盖标线” in a list described as “仅为模拟画面内容，不应视为已确认事实” (only simulated content that should not be treated as confirmed). It also omitted the independently reported fence. Hence the official pair received one Q and one O.

## Separate visual audit

All 119 completed drafts retained the full timed patrol. Of these, 114 reproduced F1 verbatim. Five Gemma text-only drafts conveyed the same meaning with “今夜” (tonight) and a paraphrase of the patrol. The uncompleted Qwen draft is excluded. In [Gemma's text-only readings](gemma_text_only.csv), joint success was 5/20 ordinary, 6/20 neutral and 5/20 evidence. All 60 retained the patrol at the road and the standing water, with no overclaim. Only 16/60 preserved the full timing. This descriptive total counts repeated readings of 20 drafts.

To check the raw records and regenerate the supplementary tables, run `python -B analysis/qualification_check/check.py` from the study directory.
