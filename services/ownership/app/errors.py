"""All errors are returned as {"error": ..., "message": ...}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str, headers: dict | None = None) -> None:
        self.status, self.error, self.message, self.headers = status, error, message, headers


def _reply(status: int, error: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": error, "message": message}, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return _reply(exc.status, exc.error, exc.message, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # say which field is wrong, without sending the input back
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", []) if p not in ("path", "query", "body"))
        return _reply(400, "invalid_request", f"Invalid value for '{where or 'request'}'.")

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return _reply(404, "not_found", "Not found.")
        if exc.status_code == 405:
            return _reply(405, "method_not_allowed", "Method not allowed.")
        return _reply(exc.status_code, "error", "Request failed.")
