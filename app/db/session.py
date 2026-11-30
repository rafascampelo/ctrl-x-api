import json
import logging
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@lru_cache
def get_engine():
    url = get_settings().database_url.get_secret_value()
    options = {"pool_pre_ping": True, "hide_parameters": True}
    if make_url(url).get_backend_name() == "mysql":
        options.update(
            pool_recycle=1800,
            pool_timeout=5,
            pool_size=5,
            max_overflow=5,
            connect_args={"connect_timeout": 5, "read_timeout": 15, "write_timeout": 15},
        )
    return create_engine(url, **options)


def get_db():
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session


def database_ready() -> bool:
    try:
        with get_engine().connect() as connection:
            return connection.scalar(text("SELECT 1")) == 1
    except (SQLAlchemyError, ValueError) as error:
        logger.warning(json.dumps({"event": "readiness_failed", "error_type": type(error).__name__}))
        return False
