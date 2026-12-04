# Systematic Review Tools

Three independent tools for systematic-review screening and data handling, collected in one repository:

1. [Covidence Helper Firefox extension](Firefox%20plugin/README.md) — copies study abstracts, looks for open-access full texts, offers experimental upload assistance, downloads PDFs already attached in Covidence, and displays screening CSVs.
2. [Full Paper Screener](Full%20Paper%20Screener/README.md) — sends full-text PDFs and the review protocol to either Gemini or Anthropic for structured eligibility screening.
3. [Extraction Tool](Extraction%20tool/README.md) — sends full-text PDFs and the review protocol to Anthropic for structured study/outcome extraction and resumable CSV generation.

Each folder has its own setup and usage instructions. The Python tools run locally and do not share code or configuration with the Firefox extension.

## Important privacy and review notes

- The paper PDFs, generated screening results, extraction checkpoints/CSVs, and `.env` files are intentionally excluded from Git. Do not force-add them.
- The review protocol DOCX is included. Only share it if you are authorized to distribute it.
- The Python tools upload the protocol and selected full-text PDFs to the configured AI provider. Confirm you have permission to process each document with that provider and review all AI output manually; results are not authoritative decisions.
- AI output and extracted quotes may contain confidential review data. Keep generated files local and handle them according to your review's data-management requirements.
- API credentials must be stored in each Python tool's ignored `.env` file or supplied as environment variables. Never put a credential in source code, a command committed to shell history, or a published file. Credentials that were previously present in source should be revoked and replaced before use.
- The Firefox extension interacts with Covidence's web interface and third-party open-access metadata services. Its DOM selectors and automated PDF upload depend on external sites and can break without notice. Review all candidate sources and uploads yourself.
- The extension uses configured institutional proxies; use only proxy URLs and access rights authorized by your institution. Its Sci-Hub resolver code and setting remain commented out and disabled.

## Repository map

```text
Firefox plugin/       Firefox extension (load manifest.json temporarily)
Full Paper Screener/  Gemini and Anthropic full-text screening scripts
Extraction tool/      Anthropic extraction script and protocol
```

See each project's README for prerequisites, setup, run commands, outputs, and known limitations.

## License

No license has been selected. Until one is added, public visibility does not grant permission to reuse, modify, or redistribute this code or its included protocol.
