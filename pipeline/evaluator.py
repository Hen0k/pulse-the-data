"""Evaluate extracted data using an LLM (OpenAI) and return a score.

The evaluator takes the *original prompt* and the structured output produced by
``extractor``; it then asks an LLM to rate the result on accuracy and
completeness.  The API is intentionally simple – we only expect the LLM to
return a tiny JSON blob with two numeric fields and a list of issues.
"""
from __future__ import annotations
import json
import os
import textwrap
import textwrap
from typing import Any, Dict
from dotenv import load_dotenv

from openai import OpenAI

load_dotenv()

def evaluate(
    extracted: Any, prompt_description: str, model: str = "gpt-4o-mini",
) -> Dict[str, Any]:
    """Send the data to OpenAI and parse the response.

    ``extracted`` may be a Pydantic model or a plain dictionary; we simply
    serialize it to JSON so the model can reason about it.  ``prompt_description``
    should be the same text used to drive the extraction, as the scoring model
    will need the instructions to decide whether anything is missing.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set -- cannot evaluate")
    client = OpenAI(api_key=api_key)

    payload = {
        "instructions": prompt_description,
        "extracted": extracted if isinstance(extracted, str) else json.dumps(extracted, default=str),
    }
    system = (
        "You are a quality-assurance assistant.  Given a set of extraction"
        " instructions and the data that was produced by an automated pipeline,"
        " your job is to give the output an accuracy and completeness score (0-100)"
        " and call out any clear mistakes or omissions.  Respond with a JSON"
        " object containing the keys ``accuracy``, ``completeness`` and ``issues``."
    )

    response = client.chat.completions.create(model=model,
    messages=[
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(payload, indent=2)},
    ],
    temperature=0)
    text = response.choices[0].message.content.strip()
    text = textwrap.dedent(text)  # remove common leading whitespace
    text = text.replace("```json", "")  # remove ```json if present
    text = text.replace("```", "")  # remove trailing ``` if present
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # if the model didn’t follow instructions we at least return raw text so
        # the caller can log it and figure out what went wrong.
        return {"raw": text}
