"""FastAPI application entry point."""

from contextlib import asynccontextmanager
import asyncio
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import settings
from app.api.v1.websockets import dispatch_outbox


@asynccontextmanager
async def lifespan(app: FastAPI):
    instance_id = uuid4().hex
    app.state.websocket_instance_id = instance_id
    dispatcher = asyncio.create_task(dispatch_outbox(instance_id))
    try:
        yield
    finally:
        dispatcher.cancel()
        try:
            await dispatcher
        except asyncio.CancelledError:
            pass


def create_app() -> FastAPI:
    app = FastAPI(title="TeamOS API", version="1.0.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        # Pydantic errors can include submitted values; never echo passwords in 422 bodies.
        safe_errors = [
            {"loc": error.get("loc"), "msg": error.get("msg"), "type": error.get("type")}
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": safe_errors})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    return app


app = create_app()


