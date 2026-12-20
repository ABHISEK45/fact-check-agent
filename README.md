# 📄 Fact Check Agent

[![tests](https://github.com/ABHISEK45/fact-check-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/ABHISEK45/fact-check-agent/actions/workflows/tests.yml)

Upload a PDF and get every checkable claim in it marked Verified, Inaccurate, False or Insufficient Evidence, with the web sources behind each verdict.

**Live demo:** https://fact-check-agent-bxovdkxjivhixq7f7tfcim.streamlit.app (Streamlit Community Cloud, history stored in Neon Postgres)

![Results of checking a sample PDF](docs/screenshot-results.png)
![One expandable row per claim, with the CSV download](docs/screenshot-details.png)

**Tested:** on 20 December 2026 the app was run locally on a short sample PDF against the real Gemini and Tavily APIs and a Neon Postgres database. It checked 5 claims (4 Verified, 1 False), the run used 4,826 Gemini tokens, and the report was saved to Neon as report #1. The screenshots above are from that run.

## How it works

```text
PDF ──► text (pdfplumber, first 15,000 characters)
    ──► Gemini call 1: extract up to 10 claims, each with an id and a search query
    ──► Tavily: 3 web results per claim, snippets cut to 500 characters
    ──► Gemini call 2: verify all claims with evidence at once, verdicts returned by id
    ──► results table + CSV download, saved to Postgres, browsable under "Past reports"
```

- **Two Gemini calls per PDF**, never more: no per-claim calls and no retries. Both calls use JSON mode with a response schema and the model's lowest thinking level.
- Verdicts are matched to claims by **id**, never by position.
- Claims with no search results are marked Insufficient Evidence in code and are **not sent to Gemini**.
- Only sources whose URL was in that claim's own search results are kept.
- Results are cached per PDF text, so downloading the CSV or clicking around never re-runs Gemini.
- The caption under each run shows the model and the Gemini tokens it used.

| File | What it does |
| --- | --- |
| `app.py` | Streamlit UI: upload, results, CSV, Past reports tab |
| `checker.py` | Settings, PDF text, Gemini calls, Tavily search, result matching |
| `prompts.py` | The two prompts |
| `db.py` | Report history tables (created on startup), save and read back |
| `tests/` | pytest tests with Gemini, Tavily and the database faked |

Settings (model, max claims, results per claim, snippet length, text limit) are at the top of `checker.py`. The model is `gemini-3.5-flash-lite`, a stable Flash-Lite model with no announced shutdown date on Google's [deprecations page](https://ai.google.dev/gemini-api/docs/deprecations) as checked in December 2026.

## Setup

Needs Python 3.11 or newer.

```bash
git clone https://github.com/ABHISEK45/fact-check-agent.git
cd fact-check-agent
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # then fill in the keys
streamlit run app.py
```

### Environment variables

| Name | Required | Where to get it |
| --- | --- | --- |
| `GEMINI_API_KEY` | yes | [Google AI Studio](https://aistudio.google.com/apikey) → Create API key |
| `TAVILY_API_KEY` | yes | Sign up at [Tavily](https://app.tavily.com) and copy the API key from the dashboard |
| `DATABASE_URL` | no | Postgres connection string (see below). Without it the app works and shows "History is off". |

Locally these are read from `.env`; on Streamlit Cloud from the app's secrets.

### Database (Neon free Postgres)

1. Sign up at [neon.com](https://neon.com) and create a project (the Free plan is enough).
2. On the project dashboard click **Connect** and copy the connection string. It looks like
   `postgresql://user:password@ep-....neon.tech/neondb?sslmode=require&channel_binding=require`.
3. Put it in `.env` as `DATABASE_URL=...` (and in the Streamlit secrets when deploying).

The tables (`reports`, `claims`) are created automatically the first time the app starts. Use a new, empty database: tables left over from the old version of this app have different columns, so drop them first if you reuse a database. On the Free plan Neon suspends the database after 5 minutes without use; the next request wakes it up.

### Tests

```bash
pip install pytest
pytest
```

The tests never call Gemini or Tavily (both are faked) and use in-memory SQLite for the database.

## Deploy on Streamlit Community Cloud

1. Push this repo to GitHub (already done if you are reading this there).
2. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub and click **Create app** → **Yup, I have an app**.
3. Repository `ABHISEK45/fact-check-agent`, branch `main`, main file path `app.py`. Optionally pick an App URL.
4. Click **Advanced settings**, choose Python 3.12, and paste into **Secrets**:

   ```toml
   GEMINI_API_KEY = "your-gemini-key"
   TAVILY_API_KEY = "your-tavily-key"
   DATABASE_URL = "postgresql://user:password@ep-....neon.tech/neondb?sslmode=require&channel_binding=require"
   ```

5. Click **Save**, then **Deploy**. Upload a short text PDF to check it works, then open the **Past reports** tab to see it saved.

## Deploy on AWS EC2

The app can also run on one EC2 instance behind Nginx with HTTPS, with its secrets in SSM Parameter Store read through an IAM role and its logs in CloudWatch. GitHub Actions runs the tests on every push, and the server deploys each new `main` commit once its tests pass. The scripts are in `deploy/` and the steps in [docs/aws-deploy.md](docs/aws-deploy.md). It was deployed this way on 20 December 2026 at https://16-4-130-114.sslip.io (Mumbai region; the instance may be stopped to save credits).

## Limitations

- Verdicts are only as good as the web snippets Tavily returns, and the model can still misjudge them. Treat results as a starting point, not a final ruling.
- Text PDFs only: scanned or image-only PDFs have no text layer and are rejected.
- Only the first 15,000 characters and at most 10 claims per PDF are checked.
- Prompts and search are in English.
- The Gemini free tier has daily limits; when they are reached the app says so and you have to try later.

## License

[MIT](LICENSE)
