import os
from typing import Any

import psycopg


def connect() -> psycopg.Connection[tuple[Any, ...]]:
    return psycopg.connect(
        host=os.environ["DB_HOST"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=3,
    )
