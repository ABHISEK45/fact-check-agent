CLAIM_EXTRACTION_PROMPT = """You are a fact extraction system.

Extract at most {max_claims} factual claims from the text that can be checked on the web:
statistics, dates, percentages, financial figures, rankings and technical facts.
Prefer the most important and specific claims.

For each claim give a numeric id starting at 1, the claim as a short standalone
sentence, and a short web search query that would help verify it.

TEXT:
{text}
"""

VERIFY_PROMPT = """You are a fact-checking system. Today's date is {today}.

Verify each claim using ONLY the web evidence given with it. Return one verdict per
claim with the same id as the claim.

Verdicts:
- Verified: the evidence supports the claim.
- Inaccurate: the claim is partly correct or outdated as of today.
- False: the evidence contradicts the claim.
- Insufficient Evidence: the evidence is missing or too weak to decide.

Confidence is High, Medium or Low. correct_fact states the accurate fact (empty if
the claim is Verified or the evidence does not say). sources_used lists only URLs
from that claim's evidence.

CLAIMS AND EVIDENCE:
{claims_and_evidence}
"""
