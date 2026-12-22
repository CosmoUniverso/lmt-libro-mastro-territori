from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.control_models import ControlBase

settings = get_settings()
_control_connect_args = {"check_same_thread": False} if settings.control_database_url.startswith("sqlite") else {}
control_engine = create_engine(
    settings.control_database_url, future=True, pool_pre_ping=True, connect_args=_control_connect_args
)
ControlSessionLocal = sessionmaker(
    bind=control_engine, autoflush=False, expire_on_commit=False, class_=Session
)


def get_control_db() -> Generator[Session, None, None]:
    with ControlSessionLocal() as db:
        yield db


def create_control_schema() -> None:
    ControlBase.metadata.create_all(bind=control_engine)
