"""PDF text, claim extraction and verification with Gemini, web search with Tavily."""
import json
import os

import google.generativeai as genai
import pdfplumber
import streamlit as st
from dotenv import load_dotenv
from tavily import TavilyClient

from prompts import CLAIM_EXTRACTION_PROMPT, VERIFY_PROMPT

# ---- Settings ----
GEMINI_MODEL = "gemini-2.5-flash"
MAX_CLAIMS = 10
MAX_RESULTS = 3
SNIPPET_CHARS = 500
MAX_TEXT_CHARS = 15000

load_dotenv()


def get_secret(name):
    return os.getenv(name) or st.secrets[name]


genai.configure(api_key=get_secret("GEMINI_API_KEY"))
model = genai.GenerativeModel(GEMINI_MODEL)
tavily = TavilyClient(api_key=get_secret("TAVILY_API_KEY"))


def extract_text_from_pdf(uploaded_file):
    with pdfplumber.open(uploaded_file) as pdf:
        pages = [page.extract_text() for page in pdf.pages]
    return "".join(text + "\n" for text in pages if text)


def _parse_json(response):
    return json.loads(response.text.replace("```json", "").replace("```", "").strip())


def extract_claims(text):
    prompt = CLAIM_EXTRACTION_PROMPT.format(text=text[:MAX_TEXT_CHARS])
    try:
        return _parse_json(model.generate_content(prompt))
    except Exception:
        return []


def search_web(query):
    try:
        response = tavily.search(query=query, search_depth="basic", max_results=5)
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
        claims_and_evidence=json.dumps(claims_with_evidence, indent=2)
    )
    response = model.generate_content(prompt)
    try:
        return _parse_json(response)
    except Exception:
        return [
            {
                "claim": "Parsing Error",
                "verdict": "Unknown",
                "confidence": "0%",
                "correct_fact": "",
                "explanation": response.text,
                "sources_used": [],
            }
        ]
