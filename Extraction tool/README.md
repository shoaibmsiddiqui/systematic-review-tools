# Extraction Tool

## Introduction

`extract_papers_claude.py` performs resumable, protocol-guided extraction from full-text PDFs using Anthropic's Messages API and structured JSON output. It routes papers to the main extraction set, harms log, mixed-cohort log, or other-exclusion log. Included studies produce study-level data and one record per reported outcome, with COMET classifications, verbatim outcome/measurement wording, timepoints, and source locations. Registry comparisons and harms/mixed-cohort records are emitted when applicable.

The script rebuilds six CSVs from a JSON Lines checkpoint after each successful PDF. This supports resuming interrupted batches without duplicating successful files. All extracted values and classifications still require human verification against the source.

## Requirements

- Python 3.10 or later.
- An Anthropic API key.
- The review protocol DOCX and full-text PDFs you are authorized to process.
- Network access to Anthropic.

## Setup

From this directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Put your key in `.env`:

```dotenv
ANTHROPIC_API_KEY=your_anthropic_key
```

The `.env` file is ignored by Git. Never add a key to the Python source. You may alternatively set `ANTHROPIC_API_KEY` in your shell.

Place PDFs in `papers/` (create the directory if needed). The required `GNF_Biomaterials_SR_Protocol.docx` is included in this folder.

## Run

With the virtual environment active:

```bash
python extract_papers_claude.py
```

The script processes PDFs in numeric filename order where possible. It creates `extraction_outputs/` automatically.

## Outputs and resume behavior

`extraction_outputs/extraction_checkpoint.jsonl` stores each successful structured extraction and any recorded failures. Successful filenames in the checkpoint are skipped on a later run. The CSVs are rebuilt from checkpoint entries:

1. `1_study_level.csv`
2. `2_outcome_level.csv`
3. `3_harms_log.csv`
4. `4_registry_comparison.csv`
5. `5_excluded_mixed_cohort.csv`
6. `6_excluded_other_log.csv`

The checkpoint and generated CSVs are excluded from Git. Keep a secure backup if you need to preserve an extraction batch. To reprocess a paper, remove its successful checkpoint entry from a backup-derived working copy before rerunning; do not casually edit the only checkpoint.

## Data handling

The protocol and each selected PDF are sent to Anthropic for processing. Confirm that provider use, institutional policy, privacy protections, copyright permissions, and your review's data-management plan allow this. API usage may incur charges. Never commit `.env`, source PDFs, checkpoints, or extraction outputs.
