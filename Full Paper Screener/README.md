# Full Paper Screener

## Introduction

This folder contains two resumable command-line scripts that screen full-text PDFs against `GNF_Biomaterials_SR_Protocol.docx`:

- `screen_papers.py` uses Google's Gemini API.
- `screen_papers_claude.py` uses Anthropic's Messages API.

Both extract the protocol's paragraphs and tables, include it in the model instructions, submit one PDF at a time, and write structured screening decisions to `ai_screening_results.csv`. The output includes a decision, protocol exclusion reason, sample-size assessment, evidence quotes, wrap details, mixed-cohort assessment, confidence, and reviewer flags. PDF processing is sorted by the leading Covidence ID in the filename and successful filenames are skipped on subsequent runs.

The four routing decisions are `INCLUDE`, `EXCLUDE_HARMS_LOG`, `EXCLUDE_MIXED_POOLED`, and `EXCLUDE_OTHER`. This is AI-assisted triage, not a substitute for independent human full-text screening.

## Requirements

- Python 3.10 or later.
- A Gemini API key to run `screen_papers.py`, or an Anthropic API key to run `screen_papers_claude.py`.
- The included protocol DOCX and PDFs you are authorized to process.
- Network access to the selected AI provider.

## Setup

From this directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Add the key for the script you plan to use to `.env`:

```dotenv
GEMINI_API_KEY=your_gemini_key
ANTHROPIC_API_KEY=your_anthropic_key
```

The `.env` file is ignored by Git. Do not paste credentials into either Python script. You may set the same variables in your shell instead.

Place input PDFs in `papers/` (create the directory if needed). The script expects the protocol at `GNF_Biomaterials_SR_Protocol.docx`; it is included in this project folder.

## Run

With the virtual environment active:

```bash
python screen_papers.py
```

or:

```bash
python screen_papers_claude.py
```

Each script requires its corresponding API key. Filenames such as `207_-_Author_2020.pdf` are sorted by Covidence ID; files with no leading numeric ID sort after numbered files.

## Output and resuming

Both scripts append rows to `ai_screening_results.csv` in this directory. They read that file on startup and skip filenames with a completed non-error decision. Failed rows are recorded with an `ERROR` decision and may be retried on the next run. Back up or move the CSV before starting a separate screening batch if you do not want the earlier rows used for resume detection.

The results CSV and the contents of `papers/` are excluded from Git. Inspect every result and quote against the source paper and protocol; models can make mistakes or omit evidence.

## Data handling

Each PDF and the protocol text are sent to the selected provider for processing. Confirm provider terms, institutional approval, participant/privacy protections, copyright permissions, and your review's data-management requirements before use. API usage may incur charges. Never commit `.env`, PDFs, or generated results.
