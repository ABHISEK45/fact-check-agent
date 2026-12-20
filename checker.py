"""PDF text, claim extraction and verification with Gemini, web search with Tavily."""
import json
import os
from datetime import date
from typing import Literal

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
    client = TavilyClient(api_key=_require("TAVILY_API_KEY"))
    try:
        response = client.search(query=query, search_depth="basic", max_results=5)
    except Exception:
        return []
    return [
        {
            "title": str(r.get("title", "")),
            "snippet": str(r.get("content", "")),
            "url": str(r.get("url", "")),
        }
        for r in (response or {}).get("results", [])
    ]


def verify_all_claims(claims_with_evidence):
    prompt = VERIFY_PROMPT.format(
        today=date.today().isoformat(),
        claims_and_evidence=json.dumps(claims_with_evidence, indent=1),
    )
    return ask_gemini(prompt, Verdict)


def merge_results(claims, verdicts):
    """Pair each claim with the verdict that has the same id, never by position."""
    by_id = {v["id"]: v for v in verdicts}
    results = []
    for c in claims:
        v = by_id.get(c["id"]) or {
            "verdict": "Insufficient Evidence",
            "confidence": "Low",
            "correct_fact": "",
            "explanation": "Gemini returned no verdict for this claim.",
            "sources_used": [],
        }
        results.append({**v, "id": c["id"], "claim": c["claim"]})
    return results


def check_document(text):
    """Extract claims, search the web, verify. At most two Gemini calls."""
    claims, tokens = extract_claims(text)
    if not claims:
        return {"results": [], "evidence": [], "tokens": tokens}
    evidence = [
        {"id": c["id"], "claim": c["claim"], "evidence": search_web(c["search_query"])}
        for c in claims
    ]
    verdicts, verify_tokens = verify_all_claims(evidence)
    return {
        "results": merge_results(claims, verdicts),
        "evidence": evidence,
        "tokens": tokens + verify_tokens,
    }
