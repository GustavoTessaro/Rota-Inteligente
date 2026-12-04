import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api_maps import router as maps_router
from .config import settings
from .database import Base, SessionLocal, engine
from .routers import (
    auth_router,
    clientes_router,
    entregas_router,
    organizacoes_router,
    pedidos_router,
    produtos_router,
    relatorios_router,
    rotas_router,
    usuarios_router,
    veiculos_router,
)
from .seed import seed_database
from .tracking import TrackingConnection, manager
from .database import SessionLocal
from .models import Perfil
from .security import authenticate_token

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.app_env in {"development", "test"}:
        Base.metadata.create_all(engine)
    if settings.seed_database and settings.app_env in {"development", "test"}:
        with SessionLocal() as db:
            seed_database(db)
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=bool(settings.cors_origin_list) and "*" not in settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router, prefix="/api")
app.include_router(usuarios_router, prefix="/api")
app.include_router(organizacoes_router, prefix="/api")
app.include_router(clientes_router, prefix="/api")
app.include_router(produtos_router, prefix="/api")
app.include_router(pedidos_router, prefix="/api")
app.include_router(entregas_router, prefix="/api")
app.include_router(veiculos_router, prefix="/api")
app.include_router(rotas_router, prefix="/api")
app.include_router(relatorios_router, prefix="/api")
app.include_router(maps_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    details = [
        {field: error[field] for field in ("loc", "type", "msg")}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})


@app.websocket("/ws/tracking")
async def tracking_socket(websocket: WebSocket):
    authorization = websocket.headers.get("authorization", "")
    if not authorization.lower().startswith("bearer "):
        await websocket.close(code=1008, reason="Authorization obrigatória")
        return
    token = authorization[7:].strip()
    try:
        with SessionLocal() as db:
            user = authenticate_token(token, db)
            if user.perfil not in {Perfil.ADMIN, Perfil.GESTOR} or (
                user.perfil == Perfil.GESTOR and user.organizacao_id is None
            ):
                await websocket.close(code=1008, reason="Perfil não autorizado")
                return
            connection = TrackingConnection(websocket, user.id, user.perfil, user.organizacao_id)

        def authorization_valid() -> bool:
            try:
                with SessionLocal() as db:
                    current = authenticate_token(token, db)
                    return current.perfil == connection.perfil and current.organizacao_id == connection.organizacao_id
            except HTTPException:
                return False

        connection.authorization_valid = authorization_valid
        await manager.connect(connection)
    except Exception:
        await websocket.close(code=1008, reason="Autenticação inválida")
        return
    try:
        while True:
            await websocket.receive_text()
    except Exception:
        manager.disconnect(websocket)
