import os


# sqlite de este servicio; en tests, DATABASE_URL=sqlite:///:memory:
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///database.sqlite")

# Dónde vive el IdP y su timeout lo lee el paquete
# microservices-user-service-client del entorno (USER_SERVICE_URL,
# HTTP_TIMEOUT_SECONDS).

# La misma clave que task-service declara como BILLING_EVENTS_SECRET.
TASK_EVENTS_SECRET = os.environ.get("TASK_EVENTS_SECRET", "TEST")
EVENTS_MAX_AGE = max(60, int(os.environ.get("EVENTS_MAX_AGE", "120")))
BILLING_CHARGE_PER_TASK = float(os.environ.get("BILLING_CHARGE_PER_TASK", "10.0"))
INVOICE_JOB_MAX_ATTEMPTS = int(os.environ.get("INVOICE_JOB_MAX_ATTEMPTS", "3"))

# El swap del capítulo 12: database drena invoice_jobs; rabbitmq publica en invoices.
# QUEUE_BACKEND = os.environ.get("QUEUE_BACKEND", "database")
QUEUE_BACKEND = os.environ.get("QUEUE_BACKEND", "rabbitmq")
RABBITMQ_HOST = os.environ.get("RABBITMQ_HOST", "127.0.0.1")
RABBITMQ_PORT = int(os.environ.get("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.environ.get("RABBITMQ_USER", "guest")
RABBITMQ_PASSWORD = os.environ.get("RABBITMQ_PASSWORD", "guest")
RABBITMQ_VHOST = os.environ.get("RABBITMQ_VHOST", "/")
RABBITMQ_QUEUE = os.environ.get("RABBITMQ_QUEUE", "invoices")
INVOICE_JOB_BACKOFF = tuple(
    int(step) for step in os.environ.get("INVOICE_JOB_BACKOFF", "10,30").split(",")
)
