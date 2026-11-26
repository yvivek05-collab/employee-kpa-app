"""Project Finance module (2026-11-20).

Monthly CAPEX actuals are entered by Project Finance for every Ongoing project (written to pm_capex_actuals,
so they show in Project Monitoring → CAPEX against each project) and for two Capital Spares lines kept here.
"""
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, utcnow


class FinCapitalSpare(Base):
    """One of the two Capital Spares lines of a financial year: 12 amounts (₹ crore), April … March."""
    __tablename__ = "fin_capital_spares"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    fy: Mapped[str] = mapped_column(String(7), primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)  # 1 or 2
    name: Mapped[str] = mapped_column(String(120))
    months: Mapped[list] = mapped_column(JSON, default=list)
    updated_by: Mapped[str | None] = mapped_column(String(160))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
