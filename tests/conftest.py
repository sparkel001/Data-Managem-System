"""Database fixtures are requested only by integration tests."""
import pytest



@pytest.fixture(scope="session")
def postgres_pair():
    from app import db
    import pg_fixture as pg
    from sqlalchemy.orm import sessionmaker

    with pg.databases(), pytest.MonkeyPatch.context() as patch:
        catalog = pg.engine(pg.CATALOG)
        patch.setattr(db, "engine", catalog)
        patch.setattr(db, "sessions", sessionmaker(catalog))
        try:
            yield pg
        finally:
            catalog.dispose()
