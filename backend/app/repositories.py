from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import QuranAyah


def list_ayahs(session: Session) -> list[QuranAyah]:
    statement = select(QuranAyah).order_by(
        QuranAyah.surah_number, QuranAyah.ayah_number
    )
    return list(session.scalars(statement))
