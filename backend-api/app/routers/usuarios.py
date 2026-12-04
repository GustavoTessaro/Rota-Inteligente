from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import (
    admin,
    commit,
    ensure_manageable_user_payload,
    ensure_user_management_scope,
    get_or_404,
    staff,
)
from ..models import ComprovanteEntrega, Entrega, HistoricoEntrega, Ocorrencia, Organizacao, Pedido, Perfil, Usuario
from ..schemas import UsuarioCreate, UsuarioDeleteIn, UsuarioOut, UsuarioStatusIn, UsuarioUpdate
from ..security import current_user, hash_password, verify_password

router = APIRouter(prefix="/usuarios")


def _ensure_another_admin_exists(db: Session, target: Usuario, action: str) -> None:
    if db.get_bind().dialect.name == "sqlite":
        connection = db.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
    active_admins = db.scalars(
        select(Usuario.id)
        .where(Usuario.perfil == Perfil.ADMIN, Usuario.ativo == true())
        .order_by(Usuario.id)
        .with_for_update()
        .with_hint(Usuario, "WITH (UPDLOCK, HOLDLOCK)", dialect_name="mssql")
    )
    if not any(admin_id != target.id for admin_id in active_admins.all()):
        raise HTTPException(
            409,
            f"Não é possível {action} o único ADMIN cadastrado. "
            "Cadastre outro ADMIN antes de realizar esta operação.",
        )


def _verify_operator_password(operator: Usuario, password: str | None) -> None:
    if not password or not verify_password(password, operator.senha_hash):
        raise HTTPException(403, "Senha do usuário autenticado inválida")


@router.get("", response_model=list[UsuarioOut])
def list_users(
    limit: int | None = Query(None, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: Usuario = Depends(staff),
):
    stmt = select(Usuario).order_by(Usuario.nome)
    if user.perfil == Perfil.GESTOR:
        if user.organizacao_id is None:
            raise HTTPException(403, "Gestor sem organização não pode listar usuários")
        stmt = stmt.where(
            Usuario.organizacao_id == user.organizacao_id,
            Usuario.perfil == Perfil.MOTORISTA,
        )
    if limit:
        stmt = stmt.offset(offset).limit(limit)
    return db.scalars(stmt).all()


@router.post("", response_model=UsuarioOut, status_code=201)
def create_user(data: UsuarioCreate, db: Session = Depends(get_db), user: Usuario = Depends(staff)):
    ensure_manageable_user_payload(user, data)
    if data.organizacao_id is not None:
        get_or_404(db, Organizacao, data.organizacao_id)
    user_entity = Usuario(
        nome=data.nome,
        email=data.email.lower(),
        senha_hash=hash_password(data.senha),
        telefone=data.telefone,
        perfil=data.perfil,
        organizacao_id=data.organizacao_id,
    )
    db.add(user_entity)
    commit(db)
    return user_entity


@router.put("/{user_id}", response_model=UsuarioOut)
def update_user(user_id: int, data: UsuarioUpdate, db: Session = Depends(get_db), user: Usuario = Depends(staff)):
    existing_user = get_or_404(db, Usuario, user_id)
    ensure_user_management_scope(user, existing_user)
    ensure_manageable_user_payload(user, data)
    if data.organizacao_id is not None:
        get_or_404(db, Organizacao, data.organizacao_id)
    if existing_user.perfil == Perfil.ADMIN and existing_user.ativo and data.perfil != Perfil.ADMIN:
        _ensure_another_admin_exists(db, existing_user, "alterar o perfil de")
    existing_user.nome = data.nome
    existing_user.email = data.email.lower()
    if data.senha:
        existing_user.senha_hash = hash_password(data.senha)
    existing_user.telefone = data.telefone
    existing_user.perfil = data.perfil
    existing_user.organizacao_id = data.organizacao_id
    commit(db)
    return existing_user


@router.patch("/{user_id}/status", response_model=UsuarioOut)
def user_status(user_id: int, data: UsuarioStatusIn, db: Session = Depends(get_db), user: Usuario = Depends(staff)):
    existing_user = get_or_404(db, Usuario, user_id)
    ensure_user_management_scope(user, existing_user)
    if existing_user.perfil == Perfil.ADMIN and not data.ativo:
        _ensure_another_admin_exists(db, existing_user, "desativar")
        _verify_operator_password(user, data.senha)
    existing_user.ativo = data.ativo
    commit(db)
    return existing_user


@router.delete("/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current: Usuario = Depends(staff),
    data: UsuarioDeleteIn | None = None,
):
    user = get_or_404(db, Usuario, user_id)
    ensure_user_management_scope(current, user)
    if user.id == current.id:
        raise HTTPException(422, "O usuário logado não pode ser excluído")
    if user.perfil == Perfil.ADMIN:
        _ensure_another_admin_exists(db, user, "excluir")
        _verify_operator_password(current, data.senha if data else None)
    linked_counts = [
        db.scalar(select(func.count()).select_from(Entrega).where(Entrega.entregador_id == user_id)),
        db.scalar(select(func.count()).select_from(Pedido).where(Pedido.criado_por == user_id)),
        db.scalar(select(func.count()).select_from(HistoricoEntrega).where(HistoricoEntrega.alterado_por == user_id)),
        db.scalar(select(func.count()).select_from(Ocorrencia).where(Ocorrencia.registrado_por == user_id)),
        db.scalar(select(func.count()).select_from(ComprovanteEntrega).where(ComprovanteEntrega.criado_por == user_id)),
    ]
    if any(linked_counts):
        raise HTTPException(409, "Usuário está em uso e não pode ser excluído")
    db.delete(user)
    commit(db)
