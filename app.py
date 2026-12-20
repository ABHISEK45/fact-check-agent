import pandas as pd
import streamlit as st

from checker import (
    GEMINI_MODEL,
    MAX_TEXT_CHARS,
    CheckError,
    check_document,
    extract_text_from_pdf,
    results_to_csv,
)
from db import save_report

st.set_page_config(page_title="Fact Check Agent", layout="wide")


@st.cache_data(show_spinner=False, max_entries=20)
def cached_check(text):
    """Same PDF text, same result: never spend Gemini tokens twice on it."""
    return check_document(text)


def show_results(results, file_name, key):
    st.dataframe(
        pd.DataFrame(results)[["claim", "verdict", "confidence"]], width="stretch", hide_index=True
    )
    st.download_button(
        "📥 Download CSV", results_to_csv(results), file_name=file_name, mime="text/csv", key=key
    )
    for r in results:
        with st.expander(f"{r['verdict']} · {r['claim']}"):
            st.write(f"**Confidence:** {r['confidence']}")
            if r["correct_fact"]:
                st.write(f"**Correct fact:** {r['correct_fact']}")
            st.write(f"**Explanation:** {r['explanation']}")
            for url in r["sources"]:
                st.write(f"- {url}")


st.title("📄 Fact Check Agent")
uploaded_file = st.file_uploader("Upload PDF", type=["pdf"])
if not uploaded_file:
    st.stop()

try:
    text = extract_text_from_pdf(uploaded_file)
except Exception:
    st.error("Could not read this file as a PDF.")
    st.stop()
if not text.strip():
    st.error("No text found in this PDF. Scanned PDFs (images only) are not supported.")
    st.stop()
if len(text) > MAX_TEXT_CHARS:
    st.warning(
        f"This PDF has {len(text):,} characters. Only the first {MAX_TEXT_CHARS:,} are checked."
    )
with st.expander("View Extracted Text"):
    st.text_area("PDF Content", text, height=300)

if st.button("Extract Claims & Verify Facts", type="primary"):
    try:
        with st.spinner("Extracting claims, searching the web and verifying..."):
            run = cached_check(text)
    except CheckError as e:
        st.error(str(e))
        st.stop()
    st.session_state.run = {"text": text, "file": uploaded_file.name, **run}
    if run["results"]:
        try:
            report_id = save_report(filename=uploaded_file.name, claims=run["results"], results=run["results"])
            st.success(f"Report saved. Report ID: {report_id}")
        except Exception as e:
            st.error(f"Could not save report to database: {e}")

run = st.session_state.get("run")
if run and run["text"] == text:
    st.caption(f"Model: {GEMINI_MODEL} · Gemini tokens used: {run['tokens']:,}")
    if any(c["search_failed"] for c in run["claims"]):
        st.warning("The web search failed for some claims; they are marked Insufficient Evidence.")
    if not run["results"]:
        st.info("No checkable claims were found in this PDF.")
        st.stop()
    st.subheader("Fact Check Results")
    show_results(run["results"], "fact_check_report.csv", key="download_current")
    with st.expander("View Search Evidence"):
        st.json(run["claims"])
