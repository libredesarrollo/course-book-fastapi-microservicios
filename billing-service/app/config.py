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
