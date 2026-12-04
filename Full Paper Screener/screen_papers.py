import os
import re
import time
import glob
import csv
import json
from typing import Literal
from pydantic import BaseModel, Field
from docx import Document
from google import genai
from google.genai import types
from dotenv import load_dotenv

# 1. SETUP
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))
API_KEY = os.environ.get("GEMINI_API_KEY")
if not API_KEY:
    raise RuntimeError("Set GEMINI_API_KEY in Full Paper Screener/.env or the environment.")

PROTOCOL_PATH = os.path.join(BASE_DIR, "GNF_Biomaterials_SR_Protocol.docx")
PDF_FOLDER = os.path.join(BASE_DIR, "papers")
OUTPUT_CSV = os.path.join(BASE_DIR, "ai_screening_results.csv")

PRIMARY_MODEL = "gemini-3.8-flash"
FALLBACK_MODEL = "gemini-4-hydrogen"  # Used automatically if PRIMARY_MODEL hits 503 overload

client = genai.Client(api_key=API_KEY)


# 2. PARSE YOUR EXISTING FILENAME CONVENTION (e.g., "207_-_Buentello-Volante_2020.pdf" or "1.pdf")
def parse_filename_metadata(filename: str) -> dict:
    stem = os.path.splitext(filename)[0]
    match = re.match(r"^(\d+)(?:_-_(.+?)_(\d{4}))?$", stem)
    if match:
        return {
            "covidence_id": int(match.group(1)),
            "file_author": match.group(2) or "",
            "file_year": match.group(3) or "",
        }
    return {"covidence_id": 999999, "file_author": "", "file_year": ""}


# 3. EXTRACT FULL PROTOCOL (PARAGRAPHS + TABLES) VERBATIM
def load_full_protocol(docx_path: str) -> str:
    if not os.path.exists(docx_path):
        raise FileNotFoundError(f"Protocol file not found at: {docx_path}")
    doc = Document(docx_path)
    chunks = []
    for block in doc.element.body:
        if block.tag.endswith("p"):
            text = "".join(block.itertext()).strip()
            if text:
                chunks.append(text)
        elif block.tag.endswith("tbl"):
            rows_text = []
            for tr in block.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tr"):
                cells = [
                    " ".join("".join(tc.itertext()).split())
                    for tc in tr.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tc")
                ]
                rows_text.append(" | ".join(cells))
            chunks.append("\n".join(rows_text))
    return "\n\n".join(chunks)


FULL_PROTOCOL_TEXT = load_full_protocol(PROTOCOL_PATH)


# 4. STRUCTURED OUTPUT SCHEMA
class ScreeningDecision(BaseModel):
    citation_detected: str = Field(description="First author last name and publication year from the PDF")
    decision: Literal[
        "INCLUDE",
        "EXCLUDE_HARMS_LOG",
        "EXCLUDE_MIXED_POOLED",
        "EXCLUDE_OTHER"
    ]
    prisma_exclusion_reason: Literal[
        "None (Included)",
        "Wrong intervention/operation (coaptation, graft, transfer, or no wrap)",
        "Preclinical/animal/cadaveric/in vitro",
        "<5 patients (Route to Harms Log)",
        "Mixed cohort (neurolysis + coaptation pooled inseparably)",
        "Wrong population (CNS, cranial, or dental/oral without peripheral nerve data)",
        "No clinical outcome at a defined postoperative timepoint",
        "Wrong publication type (review, editorial, conference abstract without full text)",
        "Non-English or published outside 1990-2026"
    ]
    neurolysis_sample_size: str = Field(
        description="Number of human patients undergoing decompression/neurolysis with a wrap, or 'Not separable'"
    )
    operation_and_nerve_continuity_quote: str = Field(
        description="Verbatim quote from Methods/Results proving nerve was intact/in continuity at decompression/neurolysis (or proving repair/coaptation)"
    )
    wrap_material_or_brand: str = Field(
        description="Exact commercial brand name or autologous tissue (vein, fat, muscle, fascia) used"
    )
    mixed_cohort_assessment: str = Field(
        description="State whether coaptation/graft/transfer patients were also in the study, and if so, whether neurolysis outcomes are reported separately"
    )
    outcome_and_timepoint_quote: str = Field(
        description="Verbatim quote confirming at least one clinical outcome measured at a defined postoperative timepoint"
    )
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    flags_for_human_reviewer: str = Field(
        description="Note any protocol edge cases (e.g., NerveTape, NeuroShield, Remplir, Hones 2023 COI, unclear follow-up) or 'None'"
    )


# 5. SYSTEM INSTRUCTION WITH FULL PROTOCOL + PRECEDENCE RULES
SYSTEM_INSTRUCTION = f"""
You are an expert systematic review methodologist acting as an independent full-text screener.
Below is the COMPLETE, VERBATIM Systematic Review Protocol for this project. Read and apply every rule in Sections 3, 4, 5, and 7.2 rigorously.

### OPERATIONAL PRECEDENCE RULES FOR SCREENING:
1. **Operation over Product:** Eligibility depends on the SURGICAL OPERATION, not the product alone. A wrap applied circumferentially around an intact nerve at decompression or neurolysis (primary, revision, or scar-related) is IN SCOPE. The exact same wrap applied at a coaptation, neurorrhaphy, nerve gap repair, graft, or nerve transfer is OUT OF SCOPE.
2. **Four-Way Routing:**
   - `INCLUDE`: Meets ALL inclusion criteria in Section 5 (Human, peripheral nerve decompression/neurolysis, circumferential wrap/barrier, >=5 neurolysis patients, >=1 clinical outcome at a defined postoperative timepoint, English, 1990-2026, full-text peer-reviewed).
   - `EXCLUDE_HARMS_LOG`: Meets clinical/operation criteria, EXCEPT sample size is <5 patients (case reports or series of 1-4 patients). Must be flagged for the separate harms log.
   - `EXCLUDE_MIXED_POOLED`: Study includes both neurolysis/decompression wraps AND coaptation/graft/transfer wraps, and outcomes for the neurolysis subgroup CANNOT be extracted separately.
   - `EXCLUDE_OTHER`: Fails any other inclusion criterion in Section 5.
3. **Edge-Case Clarifications (Section 11):**
   - **NerveTape:** Treat as a sutureless coaptation device (OUT OF SCOPE / Exclude unless used strictly around an intact nerve without coaptation, and always flag for human review).
   - **NeuroShield & Remplir:** Flag explicitly for human review if encountered.
   - **Hones et al. (2023):** Flag that Spencer Nichols has a declared COI and must not screen or extract this study.
   - **Background citations in Section 1** (e.g., Lans et al., Whistance et al.) are background context only—do not use them to alter eligibility.
4. **Evidence Grounding:** Extract verbatim quotes from the paper BEFORE committing to your decision. Do not guess sample sizes or timepoints.

==================== BEGIN FULL PROTOCOL DOCUMENT ====================
{FULL_PROTOCOL_TEXT}
==================== END FULL PROTOCOL DOCUMENT ====================
""".strip()


# 6. HELPER: RETRY ON 503 / 429 WITH AUTOMATIC MODEL FALLBACK
def generate_with_retry(uploaded_file, max_retries: int = 4):
    models_to_try = [PRIMARY_MODEL, PRIMARY_MODEL, FALLBACK_MODEL, FALLBACK_MODEL]
    for attempt in range(max_retries):
        current_model = models_to_try[attempt]
        try:
            response = client.models.generate_content(
                model=current_model,
                contents=[
                    uploaded_file,
                    "Screen this full-text paper against the systematic review protocol in your system instructions and return the structured JSON assessment."
                ],
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=ScreeningDecision,
                ),
            )
            return response, current_model
        except Exception as e:
            err_str = str(e)
            is_transient = ("503" in err_str) or ("UNAVAILABLE" in err_str) or ("429" in err_str) or ("RESOURCE_EXHAUSTED" in err_str)
            if is_transient and attempt < max_retries - 1:
                wait_sec = 15 * (attempt + 1)
                print(f"   -> {current_model} busy (503/429). Retrying in {wait_sec}s with {models_to_try[attempt + 1]}...")
                time.sleep(wait_sec)
            else:
                raise


# 7. RESUMABLE SCREENING LOOP IN NUMERIC COVIDENCE ID ORDER
def run_screening():
    pdf_files = glob.glob(os.path.join(PDF_FOLDER, "*.pdf"))
    if not pdf_files:
        print(f"No PDFs found in '{PDF_FOLDER}'.")
        return

    pdf_files.sort(key=lambda p: parse_filename_metadata(os.path.basename(p))["covidence_id"])

    fieldnames = [
        "covidence_id",
        "file_author",
        "file_year",
        "filename",
        "model_used",
        "prompt_tokens",
    ] + list(ScreeningDecision.model_fields.keys())

    completed_files = set()
    file_exists = os.path.exists(OUTPUT_CSV) and os.path.getsize(OUTPUT_CSV) > 0

    if file_exists:
        with open(OUTPUT_CSV, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                decision = row.get("decision", "")
                if row.get("filename") and not decision.startswith("ERROR"):
                    completed_files.add(row["filename"])

    remaining_pdfs = [
        p for p in pdf_files if os.path.basename(p) not in completed_files
    ]

    print(f"Loaded full protocol ({len(FULL_PROTOCOL_TEXT):,} chars).")
    print(f"Total PDFs: {len(pdf_files)} | Already done: {len(completed_files)} | Remaining: {len(remaining_pdfs)}")

    if not remaining_pdfs:
        print("All papers are already screened!")
        return

    with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()

        for idx, pdf_path in enumerate(remaining_pdfs, start=1):
            filename = os.path.basename(pdf_path)
            meta = parse_filename_metadata(filename)
            print(f"[{idx}/{len(remaining_pdfs)}] Screening #{meta['covidence_id']} ({filename})...")

            uploaded_file = None
            try:
                uploaded_file = client.files.upload(file=pdf_path)
                response, model_used = generate_with_retry(uploaded_file)

                result_data = json.loads(response.text)
                result_data.update(meta)
                result_data["filename"] = filename
                result_data["model_used"] = model_used
                result_data["prompt_tokens"] = getattr(response.usage_metadata, "prompt_token_count", "")
                writer.writerow(result_data)
                f.flush()

                print(f"   -> {result_data['decision']} ({model_used}) | Tokens: {result_data['prompt_tokens']} | Conf: {result_data['confidence']}")

            except Exception as e:
                print(f"   -> FAILED after retries on {filename}: {e}")
                row = dict(meta)
                row["filename"] = filename
                row["decision"] = f"ERROR: {e}"
                writer.writerow(row)
                f.flush()

            finally:
                if uploaded_file:
                    try:
                        client.files.delete(name=uploaded_file.name)
                    except Exception:
                        pass

            if idx < len(remaining_pdfs):
                time.sleep(12)

    print(f"\nDone! Results saved to {OUTPUT_CSV}")


if __name__ == "__main__":
    run_screening()