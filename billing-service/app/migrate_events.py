"""Añade event_id a una BD de desarrollo ya existente, sin borrar facturas."""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def ensure_event_column(engine: Engine) -> None:
    if "bills" not in inspect(engine).get_table_names():
        return
    columns = {column["name"] for column in inspect(engine).get_columns("bills")}
    with engine.begin() as connection:
        if "event_id" not in columns:
            connection.execute(text("ALTER TABLE bills ADD COLUMN event_id VARCHAR(36)"))
        connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_bills_event_id ON bills (event_id)"))
