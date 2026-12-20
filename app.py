import pandas as pd
import streamlit as st

from checker import GEMINI_MODEL, MAX_TEXT_CHARS, CheckError, check_document, extract_text_from_pdf
from db import save_report

st.set_page_config(page_title="Fact Check Agent", layout="wide")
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

if st.button("Extract Claims & Verify Facts"):
    try:
        with st.spinner("Extracting claims, searching the web and verifying..."):
            run = check_document(text)
    except CheckError as e:
        st.error(str(e))
        st.stop()

    results = run["results"]
    st.caption(f"Model: {GEMINI_MODEL} · Gemini tokens used: {run['tokens']:,}")
    if not results:
        st.info("No checkable claims were found in this PDF.")
        st.stop()

    with st.expander("View Search Evidence"):
        st.json(run["evidence"])

    st.subheader("Fact Check Results")
    df = pd.DataFrame(
        [{"Claim": r["claim"], "Verdict": r["verdict"], "Confidence": r["confidence"]} for r in results]
    )
    st.dataframe(df, width="stretch")

    for r in results:
        st.markdown("---")
        st.write(f"### {r['claim']}")
        st.write(f"**Verdict:** {r['verdict']}")
        st.write(f"**Confidence:** {r['confidence']}")
        st.write(f"**Correct Fact:** {r['correct_fact']}")
        st.write(f"**Explanation:** {r['explanation']}")
        if r["sources_used"]:
            st.write("**Sources Used:**")
            for source in r["sources_used"]:
                st.write(source)

    try:
        report_id = save_report(filename=uploaded_file.name, claims=results, results=results)
        st.success(f"Report saved. Report ID: {report_id}")
    except Exception as e:
        st.error(f"Could not save report to database: {e}")

    st.download_button(
        label="📥 Download Report",
        data=df.to_csv(index=False),
        file_name="fact_check_report.csv",
        mime="text/csv",
    )
