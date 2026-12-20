"""Database: engine, tables and report saving."""
import os
from datetime import datetime

from dotenv import load_dotenv
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://abhisek@localhost:5432/fact_check_db"
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    claims = relationship("Claim", back_populates="report", cascade="all, delete-orphan")


class Claim(Base):
    __tablename__ = "claims"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("reports.id"), nullable=False)
    claim = Column(Text, nullable=False)
    claim_type = Column(String(100))
    search_query = Column(Text)
    verdict = Column(String(50))
    confidence = Column(String(50))
    correct_fact = Column(Text)
    explanation = Column(Text)
    report = relationship("Report", back_populates="claims")


def init_db():
    """Create the tables if they do not exist (run `python db.py`)."""
    Base.metadata.create_all(bind=engine)


def save_report(filename, claims, results):
    db = SessionLocal()
    try:
        report = Report(filename=filename)
        db.add(report)
        db.flush()
        for claim_data, result in zip(claims, results):
            db.add(
                Claim(
                    report_id=report.id,
                    claim=claim_data["claim"],
                    claim_type=claim_data.get("type", ""),
                    search_query=claim_data.get("search_query", ""),
                    verdict=result.get("verdict", ""),
                    confidence=result.get("confidence", ""),
                    correct_fact=result.get("correct_fact", ""),
                    explanation=result.get("explanation", ""),
                )
            )
        db.commit()
        return report.id
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    init_db()
