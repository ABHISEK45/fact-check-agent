"""PDF text, claim extraction and verification with Gemini, web search with Tavily."""
import json
import os
from datetime import date
from typing import Literal

import pandas as pd
import pdfplumber
import streamlit as st
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel
from tavily import TavilyClient

from prompts import CLAIM_EXTRACTION_PROMPT, VERIFY_PROMPT

# ---- Settings ----
GEMINI_MODEL = "gemini-3.5-flash-lite"
THINKING_LEVEL = "minimal"
MAX_CLAIMS = 10
MAX_RESULTS = 3
SNIPPET_CHARS = 500
MAX_TEXT_CHARS = 15000
CSV_COLUMNS = ["Claim", "Verdict", "Confidence", "Correct Fact", "Explanation", "Sources"]

load_dotenv()


class CheckError(Exception):
    """An error with a message that can be shown to the user as is."""


class ExtractedClaim(BaseModel):
    id: int
    claim: str
    search_query: str


class Verdict(BaseModel):
    id: int
    verdict: Literal["Verified", "Inaccurate", "False", "Insufficient Evidence"]
    confidence: Literal["High", "Medium", "Low"]
    correct_fact: str
    explanation: str
    sources_used: list[str]


def get_secret(name):
    value = os.getenv(name)
    if not value:
        try:
            value = st.secrets.get(name)
        except Exception:  # no secrets.toml at all
            value = None
    return value


def _require(name):
    value = get_secret(name)
    if not value:
        raise CheckError(f"{name} is missing. Add it to .env or the Streamlit secrets.")
    return value


def extract_text_from_pdf(uploaded_file):
    with pdfplumber.open(uploaded_file) as pdf:
        pages = [page.extract_text() for page in pdf.pages]
    return "".join(text + "\n" for text in pages if text)


def ask_gemini(prompt, schema):
    """One Gemini call with JSON output. Returns (parsed list of dicts, tokens used)."""
    client = genai.Client(api_key=_require("GEMINI_API_KEY"))
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=list[schema],
        thinking_config=types.ThinkingConfig(thinking_level=THINKING_LEVEL),
    )
    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL, contents=prompt, config=config
        )
    except errors.APIError as e:
        if e.code == 429:
            raise CheckError("Daily Gemini limit reached, try later.") from e
        raise CheckError(f"Gemini request failed: {e.message}") from e
    if response.parsed is None:
        raise CheckError("Gemini returned a reply that could not be read. Try again later.")
    usage = response.usage_metadata
    tokens = (usage.total_token_count or 0) if usage else 0
    return [item.model_dump() for item in response.parsed], tokens


def extract_claims(text):
    prompt = CLAIM_EXTRACTION_PROMPT.format(max_claims=MAX_CLAIMS, text=text[:MAX_TEXT_CHARS])
    claims, tokens = ask_gemini(prompt, ExtractedClaim)
    return claims[:MAX_CLAIMS], tokens


def search_web(query):
    """Top web results for a query, snippets trimmed. Returns None if the search failed."""
    client = TavilyClient(api_key=_require("TAVILY_API_KEY"))
    try:
        response = client.search(query=query, search_depth="basic", max_results=MAX_RESULTS)
    except Exception:
        return None
    return [
        {
            "title": str(r.get("title", "")),
            "snippet": str(r.get("content", ""))[:SNIPPET_CHARS],
            "url": str(r.get("url", "")),
        }
        for r in (response or {}).get("results", [])[:MAX_RESULTS]
    ]


def verify_all_claims(claims_with_evidence):
    prompt = VERIFY_PROMPT.format(
        today=date.today().isoformat(),
        claims_and_evidence=json.dumps(claims_with_evidence, indent=1),
    )
    return ask_gemini(prompt, Verdict)


def _no_verdict(explanation):
    return {"verdict": "Insufficient Evidence", "confidence": "Low", "correct_fact": "",
            "explanation": explanation, "sources_used": []}


def merge_results(claims, verdicts):
    """Pair each claim with the verdict that has the same id, never by position.

    Claims without evidence get "Insufficient Evidence" here, and only sources that
    were in the claim's own evidence are kept.
    """
    by_id = {v["id"]: v for v in verdicts}
    results = []
    for c in claims:
        if c.get("search_failed"):
            v = _no_verdict("The web search failed for this claim.")
        elif not c["evidence"]:
            v = _no_verdict("No web search results were found for this claim.")
        else:
            v = by_id.get(c["id"]) or _no_verdict("Gemini returned no verdict for this claim.")
        urls = {e["url"] for e in c["evidence"]}
        results.append({
            "id": c["id"],
            "claim": c["claim"],
            "verdict": v["verdict"],
            "confidence": v["confidence"],
            "correct_fact": v["correct_fact"],
            "explanation": v["explanation"],
            "sources": [u for u in dict.fromkeys(v["sources_used"]) if u in urls],
        })
    return results


def check_document(text):
    """Extract claims, search the web, verify. At most two Gemini calls."""
    _require("GEMINI_API_KEY")
    _require("TAVILY_API_KEY")
    claims, tokens = extract_claims(text)
    for c in claims:
        evidence = search_web(c["search_query"])
        c["search_failed"] = evidence is None
        c["evidence"] = evidence or []
    to_verify = [
        {"id": c["id"], "claim": c["claim"], "evidence": c["evidence"]} for c in claims if c["evidence"]
    ]
    verdicts = []
    if to_verify:
        verdicts, verify_tokens = verify_all_claims(to_verify)
        tokens += verify_tokens
    return {"results": merge_results(claims, verdicts), "claims": claims, "tokens": tokens}


def results_to_csv(results):
    rows = [
        {
            "Claim": r["claim"],
            "Verdict": r["verdict"],
            "Confidence": r["confidence"],
            "Correct Fact": r["correct_fact"],
            "Explanation": r["explanation"],
            "Sources": "\n".join(r["sources"]),
        }
        for r in results
    ]
    return pd.DataFrame(rows, columns=CSV_COLUMNS).to_csv(index=False)
