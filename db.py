"""Report history: save each successful run and read past reports back.

Works with any SQLAlchemy URL: hosted Postgres (Neon) in production, SQLite in tests.
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text, create_engine, select
from sqlalchemy.orm import Session, declarative_base, relationship

Base = declarative_base()


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True)
    filename = Column(String(255), nullable=False)
    model = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    claims = relationship("Claim", order_by="Claim.claim_id", cascade="all, delete-orphan")


class Claim(Base):
    __tablename__ = "claims"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=False, index=True)
    claim_id = Column(Integer, nullable=False)
    claim = Column(Text, nullable=False)
    verdict = Column(String(50))
    confidence = Column(String(20))
    correct_fact = Column(Text)
    explanation = Column(Text)
    sources = Column(JSON)


def connect(url):
    """Engine for the URL with tables created, or None when no URL is set (history off)."""
    if not url:
        return None
    engine = create_engine(url, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    return engine


def save_report(engine, filename, model, results):
    with Session(engine) as session, session.begin():
        report = Report(filename=filename, model=model)
        report.claims = [
            Claim(
                claim_id=r["id"],
                claim=r["claim"],
                verdict=r["verdict"],
                confidence=r["confidence"],
                correct_fact=r["correct_fact"],
                explanation=r["explanation"],
                sources=r["sources"],
            )
            for r in results
        ]
        session.add(report)
        session.flush()
        return report.id


def list_reports(engine, limit=20):
    with Session(engine) as session:
        reports = session.scalars(select(Report).order_by(Report.id.desc()).limit(limit))
        return [
            {"id": r.id, "filename": r.filename, "model": r.model, "created_at": r.created_at}
            for r in reports
        ]


def load_results(engine, report_id):
    with Session(engine) as session:
        report = session.get(Report, report_id)
        return [
            {
                "id": c.claim_id,
                "claim": c.claim,
                "verdict": c.verdict,
                "confidence": c.confidence,
                "correct_fact": c.correct_fact,
                "explanation": c.explanation,
                "sources": c.sources or [],
            }
            for c in (report.claims if report else [])
        ]
