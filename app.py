import pandas as pd
import streamlit as st

import db
from checker import (
    GEMINI_MODEL,
    MAX_TEXT_CHARS,
    CheckError,
    check_document,
    extract_text_from_pdf,
    get_secret,
    results_to_csv,
)

st.set_page_config(page_title="Fact Check Agent", layout="wide")


@st.cache_data(show_spinner=False, max_entries=20)
def cached_check(text):
    """Same PDF text, same result: never spend Gemini tokens twice on it."""
    return check_document(text)


@st.cache_resource
def get_db():
    """(engine, None) when history is on; (None, reason) when it is off."""
    url = get_secret("DATABASE_URL")
    if not url:
        return None, "DATABASE_URL is not set"
    try:
        return db.connect(url), None
    except Exception as e:
        return None, f"could not connect to the database ({type(e).__name__})"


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


def check_page(engine):
    uploaded_file = st.file_uploader("Upload PDF", type=["pdf"])
    if not uploaded_file:
        return
    try:
        text = extract_text_from_pdf(uploaded_file)
    except Exception:
        st.error("Could not read this file as a PDF.")
        return
    if not text.strip():
        st.error("No text found in this PDF. Scanned PDFs (images only) are not supported.")
        return
    if len(text) > MAX_TEXT_CHARS:
        st.warning(
            f"This PDF has {len(text):,} characters. Only the first {MAX_TEXT_CHARS:,} are checked."
        )
    with st.expander("View Extracted Text"):
        st.text_area("PDF Content", text, height=300)

    run = st.session_state.get("run")
    if run and run["text"] != text:
        run = None
    if st.button("Extract Claims & Verify Facts", type="primary") and not run:
        try:
            with st.spinner("Extracting claims, searching the web and verifying..."):
                run = {"text": text, **cached_check(text)}
        except CheckError as e:
            st.error(str(e))
            return
        if engine and run["results"]:
            try:
                run["report_id"] = db.save_report(
                    engine, uploaded_file.name, GEMINI_MODEL, run["results"]
                )
            except Exception as e:
                st.error(f"Could not save the report ({type(e).__name__}).")
        st.session_state.run = run
    if not run:
        return

    st.caption(f"Model: {GEMINI_MODEL} · Gemini tokens used: {run['tokens']:,}")
    if run.get("report_id"):
        st.caption(f"Saved to history as report #{run['report_id']}.")
    if any(c["search_failed"] for c in run["claims"]):
        st.warning("The web search failed for some claims; they are marked Insufficient Evidence.")
    if not run["results"]:
        st.info("No checkable claims were found in this PDF.")
        return
    st.subheader("Fact Check Results")
    show_results(run["results"], "fact_check_report.csv", key="download_current")
    with st.expander("View Search Evidence"):
        st.json(run["claims"])


def history_page(engine):
    reports = db.list_reports(engine)
    if not reports:
        st.info("No saved reports yet.")
        return
    labels = {
        r["id"]: f"#{r['id']} · {r['filename']} · {r['created_at']:%Y-%m-%d %H:%M} · {r['model']}"
        for r in reports
    }
    report_id = st.selectbox("Recent reports", list(labels), format_func=labels.get)
    show_results(db.load_results(engine, report_id), f"report_{report_id}.csv", key="download_past")


st.title("📄 Fact Check Agent")
engine, db_off_reason = get_db()
check_tab, history_tab = st.tabs(["Check a PDF", "Past reports"])
with check_tab:
    if not engine:
        st.caption(f"History is off: {db_off_reason}. Results are not saved.")
    check_page(engine)
with history_tab:
    if engine:
        history_page(engine)
    else:
        st.info(f"History is off: {db_off_reason}.")
