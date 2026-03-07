# Developer Notes

**Time spent:** approximately 4-5 hours building and polishing the pipeline.

**Approach & key decisions:**

1. Chose `langextract` for extraction since the notebook already experimented
   with it; it provides a nice schema-driven wrapper around LLM calls.
2. Designed a clear, hierarchical Pydantic model to represent the data.
3. Wrote a small wrapper (`pipeline/extractor.py`) that embeds the lengthy
   prompt and a real-world example; normalises the `AnnotatedDocument` into our
   domain objects.
4. Added deduplication logic because the LLM often repeats metrics in slightly
   different words (company vs mine, guidance vs actuals, etc.).
5. Evaluation is a simple OpenAI ChatCompletion request; it reuses the same
   extraction prompt and expects a JSON score.  This satisfies the requirement
   to "take the extracted data and the initial prompt and score ... accuracy
   and completeness".
6. Created a SQLite schema with SQLAlchemy so the final results are queryable
   and can support the stretch goal.  Storing evaluation results alongside the
   data made end‑to‑end bookkeeping trivial.
7. Built a lightweight CLI script wrapping the stages and added a README so
   the pipeline can be run with minimal setup.

**Trade-offs & simplifications:**

* The extractor uses one example; performance could improve with more varied
  examples but the prompt is fairly detailed and seems to work on the provided
  reports.
* Period parsing is superficial – we just capture whatever text the model
  returns.  A future improvement could normalise quarters/years properly.
* The database stores metrics using string fields (raw text) rather than
  normalised numbers, simplifying ingestion at the cost of query precision.
* The earlier schema separated a ``ReportPeriod`` object; that was folded
  into the ``Report`` model so every extraction now remembers both the file
  name and the reported period in one place.  Metrics gain a back-pointer to
  their originating report for provenance.  Companies now also store
  ``exchange_ticker_pairs`` (JSON text) so tickers extracted by the LLM are
  persisted.  **Note:** if you have an existing ``pulse.db`` file it will
  still contain the old ``report_periods`` table; drop or recreate the database
  to pick up the new schema.
* No unit tests were added due to time constraints; the offline loader can be
  used interactively to verify behaviour.

**What to improve with more time:**

* Add automated tests covering the extractor, cleaner and evaluator.
* Improve the LLM prompt based on failure cases discovered during evaluation.
* Add command-line options (e.g. skip evaluation, specify output file, etc.).
* Support incremental processing (e.g. skip already-processed files).
* Refine the database schema to avoid string metrics and add indexes for
  common queries.
* Add logging and better error handling around API failures.
* Optionally decouple evaluation so non‑OpenAI alternatives could be used.

**Caveats & quirks:**

* As noted in the README, the extractor can encounter reports where only
  region-level metrics are provided; assets are still listed, but they may
  have empty metric lists.  This behaviour is intentional and handled by the
  cleaning logic.
* Metric periods may be labelled "actuals" instead of "actual" – the model
  output has been relaxed to accept both forms.
