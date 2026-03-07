# AI Data Engineer - Take-Home Challenge

**Read [CHALLENGE.md](./CHALLENGE.md) for the full brief.**

## Local setup

I have used [uv](https://docs.astral.sh/uv/getting-started/installation/) for the environment setup. You will have a smooth sailing if you use it as well.


1. Create a Python 3.12+ virtual environment and activate it.
    ```bash
    uv venv .venv
    source .venv/bin/python
    ```
2. Install dependencies:
   ```bash
   uv sync
   ```
3. Populate keys in your environment (see below).

## Running the pipeline

The repository includes a simple orchestrator at `pipeline/main.py`.

```bash
export LANGEXTRACT_API_KEY="<your langextract key(can be same as OpenAI key)>"  # or configure via .env
export OPENAI_API_KEY="<your OpenAI key>"
export MARKDOWN_DIRECTORY="data"
export LANGEXTRACT_MODEL_ID="gpt-5.4-2026-03-05"
```
4. Run the main file
```bash
uv run main.py
```

By default the script processes every `.md` file under the `data/`
directory; 

### What it does

* reads markdown reports
* uses `langextract` to pull out company info, region and asset metrics
* removes duplicates and normalises the structure
* calls OpenAI to score the result against the extraction prompt
* persists everything into an SQLite database (`pulse.db`)


## Schema

The database schema is defined in `pipeline/db.py` and includes tables for
companies (which store metadata such as location, CEO and list
of exchange/ticker pairs), reports (each row corresponds to a single source
markdown file and records the reported period), regions, assets, metrics and
evaluation results.  Metrics link back to their originating report via a
`report_id` foreign key, so you can trace every value to the file it was
extracted from.

## Caveats

* Some reports list assets or mines under a geographical region but provide no
  metrics at the asset level; only the region totals are given.  In those cases
  the extractor will still record the asset names (with empty metric lists)
  and assign any available figures to the containing region.  Cleaning and
  evaluation steps are robust to missing asset‑level data.

## Notes

The evaluation step is very cheap due to lack of time – it sends a JSON blob and asks the
LLM for a score. You can inspect `pipeline/evaluator.py` for the exact prompt.

Keys are **never** committed to source control; the code reads them from
`OPENAI_API_KEY` and `LANGEXTRACT_API_KEY`.  A `.env` file with `python-dotenv`

