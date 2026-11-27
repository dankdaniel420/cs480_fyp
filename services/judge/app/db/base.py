from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base; every ORM model registers its table here."""
