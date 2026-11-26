from datetime import date
from sqlalchemy import (
    Date,
    ForeignKey,
    String,
    Integer,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, Tracked, Identity


class AppraisalCycle(Tracked, Base):
    __tablename__ = "appraisal_cycles"
    __table_args__ = (
        UniqueConstraint("organization_id", "name"),
        CheckConstraint("end_date >= start_date"),
        CheckConstraint("status in ('Draft','Open','Closed','Archived')"),
        CheckConstraint("deadline_day BETWEEN 1 AND 28"),
        CheckConstraint("grace_days BETWEEN 0 AND 31"),
    )
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="Draft")
    submission_frequency: Mapped[str] = mapped_column(String(20), default="Monthly")
    deadline_day: Mapped[int] = mapped_column(Integer, default=5)
    grace_days: Mapped[int] = mapped_column(Integer, default=3)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}
    periods: Mapped[list["AppraisalPeriod"]] = relationship(
        back_populates="cycle", cascade="all, delete-orphan"
    )


class AppraisalPeriod(Identity, Base):
    __tablename__ = "appraisal_periods"
    __table_args__ = (
        UniqueConstraint("cycle_id", "start_date"),
        CheckConstraint("end_date >= start_date"),
    )
    cycle_id: Mapped[str] = mapped_column(ForeignKey("appraisal_cycles.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    submission_open_date: Mapped[date] = mapped_column(Date)
    submission_deadline: Mapped[date] = mapped_column(Date)
    grace_deadline: Mapped[date] = mapped_column(Date)
    verification_deadline: Mapped[date] = mapped_column(Date)
    lock_date: Mapped[date] = mapped_column(Date)
    cycle: Mapped[AppraisalCycle] = relationship(back_populates="periods")
