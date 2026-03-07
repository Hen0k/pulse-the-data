"""Utilities for post-extraction cleaning and deduplication."""
from __future__ import annotations
from typing import Set, Tuple

from .models import Company, Asset, Region, Metric


def dedupe_metrics(metrics: list[Metric]) -> list[Metric]:
    seen: Set[Tuple] = set()
    out: list[Metric] = []
    for m in metrics:
        values_key = frozenset((val['name'], val['value'], val['unit']) for val in m.values)
        key = (
            m.commodity,
            m.period,
            m.period_type,
            values_key,
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(m)
    return out


def clean_company(company: Company) -> Company:
    """Remove duplicates and normalise optional lists in the company object."""
    company.metrics = dedupe_metrics(company.metrics)
    # remove duplicate tickers that may come from messy extractions
    if company.exchange_ticker_pairs:
        # preserve order
        seen = set()
        cleaned = []
        for t in company.exchange_ticker_pairs:
            if t not in seen:
                seen.add(t)
                cleaned.append(t)
        company.exchange_ticker_pairs = cleaned
    # dedupe assets under company directly
    unique_assets: dict[str, Asset] = {}
    for asset in company.assets:
        if asset.name in unique_assets:
            # merge metrics
            existing = unique_assets[asset.name]
            existing.metrics.extend(asset.metrics)
            existing.metrics = dedupe_metrics(existing.metrics)
        else:
            asset.metrics = dedupe_metrics(asset.metrics)
            unique_assets[asset.name] = asset
    company.assets = list(unique_assets.values())

    # iterate regions
    for region in company.regions:
        unique: dict[str, Asset] = {}
        for asset in region.assets:
            if asset.name in unique:
                existing = unique[asset.name]
                existing.metrics.extend(asset.metrics)
                existing.metrics = dedupe_metrics(existing.metrics)
            else:
                asset.metrics = dedupe_metrics(asset.metrics)
                unique[asset.name] = asset
        region.assets = list(unique.values())
    return company
