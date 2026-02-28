# Senior AI Data Engineer - Take-Home Challenge

**Time Expectation:** 4-6 hours
**Submission Window:** 72 hours from receipt

---

## The Scenario

You're at Pulse Intelligence, a platform helping mining investors track assets and market data.

The CEO walks over:

> "We've been manually pulling production numbers from mining financial reports into spreadsheets. It takes hours per report and we keep getting inconsistencies. We need **production volumes** and **all-in sustaining costs (AISC)** — at both company-level and mine/asset-level, for all reported periods. Include guidance and projections where available. Can you build a pipeline that extracts this data automatically? We need it to be reliable enough that an analyst can trust the output without cross-checking every number."

---

## Your Task

Build a data extraction pipeline that:

1. **Reads** markdown financial reports from the `data/` directory
2. **Extracts** production volumes and AISC using an LLM (OpenAI API)
3. **Validates** the extracted data against quality rules you define
4. **Outputs** structured JSON for each report

The three reports aren't uniform — read them carefully.

Run the pipeline with: `python pipeline/main.py`

---

## Evaluation

| Area | Weight |
|------|--------|
| **Accuracy** | 30% |
| **Validation** | 25% |
| **Data modeling** | 20% |
| **Code quality** | 15% |
| **NOTES.md** | 10% |

---

## Stretch Goal

If you have time: store results in a **SQLite database** with a schema you design.

---

## Submission

Use the "Use this template" button to create your own repo, then push your work there. Share access with @stephendegoede when you're done.

**Include:**

1. **NOTES.md** with:
   - Actual time spent
   - Your approach and key decisions
   - Trade-offs you made
   - What you'd improve with more time

2. **Clear local setup instructions** in your README

---

## API Key

An OpenAI API key will be provided separately. Do not commit it to your repo — use an environment variable.

---

## Questions?

Please email us if you have any questions.
