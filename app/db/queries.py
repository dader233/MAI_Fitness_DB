from collections.abc import Mapping
from typing import LiteralString

from fastapi import HTTPException
from psycopg import sql
from psycopg.rows import dict_row

from app.api_errors import NOT_FOUND_DETAIL
from app.api_types import Order
from app.db import connect
from app.db.db_types import DbQuery, DbRow, QueryParams


def fetch_one(query: DbQuery, params: QueryParams | None = None) -> DbRow | None:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, params).fetchone()


def fetch_all(query: DbQuery, params: QueryParams | None = None) -> list[DbRow]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(query, params).fetchall()


def fetch_record(
    query: DbQuery, params: QueryParams, not_found: str = NOT_FOUND_DETAIL
) -> DbRow:
    row = fetch_one(query, params)
    if row is None:
        raise HTTPException(status_code=404, detail=not_found)
    return row


def fetch_page(
    query: LiteralString,
    params: Mapping[str, object],
    sort: str,
    order: Order,
    key: str,
    limit: int,
    offset: int,
) -> list[DbRow]:
    direction = sql.SQL("ASC") if order == "asc" else sql.SQL("DESC")
    ordered_query = sql.SQL(query).format(
        sort=sql.Identifier(sort), direction=direction, key=sql.Identifier(key)
    )
    return fetch_all(ordered_query, {**params, "limit": limit, "offset": offset})
