"""Orchestration script for the extraction + evaluation pipeline.

Usage::

    python -m pipeline.main

The script looks for ``data/*.md`` by default; the directory can be changed
with the ``MARKDOWN_DIRECTORY`` environment variable.  Each report is run
through the extractor, cleaned, scored and finally the results are written
to the SQLite database.
"""
from __future__ import annotations
import os
from pathlib import Path
from typing import Generator
import json
import logging
from pipeline.cleaner import clean_company
from pipeline.db import init_db, store_result
from pipeline.evaluator import evaluate
from pipeline.extractor import extract_with_retry, PROMPT_DESCRIPTION

# logging.basicConfig(level=logging.INFO)

MARKDOWN_DIRECTORY = os.getenv("MARKDOWN_DIRECTORY", "data")


def get_markdown_files(directory: str) -> Generator[Path, None, None]:
    for root, _, files in os.walk(directory):
        for f in files:
            if f.lower().endswith(".md"):
                yield Path(root) / f


def main():
    init_db()  # ensure the database exists
    for md_path in get_markdown_files(MARKDOWN_DIRECTORY):
        text = md_path.read_text(encoding="utf-8")
        print(f"processing {md_path}")
        extraction = extract_with_retry(text, source_file=str(md_path))
        extraction.report.company = clean_company(extraction.report.company)
        # send a brief payload to the evaluator; avoid passing the raw text to
        # keep tokens low.
        score = evaluate(
            extracted=extraction.report.company.model_dump(),
            prompt_description=PROMPT_DESCRIPTION,
        )
        store_result(extraction, score)
        print(f"  --> company={extraction.report.company.name}, score={json.dumps(score, indent=2)}")


if __name__ == "__main__":
    main()
