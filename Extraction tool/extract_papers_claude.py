import os
import re
import time
import glob
import csv
import json
import base64
from typing import Literal, Optional, List
from pydantic import BaseModel, Field
from docx import Document
import anthropic
from dotenv import load_dotenv

# 1. SETUP
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))
API_KEY = os.environ.get("ANTHROPIC_API_KEY")
if not API_KEY:
    raise RuntimeError("Set ANTHROPIC_API_KEY in Extraction tool/.env or the environment.")

PROTOCOL_PATH = os.path.join(BASE_DIR, "GNF_Biomaterials_SR_Protocol.docx")
PDF_FOLDER = os.path.join(BASE_DIR, "papers")
OUTPUT_DIR = os.path.join(BASE_DIR, "extraction_outputs")
CHECKPOINT_JSONL = os.path.join(OUTPUT_DIR, "extraction_checkpoint.jsonl")

MODEL_ID = "claude-sonnet-5-5"
EXTRACTOR_INITIALS = "AI-Sonnet5.5"

os.makedirs(OUTPUT_DIR, exist_ok=True)
client = anthropic.Anthropic(api_key=API_KEY)


# 2. LOAD FULL PROTOCOL (.docx) VERBATIM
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


# 3. EXACT CONTROLLED VOCABULARIES FROM EXTRACTION TEMPLATE
DesignType = Literal[
    "RCT",
    "Quasi-randomised",
    "Prospective comparative cohort",
    "Retrospective comparative cohort",
    "Case-control",
    "Prospective single-arm series",
    "Retrospective single-arm series",
    "Unclear",
]

IndicationType = Literal[
    "Recurrent/persistent cubital tunnel",
    "Recurrent/persistent carpal tunnel",
    "Primary decompression (prophylactic wrap)",
    "Scar neuropathy, nerve in continuity",
    "Other compression neuropathy",
    "Mixed, separable",
    "Mixed, not separable",
]

ProcedureType = Literal[
    "Revision neurolysis",
    "Primary decompression",
    "Both, separable",
    "Both, not separable",
]

MaterialPlatformType = Literal[
    "Collagen",
    "Porcine SIS / ECM",
    "Chitosan",
    "Amnion / placental membrane",
    "Hyaluronate-alginate hydrogel",
    "Autologous vein",
    "Autologous fat",
    "Autologous fascia or muscle",
    "Other synthetic",
    "Multiple, separable",
    "Multiple, not separable",
    "Not specified",
]

FundingSourceType = Literal[
    "Industry-funded",
    "Industry author or consultant, no direct funding",
    "Non-industry / institutional",
    "None declared",
    "Not reported",
]

CometCoreAreaType = Literal[
    "Death",
    "Physiological/clinical",
    "Life impact",
    "Resource use",
    "Adverse events",
]

CometDomainType = Literal[
    "1 Mortality/survival",
    "2 Blood and lymphatic system outcomes",
    "3 Cardiac outcomes",
    "4 Congenital, familial and genetic outcomes",
    "5 Endocrine outcomes",
    "6 Ear and labyrinth outcomes",
    "7 Eye outcomes",
    "8 Gastrointestinal outcomes",
    "9 General outcomes",
    "10 Hepatobiliary outcomes",
    "11 Immune system outcomes",
    "12 Infection and infestation outcomes",
    "13 Injury and poisoning outcomes",
    "14 Metabolism and nutrition outcomes",
    "15 Musculoskeletal and connective tissue outcomes",
    "16 Outcomes relating to neoplasms",
    "17 Nervous system outcomes",
    "18 Pregnancy, puerperium and perinatal outcomes",
    "19 Renal and urinary outcomes",
    "20 Reproductive system and breast outcomes",
    "21 Psychiatric outcomes",
    "22 Respiratory, thoracic and mediastinal outcomes",
    "23 Skin and subcutaneous tissue outcomes",
    "24 Vascular outcomes",
    "25 Physical functioning",
    "26 Social functioning",
    "27 Role functioning",
    "28 Emotional functioning/well-being",
    "29 Cognitive functioning",
    "30 Global quality of life",
    "31 Perceived health status",
    "32 Delivery of care",
    "33 Personal circumstances",
    "34 Economic",
    "35 Hospital",
    "36 Need for further intervention",
    "37 Societal/carer burden",
    "38 Adverse events/effects",
]

NerveSubdomainType = Literal[
    "Sensory recovery",
    "Motor recovery / strength",
    "Electrodiagnostic (NCS/EMG)",
    "Pain",
    "Paraesthesia / numbness",
    "Range of motion",
    "Provocative testing",
    "Imaging / nerve gliding / scar",
    "Symptom recurrence",
    "Reoperation / revision",
    "Wrap removal",
    "Device-specific local reaction",
    "Wound / infection",
    "Return to work",
    "Patient satisfaction",
    "Not applicable",
]

ReporterType = Literal[
    "Patient-reported (PROM)",
    "Clinician-assessed examination",
    "Physiological / electrodiagnostic",
    "Imaging-derived",
    "Device- or procedure-related record",
    "Chart abstraction / administrative",
    "Composite of several sources",
    "Cannot determine",
]


# 4. STRUCTURED PYDANTIC SCHEMAS MATCHING ALL 5 TEMPLATE TABS
class StudyLevelData(BaseModel):
    first_author: str = Field(description="Last name of first author")
    year: str = Field(description="4-digit publication year, or 'NR'")
    title: str = Field(description="Full article title verbatim")
    journal: str = Field(description="Journal name (abbreviated or full as shown)")
    pmid: str = Field(description="PMID if printed in PDF, otherwise 'NR'")
    doi: str = Field(description="DOI if printed in PDF, otherwise 'NR'")
    country: str = Field(description="Country/countries of study, or 'NR'")
    design: DesignType
    centres: str = Field(description="'Single', 'Multicentre (N=...)', or 'NR'")
    enrolment_period: str = Field(description="Dates/years of patient enrolment, or 'NR'")
    n_enrolled: str = Field(description="Total N enrolled (for neurolysis cohort if separable), or 'NR'")
    n_analysed: str = Field(description="Total N analysed at follow-up, or 'NR'")
    n_receiving_wrap: str = Field(description="N patients receiving a nerve wrap at decompression/neurolysis, or 'NR'")
    indication: IndicationType
    procedure_type: ProcedureType
    nerves: str = Field(description="Peripheral nerve(s) treated (e.g., 'Ulnar', 'Median', 'Median and Ulnar')")
    wrap_product_verbatim: str = Field(description="Exact wrap product name or autologous tissue as named by authors")
    manufacturer: str = Field(description="Manufacturer name if stated, 'Autologous', or 'NR'")
    material_platform: MaterialPlatformType
    comparator_verbatim: str = Field(description="Comparator group verbatim, or 'None (single-arm)'")
    mean_median_followup_months: str = Field(description="Mean or median follow-up in months (specify if median), or 'NR'")
    followup_range: str = Field(description="Follow-up range (e.g., '12-48 mo'), or 'NR'")
    funding_source: FundingSourceType
    industry_coi_declared: Literal["Yes", "No", "Unclear"]
    registry_id: str = Field(description="Trial registry ID (e.g., NCT...) if stated, otherwise 'None'")
    primary_outcome_designated: Literal["Yes", "No"]


class OutcomeLevelRow(BaseModel):
    outcome_verbatim: str = Field(
        description="EXACT outcome name as written by authors (keep capitalisation, abbreviations, phrasing). Never tidy or standardise."
    )
    comet_core_area: CometCoreAreaType
    comet_domain: CometDomainType = Field(
        description="Named adverse events go in the domain of the event itself (e.g., wrap extrusion -> 15 Musculoskeletal), NOT 38. Use 38 ONLY for generic labels like 'complications' or 'adverse events'."
    )
    nerve_specific_subdomain: NerveSubdomainType
    additional_domains_if_composite: str = Field(
        description="If composite outcome, list all other applicable COMET domains; otherwise 'None'"
    )
    benefit_or_harm: Literal["Benefit", "Harm", "Not stated"]
    instrument_or_definition_verbatim: str = Field(
        description="Scale, threshold, scoring system, or definition verbatim, or 'Not defined'"
    )
    reporter_type: ReporterType
    definition_provided: Literal["Explicit definition given", "Partial / ambiguous", "No definition given"]
    threshold_or_cutoff_stated: str = Field(description="'Yes' (briefly state threshold) or 'No'")
    timepoints_reported: str = Field(
        description="Postoperative intervals measured (e.g., 'Preop, 3 mo, 12 mo' or 'Preop and final (mean 30 mo)'), or 'NR'"
    )
    followup_type: Literal["Fixed timepoint(s)", "Variable / mean only", "Not reported"]
    primary_designation: Literal["Primary", "Secondary", "Not specified"]
    reported_in_abstract: Literal["Yes", "No", "Unclear"]
    extent_reported: Literal[
        "Numeric data for all patients",
        "Numeric data partial",
        "Narrative only",
        "Named but not reported",
    ]
    located_in: str = Field(description="Page number(s), section, table, or figure (e.g., 'p. 2060, Table II')")
    notes: str = Field(description="Brief methodological note if needed, otherwise 'None'")


class HarmsLogRow(BaseModel):
    citation: str = Field(description="Full citation as shown in PDF")
    source_type: Literal["Case report", "Case series (<5)", "Within a larger study", "Regulatory database"]
    n_patients: str = Field(description="Number of patients affected/reported")
    product_verbatim: str = Field(description="Wrap product or material verbatim")
    material_platform: MaterialPlatformType
    indication: str = Field(description="Clinical indication")
    event_verbatim: str = Field(description="Adverse event exactly as described by authors")
    time_to_event: str = Field(description="Time from wrap placement to event, or 'NR'")
    management: str = Field(description="How the event was managed (e.g., 'Wrap removal'), or 'NR'")
    resolution: str = Field(description="Clinical outcome after management, or 'NR'")
    notes: str = Field(description="Brief notes, or 'None'")


class RegistryComparisonRow(BaseModel):
    registry: Literal["ClinicalTrials.gov", "WHO ICTRP", "ISRCTN", "Other", "None found"]
    registry_id: str
    registered_primary_outcome_verbatim: str = Field(description="Verbatim if reported in paper, else 'NR (check registry)'")
    published_primary_outcome_verbatim: str = Field(description="Published primary outcome verbatim, or 'NR'")
    concordant: Literal["Yes", "No", "Partial", "No primary designated in either"]
    nature_of_discordance: str = Field(description="Description or 'NR'")
    registered_secondary_not_published: str = Field(description="Description or 'NR'")
    published_not_registered: str = Field(description="Description or 'NR'")
    notes: str = Field(description="Brief notes, or 'None'")


class MixedCohortRow(BaseModel):
    citation: str
    pmid: str = Field(description="PMID if shown, else 'NR'")
    settings_pooled: str = Field(description="e.g., 'Revision neurolysis and primary coaptation'")
    separable: Literal["Yes", "No", "Unclear"]
    decision: Literal["Included, subgroup extracted", "Excluded, not separable", "Pending author contact"]
    n_in_neurolysis_subgroup: str = Field(description="Number if known, else 'NR'")
    notes: str = Field(description="Explain why separable or not separable")


class PaperExtractionResult(BaseModel):
    routing: Literal[
        "INCLUDE_MAIN",
        "HARMS_LOG_ONLY",
        "MIXED_COHORT_EXCLUDED",
        "EXCLUDE_OTHER",
    ]
    routing_rationale: str = Field(description="1-2 sentence explanation for the routing decision")
    study_level: Optional[StudyLevelData] = None
    outcomes: List[OutcomeLevelRow] = Field(default_factory=list)
    harms_log_entries: List[HarmsLogRow] = Field(default_factory=list)
    registry_comparison: Optional[RegistryComparisonRow] = None
    mixed_cohort_entry: Optional[MixedCohortRow] = None


JSON_SCHEMA = anthropic.transform_schema(PaperExtractionResult)


# 5. SYSTEM INSTRUCTION COMBINING FULL PROTOCOL + EXTRACTION TEMPLATE RULES
SYSTEM_INSTRUCTION = f"""
You are a senior systematic review data extractor working on the Global Nerve Foundation Biomaterials Delphi systematic review.
Read the full-text clinical PDF (including ALL text, tables, figures, and captions) and perform complete, verbatim, audit-ready data extraction according to BOTH the Extraction Rules and the Full Protocol below.

### EXTRACTION TEMPLATE RULES (GNF Wraps SR v1.0):
1. **UNIT OF EXTRACTION:** The individual reported outcome, not the study. Every distinct outcome reported in text, tables, or figures gets its own row in `outcomes` (typical studies report 8 to 20+ outcomes—do NOT merge distinct outcomes). Study-level facts are recorded once in `study_level`.
2. **ROUTING:**
   - `INCLUDE_MAIN`: Human clinical study, peripheral nerve decompression/neurolysis (primary, revision, or scar-related with nerve in continuity), circumferential wrap/barrier, >=5 neurolysis patients (or mixed cohort where neurolysis outcomes ARE separable), >=1 clinical outcome at a defined postoperative timepoint, English, 1990-2026, full-text peer-reviewed. Populate `study_level` and `outcomes` (plus `registry_comparison` if registered, and `mixed_cohort_entry` if separable mixed cohort).
   - `HARMS_LOG_ONLY`: Case reports and series of <5 patients meeting clinical criteria. Populate `harms_log_entries` ONLY (leave `study_level` null and `outcomes` empty so they never enter outcome denominators).
   - `MIXED_COHORT_EXCLUDED`: Applies wraps to both neurolysis and coaptation/graft/transfer and outcomes CANNOT be extracted separately for neurolysis. Populate `mixed_cohort_entry` ONLY.
   - `EXCLUDE_OTHER`: Out of scope (coaptation/graft/transfer only, preclinical/cadaveric, CNS/cranial/dental without peripheral nerve data, narrative review/editorial/abstract only, no clinical outcome).
3. **VERBATIM FIRST:** Record `outcome_verbatim` EXACTLY as the authors name it, including capitalisation, abbreviations, and awkward phrasing. Do not tidy, expand, or standardise.
4. **CLASSIFY IN TWO PARTS (Dodd et al., 2018):** Every outcome gets a COMET domain AND a Benefit/Harm flag. A specifically named adverse event MUST be classified in the domain of the event itself with `benefit_or_harm = "Harm"` (e.g., wrap extrusion -> `15 Musculoskeletal and connective tissue outcomes` + `Harm`; wound infection -> `12 Infection and infestation outcomes` + `Harm`; reoperation -> `36 Need for further intervention` + `Harm`). Reserve `38 Adverse events/effects` ONLY for generically labelled outcomes ("complications", "adverse events", "safety") with no specific event named.
5. **COMPOSITE OUTCOMES:** Put the main domain in `comet_domain` and list all other applicable domains in `additional_domains_if_composite`.
6. **NERVE-SPECIFIC SUBDOMAIN:** Preserves granularity without breaking COMET compatibility. Use `'Not applicable'` rather than forcing a fit.
7. **UNKNOWN FIELDS:** Enter `'NR'` for not reported, or `'Unclear'` where ambiguous. Never leave a field blank to mean 'no', and never infer values the paper does not state.
8. **EDGE CASES (Section 11):** Flag **NerveTape** (sutureless coaptation device -> out of scope unless strictly intact nerve), **NeuroShield**, **Remplir**, and **Hones et al. (2023)** (COI: Spencer Nichols) in `notes` if encountered.

==================== BEGIN FULL SYSTEMATIC REVIEW PROTOCOL ====================
{FULL_PROTOCOL_TEXT}
==================== END FULL SYSTEMATIC REVIEW PROTOCOL ====================
""".strip()


# 6. HELPERS
def get_study_id(filename: str, fallback_idx: int) -> str:
    stem = os.path.splitext(filename)[0]
    match = re.match(r"^(\d+)", stem)
    return f"S-{match.group(1)}" if match else f"S-{fallback_idx:03d}"


def sort_key(path: str):
    stem = os.path.splitext(os.path.basename(path))[0]
    match = re.match(r"^(\d+)", stem)
    return (0, int(match.group(1)), stem) if match else (1, 0, stem.lower())


def extract_single_pdf(pdf_path: str, max_retries: int = 3):
    with open(pdf_path, "rb") as f:
        pdf_b64 = base64.standard_b64encode(f.read()).decode("utf-8")

    for attempt in range(max_retries):
        try:
            response = client.messages.create(
                model=MODEL_ID,
                max_tokens=16000,
                system=[
                    {
                        "type": "text",
                        "text": SYSTEM_INSTRUCTION,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "document",
                                "source": {
                                    "type": "base64",
                                    "media_type": "application/pdf",
                                    "data": pdf_b64,
                                },
                            },
                            {
                                "type": "text",
                                "text": (
                                    "Extract all study-level and outcome-level data (or route to Harms log / "
                                    "Excluded mixed cohort / Exclude other) from this full-text PDF strictly "
                                    "following the protocol and extraction rules in your system instructions."
                                ),
                            },
                        ],
                    }
                ],
                output_config={
                    "format": {
                        "type": "json_schema",
                        "schema": JSON_SCHEMA,
                    }
                },
            )
            return response
        except (anthropic.RateLimitError, anthropic.APIStatusError) as e:
            status = getattr(e, "status_code", 0)
            if status in (429, 500, 503, 529) and attempt < max_retries - 1:
                wait_sec = 20 * (attempt + 1)
                print(f"   -> API busy ({status}). Retrying in {wait_sec}s...")
                time.sleep(wait_sec)
            else:
                raise


# 7. WRITE ALL CSVs CLEANLY FROM CHECKPOINT (NO DUPLICATES ON RESUME)
def write_csv(path: str, headers: list, rows: list):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)


def rebuild_csvs_from_checkpoint():
    if not os.path.exists(CHECKPOINT_JSONL):
        return

    study_rows, outcome_rows, harms_rows, registry_rows, mixed_rows, excluded_other_rows = [], [], [], [], [], []
    harms_counter, mixed_counter = 1, 1

    with open(CHECKPOINT_JSONL, "r", encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]

    for rec in records:
        if rec.get("error"):
            continue

        study_id = rec["study_id"]
        filename = rec["filename"]
        data = rec["extraction"]
        routing = data.get("routing")

        if routing == "INCLUDE_MAIN" and data.get("study_level"):
            s = data["study_level"]
            outcomes = data.get("outcomes", [])
            study_rows.append([
                study_id, s["first_author"], s["year"], s["title"], s["journal"],
                s["pmid"], s["doi"], s["country"], s["design"], s["centres"],
                s["enrolment_period"], s["n_enrolled"], s["n_analysed"], s["n_receiving_wrap"],
                s["indication"], s["procedure_type"], s["nerves"], s["wrap_product_verbatim"],
                s["manufacturer"], s["material_platform"], s["comparator_verbatim"],
                s["mean_median_followup_months"], s["followup_range"], s["funding_source"],
                s["industry_coi_declared"], s["registry_id"], s["primary_outcome_designated"],
                len(outcomes), EXTRACTOR_INITIALS,
            ])

            for o_idx, o in enumerate(outcomes, start=1):
                outcome_rows.append([
                    f"{study_id}-{o_idx:02d}", study_id, o["outcome_verbatim"],
                    o["comet_core_area"], o["comet_domain"], o["nerve_specific_subdomain"],
                    o["additional_domains_if_composite"], o["benefit_or_harm"],
                    o["instrument_or_definition_verbatim"], o["reporter_type"],
                    o["definition_provided"], o["threshold_or_cutoff_stated"],
                    o["timepoints_reported"], o["followup_type"], o["primary_designation"],
                    o["reported_in_abstract"], o["extent_reported"], o["located_in"],
                    EXTRACTOR_INITIALS, o["notes"],
                ])

            reg = data.get("registry_comparison")
            if reg and reg.get("registry") != "None found":
                registry_rows.append([
                    study_id, reg["registry"], reg["registry_id"],
                    reg["registered_primary_outcome_verbatim"], reg["published_primary_outcome_verbatim"],
                    reg["concordant"], reg["nature_of_discordance"],
                    reg["registered_secondary_not_published"], reg["published_not_registered"],
                    EXTRACTOR_INITIALS, reg["notes"],
                ])

        for h in data.get("harms_log_entries", []):
            harms_rows.append([
                f"H-{harms_counter:02d}", h["citation"], h["source_type"], h["n_patients"],
                h["product_verbatim"], h["material_platform"], h["indication"],
                h["event_verbatim"], h["time_to_event"], h["management"], h["resolution"],
                EXTRACTOR_INITIALS, f"[{filename}] {h['notes']}",
            ])
            harms_counter += 1

        m = data.get("mixed_cohort_entry")
        if m:
            mixed_rows.append([
                f"M-{mixed_counter:02d}", m["citation"], m["pmid"], m["settings_pooled"],
                m["separable"], m["decision"], m["n_in_neurolysis_subgroup"],
                EXTRACTOR_INITIALS, f"[{filename}] {m['notes']}",
            ])
            mixed_counter += 1

        if routing == "EXCLUDE_OTHER":
            excluded_other_rows.append([study_id, filename, data.get("routing_rationale", "")])

    write_csv(
        os.path.join(OUTPUT_DIR, "1_study_level.csv"),
        [
            "Study ID", "First author", "Year", "Title", "Journal", "PMID", "DOI", "Country",
            "Design", "Centres", "Enrolment period", "N enrolled", "N analysed", "N receiving wrap",
            "Indication", "Procedure type", "Nerve(s)", "Wrap product (verbatim)", "Manufacturer",
            "Material platform", "Comparator (verbatim)", "Mean/median follow-up (months)",
            "Follow-up range", "Funding source", "Industry COI declared", "Registry ID",
            "Primary outcome designated", "N outcomes extracted", "Extractor",
        ],
        study_rows,
    )
    write_csv(
        os.path.join(OUTPUT_DIR, "2_outcome_level.csv"),
        [
            "Outcome ID", "Study ID", "Outcome as named by authors (VERBATIM)", "COMET core area",
            "COMET domain", "Nerve-specific subdomain", "Additional domains if composite",
            "Benefit or harm", "Measurement instrument or definition (VERBATIM)", "Reporter type",
            "Definition provided", "Threshold or cut-off stated", "Timepoint(s) reported",
            "Follow-up type", "Primary designation", "Reported in abstract", "Extent reported",
            "Located in (page/table/figure)", "Extractor", "Notes",
        ],
        outcome_rows,
    )
    write_csv(
        os.path.join(OUTPUT_DIR, "3_harms_log.csv"),
        [
            "Record ID", "Citation", "Source type", "N patients", "Product (verbatim)",
            "Material platform", "Indication", "Event as described (VERBATIM)", "Time to event",
            "Management", "Resolution", "Extractor", "Notes",
        ],
        harms_rows,
    )
    write_csv(
        os.path.join(OUTPUT_DIR, "4_registry_comparison.csv"),
        [
            "Study ID", "Registry", "Registry ID", "Registered primary outcome (VERBATIM)",
            "Published primary outcome (VERBATIM)", "Concordant", "Nature of discordance",
            "Registered secondary outcomes not published", "Published outcomes not registered",
            "Extractor", "Notes",
        ],
        registry_rows,
    )
    write_csv(
        os.path.join(OUTPUT_DIR, "5_excluded_mixed_cohort.csv"),
        [
            "Record ID", "Citation", "PMID", "Settings pooled", "Separable", "Decision",
            "N in neurolysis subgroup if known", "Extractor", "Notes",
        ],
        mixed_rows,
    )
    write_csv(
        os.path.join(OUTPUT_DIR, "6_excluded_other_log.csv"),
        ["Study ID", "Filename", "Exclusion Rationale"],
        excluded_other_rows,
    )


# 8. MAIN RESUMABLE EXTRACTION LOOP
def run_extraction():
    pdf_files = sorted(glob.glob(os.path.join(PDF_FOLDER, "*.pdf")), key=sort_key)
    if not pdf_files:
        print(f"No PDFs found in '{PDF_FOLDER}'.")
        return

    completed_files = set()
    if os.path.exists(CHECKPOINT_JSONL):
        with open(CHECKPOINT_JSONL, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    if not rec.get("error") and rec.get("filename"):
                        completed_files.add(rec["filename"])

    remaining_pdfs = [p for p in pdf_files if os.path.basename(p) not in completed_files]
    print(f"Loaded protocol ({len(FULL_PROTOCOL_TEXT):,} chars).")
    print(f"Total PDFs: {len(pdf_files)} | Already done: {len(completed_files)} | Remaining: {len(remaining_pdfs)}")

    if not remaining_pdfs:
        rebuild_csvs_from_checkpoint()
        print(f"All papers extracted! CSVs saved in: {OUTPUT_DIR}")
        return

    for idx, pdf_path in enumerate(remaining_pdfs, start=1):
        filename = os.path.basename(pdf_path)
        study_id = get_study_id(filename, len(completed_files) + idx)
        print(f"[{idx}/{len(remaining_pdfs)}] Extracting {study_id} ({filename})...")

        try:
            response = extract_single_pdf(pdf_path)
            json_text = next(b.text for b in response.content if b.type == "text")
            extraction_data = json.loads(json_text)

            record = {
                "study_id": study_id,
                "filename": filename,
                "model": MODEL_ID,
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "extraction": extraction_data,
            }
            with open(CHECKPOINT_JSONL, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

            rebuild_csvs_from_checkpoint()

            n_out = len(extraction_data.get("outcomes", []))
            n_harms = len(extraction_data.get("harms_log_entries", []))
            print(
                f"   -> {extraction_data['routing']} | Outcomes: {n_out} | Harms: {n_harms} | "
                f"Tokens: {response.usage.input_tokens} in / {response.usage.output_tokens} out"
            )

        except Exception as e:
            print(f"   -> FAILED on {filename}: {e}")
            with open(CHECKPOINT_JSONL, "a", encoding="utf-8") as f:
                f.write(json.dumps({"study_id": study_id, "filename": filename, "error": str(e)}) + "\n")

        if idx < len(remaining_pdfs):
            time.sleep(6)

    print(f"\nDone! Open your CSV files inside:\n{OUTPUT_DIR}")


if __name__ == "__main__":
    run_extraction()