import hmac
from typing import Annotated, cast

from fastapi import Depends, Header, HTTPException, Request, status

from hisba_crawler.entrypoints.container import Container


def get_container(request: Request) -> Container:
    return cast(Container, request.app.state.container)


ContainerDep = Annotated[Container, Depends(get_container)]


def require_api_key(
    container: ContainerDep,
    x_api_key: Annotated[str | None, Header(description="Shared service key")] = None,
) -> None:
    """Guards the API when ``INTERNAL_API_KEY`` is configured; a no-op otherwise.

    ``/health`` and the Swagger/OpenAPI docs are not routed through it, so probes and the docs
    keep working.
    """
    secret = container.settings.internal_api_key
    if secret is None or not secret.get_secret_value():
        return
    expected = secret.get_secret_value().encode()
    if x_api_key is None or not hmac.compare_digest(x_api_key.encode(), expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing or invalid X-API-Key")
