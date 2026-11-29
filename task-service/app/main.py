from contextlib import asynccontextmanager

from fastapi import FastAPI

from demo.microservices.events import EventsBase
from demo.microservices.observability import (
    RequestIdMiddleware,
    add_health,
    configure_logging,
)
from demo.microservices.user_service_client import LOGGER_NAME
from app.db import Base, engine
from app.routes_tasks import router as tasks_router

# INFO visible y request_id en cada línea: aquí nacen los warnings de la
# frontera (paquete microservices-user-service-client) y deben salir con
# su traza (capítulo 4).
configure_logging("task-service", LOGGER_NAME, "events")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    EventsBase.metadata.create_all(engine)
    yield


app = FastAPI(
    title="task-service",
    description="Tareas por usuario, autenticadas vía el IdP (capítulo 1).",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(RequestIdMiddleware)
app.include_router(tasks_router)
add_health(app, "task-service")
