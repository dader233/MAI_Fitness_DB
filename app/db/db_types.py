from collections.abc import Mapping, Sequence
from typing import Any, LiteralString, TypeAlias

from psycopg import sql

DbQuery: TypeAlias = LiteralString | bytes | sql.SQL | sql.Composed
QueryParams: TypeAlias = Sequence[object] | Mapping[str, object]
DbRow: TypeAlias = dict[str, Any]
