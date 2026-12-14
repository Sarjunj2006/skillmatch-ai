from app.config import normalize_db_url


def test_render_database_urls_are_converted():
    assert normalize_db_url("postgres://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert normalize_db_url("postgresql://u:p@host:5432/db") == "postgresql+psycopg://u:p@host:5432/db"
    assert normalize_db_url("postgresql+psycopg://u:p@host/db") == "postgresql+psycopg://u:p@host/db"   # already right
    assert normalize_db_url("sqlite:///./x.db") == "sqlite:///./x.db"


def test_tables_compile_for_postgres():
    """No Postgres server needed: checks the schema can be generated for the Postgres dialect Render uses."""
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateIndex, CreateTable

    from app.db import Base
    from app import models  # noqa: F401
    for t in Base.metadata.sorted_tables:
        assert "CREATE TABLE" in str(CreateTable(t).compile(dialect=postgresql.dialect()))
        for ix in t.indexes:
            str(CreateIndex(ix).compile(dialect=postgresql.dialect()))
