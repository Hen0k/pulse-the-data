"""Helpers for working with previously-serialized langextract JSON.

This is not strictly required by the pipeline but makes it easier to experiment
without hitting the API every time.  The ``load`` function is intentionally
simple: it reads a single ``.jsonl`` document and passes it through the same
normaliser used by :attr:`extract_markdown`.
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict

from .extractor import _normalize_doc, _convert_to_result


def load_jsonl(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        line = f.readline()
    return json.loads(line)


def load_extraction(path: str):
    doc = load_jsonl(path)
    normalized = _normalize_doc(doc)
    # the offline loader doesn't know the original markdown text, so pass
    # ``None``.
    return _convert_to_result(normalized, raw_text=None, source_file=path)
