from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base


class Database:
    """Small database wrapper so tests and the application can use isolated engines."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        connect_args: dict[str, object] = {}
        engine_kwargs: dict[str, object] = {"future": True, "pool_pre_ping": True}

        if database_url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
            if database_url in {"sqlite://", "sqlite:///:memory:"}:
                engine_kwargs["poolclass"] = StaticPool
            elif database_url.startswith("sqlite:///"):
                raw_path = database_url.removeprefix("sqlite:///")
                if raw_path and raw_path != ":memory:":
                    Path(raw_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)

        self.engine = create_engine(
            database_url,
            connect_args=connect_args,
            **engine_kwargs,
        )
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            class_=Session,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )

    def create_schema(self) -> None:
        Base.metadata.create_all(bind=self.engine)

    def drop_schema(self) -> None:
        Base.metadata.drop_all(bind=self.engine)

    @contextmanager
    def session(self) -> Generator[Session, None, None]:
        db = self.SessionLocal()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
