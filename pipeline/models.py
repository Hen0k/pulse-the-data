from __future__ import annotations
from typing import List, Optional, Literal, Dict
from pydantic import BaseModel, Field


class Metric(BaseModel):
    commodity: Optional[str] = None
    period: Optional[str] = None  # e.g. Q1 2023, FY2022
    period_type: Optional[Literal["actuals", "guidance", "projection", "unknown", "unspecified"]]
    values: List[Dict[str, Optional[str]]] = Field(default_factory=list)  # e.g., [{'name': 'production_volume', 'value': '1,209koz'}, {'name': 'aisc', 'value': '~1,435/oz'}]
    # pointer back to the originating report.  extractor populates this with the
    # ``source_file`` argument so analysis code can easily join metrics to
    # their parent report even when the hierarchy is flattened.
    report_file: Optional[str] = None


class Asset(BaseModel):
    name: str
    location: Optional[str] = None
    metrics: List[Metric] = Field(default_factory=list)


class Region(BaseModel):
    name: str
    assets: List[Asset] = Field(default_factory=list)


# the previous design separated out a ReportPeriod object, but this
# extra indirection made it harder to keep track of the file the data came
# from.  we now fold the period fields directly into the report and give
# metrics a back‑pointer to the report (via the file name in the python
# model and via a foreign key in the database).

class Report(BaseModel):
    # retaining the original file name allows us to trace every extraction back
    # to a source document.  the company name is already reachable via
    # ``self.company.name`` but we keep file_name here because the DB schema
    # will use it as the natural uniqueness key for reports.
    file_name: str
    company: Company
    reported_for: Optional[str] = None  # e.g. "Q1 2023", "FY2022"
    report_date: Optional[str] = None  # month/year of publication


class Company(BaseModel):
    name: str
    location: Optional[str] = None
    ceo: Optional[str] = None
    # Optional list of exchange/ticker pairs where the company is traded
    exchange_ticker_pairs: List[str] = Field(default_factory=list)
    regions: List[Region] = Field(default_factory=list)
    assets: List[Asset] = Field(default_factory=list)  # in case no regions
    metrics: List[Metric] = Field(default_factory=list)  # company-level


class ExtractionResult(BaseModel):
    report: Report
    raw_text: Optional[str] = None


# pydantic v2 requires models to be rebuilt if they reference each other or
# if typing objects like ``Dict`` were added after class creation.  calling
# ``model_rebuild`` ensures all forward references are resolved and prevents
# runtime errors when instantiating instances.
# rebuild models in case of forward references; ReportPeriod has been
# removed so we only include the remaining types.
for _cls in (Metric, Asset, Region, Report, Company, ExtractionResult):
    _cls.model_rebuild()
