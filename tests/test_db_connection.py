from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from backend.app.db import connection
from backend.app import main


def _reset_database_state():
    connection.shutdown_database()


def test_engine_uses_cloud_sql_connector_and_is_reused(monkeypatch):
    _reset_database_state()
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("INSTANCE_CONNECTION_NAME", "project:region:instance")
    monkeypatch.setenv("DB_NAME", "autoflow_db")
    monkeypatch.setenv("DB_USER", "autoflow_app")
    monkeypatch.setenv("DB_PASSWORD", "test-password")
    monkeypatch.setenv("DB_IP_TYPE", "PUBLIC")

    created = {}

    class FakeConnector:
        def __init__(self, *, ip_type):
            created["ip_type"] = ip_type
            created["closed"] = False

        def connect(self, *args, **kwargs):
            created["connect_args"] = (args, kwargs)
            return "dbapi-connection"

        def close(self):
            created["closed"] = True

    class FakeEngine:
        disposed = False

        def dispose(self):
            self.disposed = True

    engine = FakeEngine()

    def fake_create_engine(url, **kwargs):
        created["url"] = url
        created["engine_options"] = kwargs
        return engine

    monkeypatch.setattr(connection, "Connector", FakeConnector)
    monkeypatch.setattr(connection, "create_engine", fake_create_engine)

    assert connection.get_engine() is engine
    assert connection.get_engine() is engine
    assert created["ip_type"] == connection.IPTypes.PUBLIC
    assert created["url"] == "postgresql+pg8000://"
    assert created["engine_options"]["pool_pre_ping"] is True
    assert created["engine_options"]["pool_size"] == 5
    assert created["engine_options"]["creator"]() == "dbapi-connection"
    args, kwargs = created["connect_args"]
    assert args == ("project:region:instance", "pg8000")
    assert kwargs == {
        "user": "autoflow_app",
        "password": "test-password",
        "db": "autoflow_db",
    }

    connection.shutdown_database()
    assert created["closed"] is True
    assert engine.disposed is True


def test_session_factory_and_select_one(monkeypatch):
    _reset_database_state()
    engine = create_engine("sqlite://")
    monkeypatch.setattr(connection, "_engine", engine)

    factory = connection.get_session_factory()
    assert connection.get_session_factory() is factory
    with factory() as session:
        assert session.execute(text("SELECT 1")).scalar_one() == 1

    connection.shutdown_database()


def test_get_db_closes_session(monkeypatch):
    closed = []

    class FakeSession:
        def close(self):
            closed.append(True)

    monkeypatch.setattr(connection, "get_session_factory", lambda: lambda: FakeSession())

    dependency = connection.get_db()
    next(dependency)
    dependency.close()

    assert closed == [True]


def test_database_health_endpoint(monkeypatch):
    monkeypatch.setattr(main, "test_connection", lambda: None)
    with TestClient(main.app) as client:
        response = client.get("/health/db")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "reachable"}


def test_database_health_endpoint_hides_connection_details(monkeypatch):
    def fail_connection():
        raise RuntimeError("sensitive connection detail")

    monkeypatch.setattr(main, "test_connection", fail_connection)
    with TestClient(main.app) as client:
        response = client.get("/health/db")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
    assert "sensitive connection detail" not in response.text
