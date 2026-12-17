# Reproduction notes

Start with **python -B replay.py** from the repository root. The basic replay is read-only unless you request a CSV. To explore the data without running analysis code, download the [offline viewer](explorer/Evidence.html) and open it locally.

## What is verified

- **File integrity.** SHA256.json covers all distributed files except itself. The two manifests in [analysis/frozen](analysis/frozen) also bind the study inputs to the pre-run records. The original mixed line endings matter. Keep .gitattributes and avoid saving CSV files in a spreadsheet editor before checking the hashes. A checksum detects changes but does not authenticate the recording date.
- **Formal comparisons.** The [protocol](analysis/PROTOCOL.md) defines each scoring rule. Within a scene the script matches the evidence and style prompts, then weights eligible scenes equally. Fixed-model means require common support. [Analysis code](analysis/paired.py) uses 10,000 paired scene bootstrap draws from NumPy's default_rng(2290). The [stored indices](bootstrap) reproduce the draws for 18, 19 and 20 eligible scenes without a NumPy dependency. These are stability intervals over designed scenes.
- **Missingness.** Two Qwen update tasks each failed twice, leaving 18 matched scenes for that model. One Qwen draft, D11L, failed twice and prevented three reader calls. The 39 remaining illustrated drafts yield 38 matched low/high drafts over 19 complete scenes. Technical failures, invalid choice syntax and overlength answers are distinct.
- **Evidence.** Read the [masked text rules](controlled/scoring.md) and [transfer rubric](visual/rubric.md) alongside [adjudicated text labels](ratings/controlled_final/adjudicated.csv) and [adjudicated transfer labels](ratings/visual_final/adjudicated.csv). Keys in the private directories map experimental conditions to anonymous task IDs. The archived frame metadata verifies the *recorded* frame sequence and hashes. The text-only replay cannot visually rejudge a frame.

## Rebuild the tables in a separate working copy

These original commands may rewrite derived tables. Use another fresh copy for a new hash check. The tested environment used Python 3.12 and NumPy 2.3.5. The scripts run locally without initiating inference.

~~~sh
python -B analysis/rebuild.py lengths selection
python -B analysis/controlled_audit.py
python -B analysis/visual_audit.py
python -B analysis/qualification_check/check.py
python -B order_transfer/analyze.py --final
python -B order_transfer/sensitivity.py
python -B cross_read/paired.py analyze
python -B explorer/build.py --check
~~~

The original scripts **exploratory/analyze.py** and **desk_check/summarize.py** also check the full recorded Python build string. Use the portable replay to verify their key counts on a different platform. The four text-only trace files used by the supplementary analyses match the runtime_info objects in the corresponding calls. No server console logs are included.

The [format diagnosis](exploratory/analysis) contains 800 new responses, the [order comparison](order_transfer/summary) 158, the [reader comparison](cross_read/analysis) 237, and the [editorial cue test](desk_check/analysis) 316. Some comparisons reuse earlier answers. These checks do not increase the formal sample. The reader and editorial analyses use their own exploratory resampling conventions.

## Repeating inference

This is an analysis archive. [Runtime settings](runtime/vlm.py) and [model hashes](controlled/lock/manifest.json) document the original generation configuration. Historical default paths refer to separate local installations. The offline replay has no dependency on those paths. In a separate generation environment, AIAA_LLAMA_SERVER, AIAA_QWEN_DIR, AIAA_GEMMA_DIR and AIAA_VULKAN specify the local executable, weight directories and device. The original [llama.cpp build](https://github.com/ggml-org/llama.cpp/releases/tag/b12307) used Windows x64 Vulkan. Hardware and build changes can alter the outputs.

Source media, weights, historical nested input archives and original contact sheets are absent. Full generation, frame inspection and archive-specific verification commands therefore require additional materials. The pre-run **freeze.py** scripts do not replace the portable replay. Review the [source notices](media/README.md) before obtaining any external resources. Availability and third-party permissions can change.
