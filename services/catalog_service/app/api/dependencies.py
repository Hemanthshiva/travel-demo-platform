"""FastAPI dependencies for Catalog Service routes."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from ..db.session import get_db

CatalogSession = Annotated[Session, Depends(get_db)]
