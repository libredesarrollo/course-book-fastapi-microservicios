"""El cartero del outbox: uv run python -m app.dispatch_outbox."""

from app.config import SUBSCRIBERS
from app.db import SessionLocal
from demo.microservices.events.dispatcher import dispatch_pending


def main() -> None:
    db = SessionLocal()
    try:
        delivered = dispatch_pending(db, SUBSCRIBERS)
        print(f"Entregas realizadas: {delivered}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
