from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class QuranTextSource(Base):
    __tablename__ = "quran_text_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str] = mapped_column(String(100), nullable=False)
    license: Mapped[str] = mapped_column(String(300), nullable=False)
    attribution: Mapped[str] = mapped_column(Text, nullable=False)
    ayahs: Mapped[list["QuranAyah"]] = relationship(back_populates="source")


class QuranAyah(Base):
    __tablename__ = "quran_ayahs"
    __table_args__ = (
        UniqueConstraint("source_id", "surah_number", "ayah_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("quran_text_sources.id"), nullable=False, index=True
    )
    surah_number: Mapped[int] = mapped_column(Integer, nullable=False)
    ayah_number: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[QuranTextSource] = relationship(back_populates="ayahs")
