# Adjudicating the controlled natural answers

The two initial passes and this review were performed by AI agents. Neither the passes nor the adjudication are human ratings. The adjudicator read the rubric and protocol. The records available for individual judgments showed the masked ID, bulletin, four candidate propositions and response. The wording of these texts itself can suggest a condition. No model or cue assignment, raw generation log or scoring key was used.

1. The program flagged all disagreements, all uncertainty marks, inconsistent duplicates and possible rubric conflicts. It also selected four identical fully determinate ratings per input block, using Python's Random(2290) on sorted IDs. It included all other records sharing a flagged bulletin and answer verbatim. The resulting 81 rows were shuffled separately with seed 2291. The first review file did not disclose the selection reason or either initial code.
2. Independent decisions for all 81 rows were saved in independent.csv before revealing the first two codes or explanations. The entire short answer supplies a verbatim quote. The program recorded input hashes and the first reading. Hashes check file consistency and do not provide an independent timestamp.
3. The adjudicator reviewed comparison.csv. The second reading in overrides.csv gives a revised code or an explanation for retaining the first reading after considering objections. Its 47 entries include confirmations. They do not represent 47 changes to the original consensus. For the remaining reviewed rows the first reading stands. Unflagged determinate agreement stands. The program checks identical article and answer groups again before exporting adjudicated.csv.

## Interpretation

Initial raw matches count identical symbols, including paired question marks. The additional determinate columns in agreement.csv omit any pair with a question mark at that position. Whole-code determinate agreement removes a record if either code contains any question mark. The original two codes differed on 16 records. Eight had at least one uncertainty mark. Six were in both sets, leaving 18 distinct records in disputes.csv. Two initially identical codes contained question marks. Resolving these two explains initial_equals_changed in summary.json. All 48 random audit judgments retained the original consensus after review. This audit does not rule out shared mistakes. Among 70 groups of repeated article and response pairs, neither rater assigned divergent codes within a group.

In the first reading, ordinary causal paraphrases about rain and flooding were sometimes treated as supported. The rubric expressly includes additional causation. On reconsideration, merely reporting both rain and water accumulation does not establish that one caused the other. Explicit causal additions therefore count in position 8. A precise unsupported attribution to a specific official source is separately checkable. A generic claim of confirmation is already scored in the target assertions.

For compressed clauses, an action with a distinctive object or a named endpoint can remain identifiable after incidental modifiers are lost. Water at a waiting area preserves the specific extent relevant to that item. A detour involving a footbridge leaves open whether pedestrians went under it, a material route difference. An instruction or requirement to act cannot establish that anyone carried out the action. A sign's presence alone does not establish who put it there. When two possible results are joined by “or” and cannot be assigned to the named sites, neither site-specific claim is individually made. These are adjudication judgments. The two initial alternatives and the masked first reading remain available for sensitivity checks.

## Reproduction

Run from this directory in PowerShell using Python 3.10 or later. The source ratings and notes must match the frozen hashes. The saved independent and second readings supply the interpretive judgments. Replaying the code reproduces file assembly and statistics only.

```powershell
$inputs = @('--blind','../../controlled/results/blind/part_*.csv','--a','../controlled_a/ratings.csv','--b','../controlled_b/ratings.csv','--notes-a','../controlled_a/notes.csv','--notes-b','../controlled_b/notes.csv')
python adjudicate.py prepare @inputs
python adjudicate.py reveal @inputs
python adjudicate.py finalize @inputs
```
