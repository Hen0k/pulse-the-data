"""Simple SQLite storage for the extracted hierarchy.

We use SQLAlchemy to make schema evolution and querying easier; the database is
stored in the workspace as ``pulse.db`` by default.  The schema mirrors the
Python models but stores metrics as individual rows so we can query them
efficiently.
"""
from __future__ import annotations
import datetime
import json
import os
from typing import Optional

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, sessionmaker

from .models import Company, Region, Asset, Metric, Report, ExtractionResult

Base = declarative_base()


# previously we tracked report periods in a separate table.  the new
# schema collapses that into a reports table which also records the source
# filename and links directly to the company.  every metric row gets a
# ``report_id`` foreign key so we can trace it back to the originating
# document.
class ReportRow(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    file_name = Column(String, unique=True)
    reported_for = Column(String, nullable=True)
    report_date = Column(String, nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    created = Column(DateTime, default=datetime.datetime.utcnow)

    company = relationship("CompanyRow", back_populates="reports")
    metrics = relationship("MetricRow", back_populates="report")
    evaluations = relationship("EvaluationRow", back_populates="report")


class CompanyRow(Base):
    __tablename__ = "companies"
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True)
    location = Column(String, nullable=True)
    ceo = Column(String, nullable=True)
    # store tickers as a JSON-encoded text blob; sqlite doesn't have a native
    # array type and we rarely query by ticker so this simple approach is fine.
    exchange_ticker_pairs = Column(Text, nullable=True)
    # companies no longer directly reference a period; relations live on the
    # report row instead.  company metadata (location, ceo, etc.) remain here.
    created = Column(DateTime, default=datetime.datetime.utcnow)
    reports = relationship("ReportRow", back_populates="company")
    regions = relationship("RegionRow", back_populates="company")
    assets = relationship("AssetRow", back_populates="company")
    metrics = relationship("MetricRow", back_populates="company")


class RegionRow(Base):
    __tablename__ = "regions"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"))
    name = Column(String)

    company = relationship("CompanyRow", back_populates="regions")
    assets = relationship("AssetRow", back_populates="region")


class AssetRow(Base):
    __tablename__ = "assets"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"))
    region_id = Column(Integer, ForeignKey("regions.id"), nullable=True)
    name = Column(String)
    location = Column(String, nullable=True)
    type = Column(String, nullable=True)

    company = relationship("CompanyRow", back_populates="assets")
    region = relationship("RegionRow", back_populates="assets")
    metrics = relationship("MetricRow", back_populates="asset")


class MetricRow(Base):
    __tablename__ = "metrics"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    region_id = Column(Integer, ForeignKey("regions.id"), nullable=True)
    asset_id = Column(Integer, ForeignKey("assets.id"), nullable=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=True)

    commodity = Column(String, nullable=True)
    name = Column(String)  # e.g., 'production_volume', 'aisc'
    value = Column(String, nullable=True)
    period = Column(String, nullable=True)
    period_type = Column(String, nullable=True)

    report = relationship("ReportRow", back_populates="metrics")
    company = relationship("CompanyRow", back_populates="metrics")
    asset = relationship("AssetRow", back_populates="metrics")


class EvaluationRow(Base):
    __tablename__ = "evaluations"
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=True)
    accuracy = Column(Integer)
    completeness = Column(Integer)
    issues = Column(Text)
    raw = Column(Text, nullable=True)
    created = Column(DateTime, default=datetime.datetime.utcnow)

    # back-reference to reports so we can join evaluations to their source
    report = relationship("ReportRow", back_populates="evaluations")


_db_session = None


def init_db(path: Optional[str] = None):
    global _db_session
    if _db_session is not None:
        return _db_session

    if path is None:
        path = os.getenv("PULSE_DB", "pulse.db")
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    _db_session = sessionmaker(bind=engine)()
    return _db_session


def store_result(result: ExtractionResult, score: Optional[dict] = None):
    """Insert the extraction and optional evaluation into the database."""
    session = init_db()
    comp = result.report.company
    period = result.report.reported_for
    report_date = result.report.report_date
    file_name = result.report.file_name
    # find or create company row
    company_row = session.query(CompanyRow).filter_by(name=comp.name).first()
    if not company_row:
        company_row = CompanyRow(name=comp.name)

    company_row.location = comp.location
    # record ticker list if available; store as JSON string
    if comp.exchange_ticker_pairs:
        company_row.exchange_ticker_pairs = json.dumps(comp.exchange_ticker_pairs)

    # create a report row ; uniqueness is enforced by file name so we avoid
    # reprocessing the same document twice.
    report_row = None
    if file_name:
        report_row = session.query(ReportRow).filter_by(file_name=file_name).first()
    if not report_row:
        report_row = ReportRow(
            file_name=file_name,
            reported_for=period,
            report_date=report_date,
            company=company_row,
        )
        session.add(report_row)
        session.flush()

    session.add(company_row)
    session.commit()

    # regions & assets
    region_map = {}
    for r in comp.regions:
        row = RegionRow(company_id=company_row.id, name=r.name)
        session.add(row)
        session.flush()
        region_map[r.name] = row
        for a in r.assets:
            arow = AssetRow(
                company_id=company_row.id,
                region_id=row.id,
                name=a.name,
                location=a.location,
            )
            session.add(arow)
            session.flush()
            for m in a.metrics:
                for val in m.values:
                    mrow = MetricRow(
                        company_id=company_row.id,
                        region_id=row.id,
                        asset_id=arow.id,
                        report_id=report_row.id if report_row else None,
                        commodity=m.commodity,
                        name=val['name'],
                        value=val['value'],
                        period=m.period,
                        period_type=m.period_type,
                    )
                    session.add(mrow)
    # standalone assets
    for a in comp.assets:
        arow = AssetRow(
            company_id=company_row.id,
            name=a.name,
            location=a.location,
        )
        session.add(arow)
        session.flush()
        for m in a.metrics:
            for val in m.values:
                mrow = MetricRow(
                    company_id=company_row.id,
                    asset_id=arow.id,
                    report_id=report_row.id if report_row else None,
                    commodity=m.commodity,
                    name=val['name'],
                    value=val['value'],
                    period=m.period,
                    period_type=m.period_type,
                )
                session.add(mrow)
    # company metrics
    for m in comp.metrics:
        for val in m.values:
            mrow = MetricRow(
                company_id=company_row.id,
                report_id=report_row.id if report_row else None,
                commodity=m.commodity,
                name=val['name'],
                value=val['value'],
                period=m.period,
                period_type=m.period_type,
            )
            session.add(mrow)

    # evaluation
    if score is not None:
        erec = EvaluationRow(
            company_id=company_row.id,
            report_id=report_row.id if report_row else None,
            accuracy=score.get("accuracy") or 0,
            completeness=score.get("completeness") or 0,
            issues=json.dumps(score.get("issues", [])),
            raw=json.dumps(score) if score else None,
        )
        session.add(erec)

    session.commit()
    return company_row.id
