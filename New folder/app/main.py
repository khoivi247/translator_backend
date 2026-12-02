from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .db import get_connection, ping
from .init_db import init_db
from .routers import admin, auth, history, transactions


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.auto_init_db:
        init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Backend API cho KhoiVidev: xác thực, lịch sử dịch, credit và quản trị.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"message": exc.detail, "detail": exc.detail},
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "message": "Dữ liệu không hợp lệ",
            "errors": jsonable_encoder(exc.errors()),
        },
    )


app.include_router(auth.router, prefix="/api/auth", tags=["Auth"])
app.include_router(history.router, prefix="/api/history", tags=["History"])
app.include_router(transactions.router, prefix="/api/transactions", tags=["Transactions"])
app.include_router(admin.router, prefix="/api/admin", tags=["Admin"])


@app.get("/api/health", tags=["System"])
def health():
    connection = get_connection()
    try:
        connected = ping(connection)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Không kết nối được database: {exc}") from exc
    finally:
        connection.close()

    return {
        "status": "ok" if connected else "degraded",
        "database": "connected" if connected else "unreachable",
        "driver": settings.resolved_driver,
    }


@app.get("/", tags=["System"])
def root():
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "health": "/api/health",
    }
