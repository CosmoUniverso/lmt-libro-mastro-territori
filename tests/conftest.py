import os
from pathlib import Path

TEST_DB = Path("/tmp/mastro_territori_test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["AUTO_CREATE_SCHEMA"] = "false"
os.environ["SECRET_KEY"] = "test-secret"

import pytest
from sqlalchemy import select

from app.bootstrap import seed_roles
from app.db import Base, SessionLocal, engine
from app.models import Role, User
from app.security import generate_api_token, hash_password


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_roles(db)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def admin(db):
    role = db.scalar(select(Role).where(Role.name == "admin"))
    user = User(username="admin", password_hash=hash_password("password"), roles=[role])
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def api_token(db, admin):
    return generate_api_token(db, admin, "tests")
