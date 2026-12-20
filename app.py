import pandas as pd
import streamlit as st

from checker import extract_claims, extract_text_from_pdf, search_web, verify_all_claims
from db import save_report

st.set_page_config(page_title="Fact Check Agent", layout="wide")
st.title("📄 Fact Check Agent")

uploaded_file = st.file_uploader("Upload PDF", type=["pdf"])

if uploaded_file:
    text = extract_text_from_pdf(uploaded_file)
    st.success("PDF Processed Successfully")
    with st.expander("View Extracted Text"):
        st.text_area("PDF Content", text, height=300)

    if st.button("Extract Claims & Verify Facts"):
        with st.spinner("Extracting claims..."):
            claims = extract_claims(text)
        claims = claims[:15]  # limit claims to control API usage
        st.subheader("Extracted Claims")
        st.json(claims)

        claims_with_evidence = []
        with st.spinner("Searching live web..."):
            for item in claims:
                query = item.get("search_query", item["claim"])
                claims_with_evidence.append(
                    {"claim": item["claim"], "search_query": query, "evidence": search_web(query)}
                )
        with st.expander("View Search Evidence"):
            st.json(claims_with_evidence)

        with st.spinner("Verifying claims..."):
            results = verify_all_claims(claims_with_evidence)

        st.subheader("Fact Check Results")
        df = pd.DataFrame(
            [
                {"Claim": r.get("claim"), "Verdict": r.get("verdict"), "Confidence": r.get("confidence")}
                for r in results
            ]
        )
        st.dataframe(df, width="stretch")

        for r in results:
            st.markdown("---")
            st.write(f"### {r.get('claim')}")
            st.write(f"**Verdict:** {r.get('verdict')}")
            st.write(f"**Confidence:** {r.get('confidence')}")
            st.write(f"**Correct Fact:** {r.get('correct_fact')}")
            st.write(f"**Explanation:** {r.get('explanation')}")
            if r.get("sources_used"):
                st.write("**Sources Used:**")
                for source in r["sources_used"]:
                    st.write(source)

        try:
            report_id = save_report(filename=uploaded_file.name, claims=claims, results=results)
            st.success(f"Report saved successfully to PostgreSQL. Report ID: {report_id}")
        except Exception as e:
            st.error(f"Could not save report to database: {e}")

        st.download_button(
            label="📥 Download Report",
            data=df.to_csv(index=False),
            file_name="fact_check_report.csv",
            mime="text/csv",
        )
