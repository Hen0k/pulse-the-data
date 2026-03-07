"""Extraction helpers built on top of ``langextract``.

The core function is ``extract_markdown`` which accepts a block of text and
returns an ``ExtractionResult`` (defined in :mod:`models`). The result is
partially normalised so the downstream code doesn’t need to know anything
about the internal structure of the ``AnnotatedDocument`` produced by
langextract.  

The module also exports the original prompt and a handful of examples; the
"evaluation" pipeline will pass the prompt back to the LLM when scoring the
output so that it can judge completeness/accuracy relative to the instructions.
"""
from __future__ import annotations
import os
from typing import Any, Dict, List, Optional, Tuple
from dotenv import load_dotenv

import langextract as lx
from tenacity import retry, stop_after_attempt, wait_exponential
from .models import (
    Asset,
    Company,
    ExtractionResult,
    Metric,
    Region,
    Report,
)

load_dotenv()  # load env vars from .env file if present
# the instructions we send to langextract.  this is intentionally long because
# the evaluation step will reuse the same text when asking the LLM to score the
# extractor output.
PROMPT_DESCRIPTION = text = """Assume you are an expert financial analyst
specializing in the mining industry. You have been tasked with extracting key
operational and financial metrics from a collection of markdown reports
published by various mining companies.

The only metrics you need to extract are production volume and all-in
sustaining costs (AISC) at both the company and mine level for all reported
periods. Include guidance and projections where available. Each metric should
also indicate the commodity or metal involved (e.g. gold, copper, silver).
Use exact text for extractions. Do not paraphrase or overlap entities.

Usually the company details and metrics will be in the top half of the
reports, while mine-level details will be in the bottom half. Sometimes, these
will be presented as geographical regions, or as other groups under the main
company and won't have actual mine level breakdowns. You should still extract
the metrics for these groups, but just label them as "region" or "group"
instead of "mine".

They will often be presented in tables, but sometimes they will be in the text.
You should extract from both sources.

They will have accompanying time frame for each metric. Sometimes they will be
historical (e.g. Q1 2024, FY 2023) and sometimes they will be forward looking
guidance (e.g. FY 2025). You should extract both.

If the report date is in a financial quarter or year that hasn't concluded
yet, you should label the period as "guidance" or "projection" instead of
"reported" or "actuals".

For consistency, only use "guidance" and "actuals" to label the periods.
If a metric is reported without a specific time frame, label the period as
"unspecified". If it's not clear whether it's guidance or actuals, label it as
"unknown".

If a metric at one part is specified as being included in the totals, there is
usually a table or text that breaks down the totals into the individual
components. You should extract from these tables or text to get the specific
values for each component, even if the total is reported as "included in
totals" or something similar.

**Caveat:** reports sometimes mention regions and then list assets or mines
belonging to that region, but the accompanying metrics are only provided at
the region level. In such cases the extractor should still record the asset
names (with empty metric lists) and attach the available figures to the
containing region. Downstream logic (cleaning/evaluation) can handle the
absence of per-asset metrics gracefully.

To reiterate the instructions, extract the production volume and all-in
sustaining costs (AISC) for each commodity at both the company and mine or
region or group level for all periods available in the document. Include
guidance and projections where available. Use exact text for extractions. Do
not paraphrase or overlap entities.

Return results as a hierarchy

- Company
  - name
  - headquarters / location
  - report_period
  - exchange traded on with ticker symbols
  - tickers
  - metrics (commodity, production volume, aisc with each period available)
  - mines: list of
      - name
      - location
      - metrics (commodity, production volume, aisc with each period available)

Return ONLY a valid JSON object. All values must be strings, numbers, or booleans. If a field is missing return "not found"."""

# a handful of real examples pulled from the notebook earlier – they’re not
# strictly required, but langextract requires at least one example.
EXAMPLES: List[lx.data.ExampleData] = []

# the example list is built lazily so we don’t have to duplicate the
# ridiculously long definitions from the notebook here.  only one example is
# strictly required for the extractor to function.
#
# NOTE: we intentionally pass only enough attributes that downstream code can
# easily convert them to our dataclasses; the full notebook shows much more
# information so developers can replicate if they want to experiment.
EXAMPLES.append(
    lx.data.ExampleData(
        text=(
            "Endeavour Mining plc (LSE:EDV, TSX:EDV, OTCQX:EDVMF) is pleased to "
            "announce its unaudited preliminary financial and operating results for "
            "the fourth quarter and full year 2025. FY-2025 production of 1,209koz "
            "at AISC of ~1,435/oz. Table 4: Consolidated Group Production Houndé "
            "257 koz Table 5: Consolidated All-In Sustaining Costs Houndé "
            "~1,355 $/oz"
        ),
        extractions=[
            lx.data.Extraction(
                extraction_class="company",
                extraction_text="Endeavour Mining plc",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "headquarters": "London, UK",
                    "report_period": "full year 2025",
                    "report_date": "29 January 2026",
                    "tickers": "LSE:EDV,TSX:EDV,OTCQX:EDVMF",
                },
            ),
            lx.data.Extraction(
                extraction_class="company_metric",
                extraction_text="FY-2025 production of 1,209koz",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "commodity": "gold",
                    "metric": "production",
                    "period": "FY-2025",
                    "period_type": "actuals",
                    "value": "1,209koz",
                },
            ),
            lx.data.Extraction(
                extraction_class="company_metric",
                extraction_text="AISC of ~1,435/oz",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "commodity": "gold",
                    "metric": "aisc",
                    "period": "FY-2025",
                    "period_type": "actuals",
                    "value": "~1,435/oz",
                },
            ),
        ],
    )
)
EXAMPLES.extend(
    [
    lx.data.ExampleData(
        text=(
            "Endeavour Mining plc (LSE:EDV, TSX:EDV, OTCQX:EDVMF) is pleased to "
            "announce its unaudited preliminary financial and operating results for "
            "the fourth quarter and full year 2025. FY-2025 production of 1,209koz "
            "at AISC of ~1,435/oz. Table 4: Consolidated Group Production Houndé "
            "257 koz Table 5: Consolidated All-In Sustaining Costs Houndé "
            "~1,355 $/oz"
            """London, 29 January 2026 – Endeavour Mining plc (LSE:EDV, TSX:EDV, OTCQX:EDVMF) ("Endeavour" or the "Group" or the "Company") is pleased to announce its unaudited preliminary financial and operating results for the fourth quarter and full year 2025, with highlights provided in Table 1 below."""
            """
            # CEO Commentary

            Ian Cockerill, Chief Executive Officer, commented: """
        ),
        extractions=[
            lx.data.Extraction(
                extraction_class="company",
                extraction_text="Endeavour Mining plc",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "headquarters": "London, UK",
                    "report_period": "full year 2025",
                    "report_date": "29 January 2026",
                    "tickers": "LSE:EDV,TSX:EDV,OTCQX:EDVMF",
                    "ceo": "Ian Cockerill",
                },
            ),
            # lx.data.Extraction(
            #     extraction_class="report period",
            #     extraction_text="the fourth quarter and full year 2025",
            #     attributes={
            #         "company_name": "Endeavour Mining plc",
            #         "report_period": "FY-2025",
            #     },
            # ),
            lx.data.Extraction(
                extraction_class="company_metric",
                extraction_text="FY-2025 production of 1,209koz",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "commodity": "gold",
                    "metric": "production",
                    "period": "FY-2025",
                    "period_type": "actuals",
                    "value": "1,209koz",
                },
            ),
            lx.data.Extraction(
                extraction_class="company_metric",
                extraction_text="AISC of ~1,435/oz",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "commodity": "gold",
                    "metric": "aisc",
                    "period": "FY-2025",
                    "period_type": "actuals",
                    "value": "~1,435/oz",
                },
            ),
            lx.data.Extraction(
                extraction_class="mine",
                extraction_text="Houndé",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "asset_name": "Houndé", 
                    "location": "Burkina Faso",
                    "type": "mine",
                },
            ),
            lx.data.Extraction(
                extraction_class="mine_metric",
                extraction_text="Houndé 257 koz",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "asset_name": "Houndé",
                    "commodity": "gold",
                    "metric": "production",
                    "period": "FY-2025",
                    "period_type": "actuals",
                    "value": "257koz",
                },
            ),
            lx.data.Extraction(
                extraction_class="mine_metric",
                extraction_text="Houndé ~1,355 $/oz",
                attributes={
                    "company_name": "Endeavour Mining plc",
                    "asset_name": "Houndé",
                    "commodity": "gold",
                    "metric": "aisc",
                    "period": "FY-2025",
                    "period_type": "actuals",
                    "value": "~1,355 $/oz",
                },
            ),
        ],
    ),
    lx.data.ExampleData(
        text=(
            "Barrick Mining Corporation (NYSE: B) (TSX: ABX) today reported its third quarter 2025 results. "
            "Q3 gold production 4% higher than Q2 at 829,000 ounces; copper production of 55,000 tonnes. "
            "All-in Sustaining Costs ($/oz) 1,538. North America Region: Production (thousands of ounces) 429, "
            "All-in Sustaining Costs ($/oz) 1,512. Lumwana: Production (thousands of tonnes) included in copper totals."
        ),
        extractions=[
            lx.data.Extraction(
                extraction_class="company",
                extraction_text="Barrick Mining Corporation",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "headquarters": "Toronto, ON",
                    "report_period": "Q3-2025",
                    "tickers": "NYSE:B,TSX:ABX",
                },
            ),
            lx.data.Extraction(
                extraction_class="company_metric",
                extraction_text="Q3 gold production 4% higher than Q2 at 829,000 ounces",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "commodity": "gold",
                    "metric": "production volume",
                    "period": "Q3-2025",
                    "period_type": "actuals",
                    "value": "829,000 ounces",
                },
            ),
            lx.data.Extraction(
                extraction_class="company_metric",
                extraction_text="All-in Sustaining Costs ($/oz) 1,538",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "commodity": "gold",
                    "metric": "aisc",
                    "period": "Q3-2025",
                    "period_type": "actuals",
                    "value": "$1,538/oz",
                },
            ),
            lx.data.Extraction(
                extraction_class="company_metric",
                extraction_text="copper production of 55,000 tonnes",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "commodity": "copper",
                    "metric": "production volume",
                    "period": "Q3-2025",
                    "period_type": "actuals",
                    "value": "55,000 tonnes",
                },
            ),
            lx.data.Extraction(
                extraction_class="mine",
                extraction_text="North America Region",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "asset_name": "North America Region",
                    "location": "North America",
                    "type": "region",
                },
            ),
            lx.data.Extraction(
                extraction_class="mine_metric",
                extraction_text="North America Region: Production (thousands of ounces) 429",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "asset_name": "North America Region",
                    "commodity": "gold",
                    "metric": "production volume",
                    "period": "Q3-2025",
                    "period_type": "actuals",
                    "value": "429,000 ounces",
                },
            ),
            lx.data.Extraction(
                extraction_class="mine_metric",
                extraction_text="North America Region: All-in Sustaining Costs ($/oz) 1,512",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "asset_name": "North America Region",
                    "commodity": "gold",
                    "metric": "aisc",
                    "period": "Q3-2025",
                    "period_type": "actuals",
                    "value": "$1,512/oz",
                },
            ),
            lx.data.Extraction(
                extraction_class="mine",
                extraction_text="Lumwana",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "asset_name": "Lumwana",
                    "location": "Zambia",
                    "type": "mine",
                },
            ),
            lx.data.Extraction(
                extraction_class="mine_metric",
                extraction_text="Lumwana: Production (thousands of tonnes) included in copper totals",
                attributes={
                    "company_name": "Barrick Mining Corporation",
                    "asset_name": "Lumwana",
                    "commodity": "copper",
                    "metric": "production volume",
                    "period": "Q3-2025",
                    "period_type": "actuals",
                    "value": "included in copper totals",
                },
            ),
        ],
    ),
]
)

# utility helpers -----------------------------------------------------------

def _normalize_doc(doc: Any) -> Dict[str, Any]:
    """Turn the langextract output into a plain dict so callers don’t have to
    care.
    """
    if isinstance(doc, dict):
        return doc
    if hasattr(doc, "to_dict"):
        return doc.to_dict()
    # last resort – rely on __dict__
    return {k: v for k, v in getattr(doc, "__dict__", {}).items()}


def _make_metric(attrs: Dict[str, Any], report_file: Optional[str] = None) -> Metric:
    # the model stores metrics in a flexible list so we can add more types later.
    metric = Metric(
        commodity=attrs.get("commodity"),
        period=attrs.get("period"),
        period_type=attrs.get("period_type"),
        report_file=report_file,
    )
    value = attrs.get("value")
    metric_type = attrs.get("metric") or ""
    if (metric_type == "production" or ("production" in (value or ""))) and value is not None:
        metric.values.append({'name': 'production_volume', 'value': value, 'unit': None})
    if (metric_type == "aisc" or ("aisc" in (value or "").lower())) and value is not None:
        metric.values.append({'name': 'aisc', 'value': value, 'unit': None})
    return metric


# public API ----------------------------------------------------------------

@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def extract_with_retry(text: str, source_file: Optional[str] = None):
    """Wrapper around extract_markdown with retry logic to handle transient LLM issues."""
    return extract_markdown(text, source_file)


def extract_markdown(text: str, source_file: Optional[str] = None) -> ExtractionResult:
    """Run langextract over ``text`` and convert to our internal model.

    ``source_file`` is stored in the result for traceability when the
    orchestrator writes back to the database.
    """
    api_key = os.getenv("LANGEXTRACT_API_KEY")
    # the caller can override both the model and the api_key via env vars so
    # the pipeline is easier to experiment with locally.
    model_id = os.getenv("LANGEXTRACT_MODEL_ID", "gemini-2.5-flash")
    annotated = lx.extract(
        text,
        prompt_description=PROMPT_DESCRIPTION,
        examples=EXAMPLES,
        model_id=model_id,
        api_key=api_key,
        extraction_passes=2,    # Improves recall through multiple passes
        max_workers=20,         # Parallel processing for speed
        batch_length=20,
        max_char_buffer=1000,    # Smaller contexts for better accuracy
        
        # use_schema_constraints=False,
        # fence_output=True,  # Wrap in ```json
    )
    # always return a single document; the caller will run this for each file
    if isinstance(annotated, list):
        annotated = annotated[0]
    normalized = _normalize_doc(annotated)
    return _convert_to_result(normalized, text, source_file)


def _convert_to_result(
    doc: Dict[str, Any], raw_text: str, source_file: Optional[str]
) -> ExtractionResult:
    company = Company(name="")
    regions: Dict[str, Region] = {}
    assets: Dict[str, Asset] = {}
    # simple string to hold the reported period; the Report object will carry
    # both this and optional report_date information.
    period: Optional[str] = None
    report_date: Optional[str] = None

    for ex in doc.get("extractions", []):
        # handle both dict (from jsonl) and Extraction objects (from live API)
        if isinstance(ex, dict):
            cls = ex.get("extraction_class")
            attrs = ex.get("attributes", {}) or {}
            extraction_text = ex.get("extraction_text")
        else:
            # assume it's an Extraction object with attributes
            cls = getattr(ex, "extraction_class", None)
            attrs = getattr(ex, "attributes", {}) or {}
            extraction_text = getattr(ex, "extraction_text", None)
        # skip invalid extractions (transient issue with some LLMs)
        if extraction_text is None or not isinstance(extraction_text, (str, int, float)):
            continue
        # clean up the occasional string literal "null" coming out of the LLM
        for k, v in list(attrs.items()):
            if v == "null":
                attrs[k] = None

        if cls == "company":
            name = attrs.get("company_name")
            if name:
                company.name = name
            if attrs.get("headquarters"):
                company.location = attrs.get("headquarters")
            # tickers may come as a comma-separated string; normalise to a list
            if attrs.get("tickers"):
                raw = attrs.get("tickers")
                if isinstance(raw, str):
                    company.exchange_ticker_pairs = [t.strip() for t in raw.split(",") if t.strip()]
                elif isinstance(raw, list):
                    company.exchange_ticker_pairs = raw
            if attrs.get("report_period"):
                period = attrs.get("report_period")
            if attrs.get("report_date"):
                report_date = attrs.get("report_date")
        elif cls == "mine":
            name = attrs.get("asset_name")
            if not name:
                continue
            asset_obj = Asset(name=name, location=attrs.get("location"))
            assets[name] = asset_obj
            if attrs.get("type") == "region":
                reg = Region(name=name)
                regions[name] = reg
                company.regions.append(reg)
            else:
                # unknown grouping – we'll decide later where it belongs
                company.assets.append(asset_obj)
        elif cls and cls.endswith("_metric"):
            met = _make_metric(attrs, report_file=source_file)
            # assign parent based on available keys
            asset_name = attrs.get("asset_name")
            if cls.startswith("company") or not asset_name:
                company.metrics.append(met)
            else:
                if asset_name in assets:
                    assets[asset_name].metrics.append(met)
                    # if the asset lives beneath a region, make sure it's
                    # attached accordingly
                    if asset_name in regions:
                        regions[asset_name].assets.append(assets[asset_name])
                elif asset_name in regions:
                    # create a duplicate asset under the region so the metric
                    # has somewhere to live; this handles the case where the
                    # region itself has a metric rather than an explicit mine.
                    r = regions[asset_name]
                    a = Asset(name=asset_name)
                    a.metrics.append(met)
                    r.assets.append(a)
                    assets[asset_name] = a
                else:
                    # orphaned metric; hang it off the company for now
                    company.metrics.append(met)

    return ExtractionResult(
        report=Report(
            file_name=source_file or "",
            company=company,
            reported_for=period,
            report_date=report_date,
        ),
        raw_text=raw_text,
    )
