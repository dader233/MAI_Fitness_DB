from typing import Annotated, Literal

from fastapi import Path, Query

from app.db.constants import BIGINT_MAX

RecordId = Annotated[int, Path(gt=0, le=BIGINT_MAX)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=BIGINT_MAX)]
Search = Annotated[str, Query(min_length=1, max_length=100)]
Order = Literal["asc", "desc"]
