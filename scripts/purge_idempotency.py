"""Delete expired replay snapshots; schedule externally after operational review."""

from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.session import get_engine
from app.models.idempotency import IdempotencyRecord


def main():
    with Session(get_engine()) as db:
        result = db.execute(delete(IdempotencyRecord).where(
            IdempotencyRecord.expires_at < datetime.now(UTC),
        ))
        db.commit()
        print(f"Expired idempotency records removed: {result.rowcount}")


if __name__ == "__main__":
    main()
