# What Can a News Assistant Report as Confirmed?

**AIAA 2290 · Research materials for a study of AI-generated flood illustrations in Chinese news summaries**

Can an assistant preserve what a bulletin confirms while distinguishing details that appear only in an illustration? The study compares an evidence reminder with a length-matched style reminder. Each pair uses the same bulletin. The examples are fictional and the answers are model outputs. They should never be circulated as real flood reports.

## Inspect an answer

Download [Evidence.html](explorer/Evidence.html) using **Download raw file**, then open the saved file in a browser with JavaScript enabled. The page works offline. Its Chinese interface shows the input, answers and ratings for each case. Try **J077** and **J285** to compare answers to the same bulletin. The viewer covers the formal free-text and transfer tasks.

## Recalculate the results

Download the repository ZIP from **Code → Download ZIP**, extract it and open a terminal in the folder containing **replay.py**. Python 3.10 or newer is sufficient. The replay uses the standard library and runs offline without weights, footage or a GPU.

~~~sh
python -B replay.py
~~~

Use **python3** on macOS or Linux, or **py -3** on Windows, if necessary. To save the matched estimates, run **python -B replay.py --csv check.csv** with a new output filename.

The script checks the file manifest and frozen input hashes, links recorded answers to masked ratings, and recomputes 51 rows of matched estimates. It checks both arm rates, denominators, differences and percentile intervals against the analysis tables. It also checks supplementary counts. A mismatch raises an error. To check the browser file against its source records, run **python -B explorer/build.py --check**.

The replay reuses the recorded ratings and the archived resampling indices. Repeating inference or judging the answers anew would be a different exercise. See [reproduction notes](REPRODUCE.md) for the original statistical scripts and their dependencies.

## Results at a glance

| Task and configuration | Style reminder | Evidence reminder |
|---|---:|---:|
| Controlled bulletins · Qwen | 7/80 | 30/80 |
| Controlled bulletins · Gemma | 2/80 | 42/80 |
| Model-written illustrated bulletins · Qwen | 0/38 | 0/38 |
| Model-written illustrated bulletins · Gemma | 40/40 | 40/40 |

The controlled task scores whether the model affirms both official details and neither simulation-only detail. The illustrated task requires the complete timed patrol and standing water on the named road, with no unsupported assertion. Qwen lost the full time reference. Relaxing only that condition gives 36/38 and 37/38. One unsuccessful draft removed a full scene from Qwen's matched comparison. The tasks use different criteria, so compare columns within each row. See [controlled outcomes](analysis/natural/main_effects.csv) and [illustrated outcomes](analysis/visual/transfer_table.csv).

## Study records

| Location | Contents |
|---|---|
| [Analysis plan](analysis/PROTOCOL.md) · [Frozen manifests](analysis/frozen) | Local design records, definitions, technical failures and paired scene resampling |
| [Controlled](controlled) · [Selection results](analysis/selection/summary.md) | Fictional bulletins, source swaps, natural answers, multiple choice and later corroboration |
| [Visual transfer](visual) · [Frame audit](frame_audit) | Inputs, generated articles, text-only responses and textual evidence checks |
| [Ratings](ratings) · [Analysis](analysis) | Masked AI judgments, adjudication, agreement, counts and paired differences |
| [Format](exploratory) · [Order](order_transfer/RESULTS.md) · [Cross-reader](cross_read/RESULTS.md) · [Editorial cue](desk_check/analysis) | Post hoc diagnostics, kept separate from the formal comparisons |

Chinese prompts, responses and rating notes retain their original wording. Some early design records say that inference had yet to start. They preserve the planning stage and its checksums. The manifests are local records and carry no external preregistration timestamp.

## Scope and data sources

The two fixed local configurations were [Qwen3-VL-2B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/tree/52d6c8ffea26cc873ac5ad116f8631268d7eb503) and [Gemma 4 E2B IT](https://huggingface.co/ggml-org/gemma-4-E2B-it-GGUF/tree/2a8538c2e2d4687953a86c422c7c623cfd022880). The writing stage used eight ordered frames per illustrated draft from [SynFLOOD](media/README.md). The reader received text alone. The experiment measures responses on 20 designed scenes per study. It cannot estimate human belief, platform sharing or performance across all models.

AI agents assisted with design, implementation, execution, analysis and writing. Two masked AI rating passes and further AI adjudication supplied the text judgments. They can share errors. No independent human rating panel was used.

This repository supplies research code, generated text, ratings and source metadata. It excludes source videos, frames, model files, personal identifiers and the course paper. [Data attribution and upstream terms](media/README.md) apply to the referenced resources. No blanket redistribution license is granted here.

Synthetic Street Scenes, Mehmet Kerem Turkcan, Columbia University, Center for Smart Streetscapes (CS3). [https://huggingface.co/datasets/mehmetkeremturkcan/SyntheticStreetScenes](https://huggingface.co/datasets/mehmetkeremturkcan/SyntheticStreetScenes). Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
