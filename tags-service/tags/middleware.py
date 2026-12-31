import logging
import uuid

from demo.microservices.observability import REQUEST_ID_HEADER, request_id

log = logging.getLogger("tags-service")


class RequestIdMiddleware:
    """Fija el ContextVar de observabilidad mientras dura la petición.

    El cliente del IdP lee ese mismo ContextVar, así que el tráfico opaco
    lleva la traza del lado Django sin pasar el id a mano por las vistas.
    """

    def __init__(self, get_response) -> None:
        self.get_response = get_response

    def __call__(self, request):
        rid = request.headers.get(REQUEST_ID_HEADER) or str(uuid.uuid4())
        token = request_id.set(rid)
        try:
            response = self.get_response(request)
        finally:
            request_id.reset(token)
        response[REQUEST_ID_HEADER] = rid
        return response
