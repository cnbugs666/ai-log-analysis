from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, write_audit
from app.api.utils import apply_patch
from app.core.crypto import CredentialDecryptError, get_cipher
from app.db.session import get_session
from app.models.assets import Host, HostGroup, User
from app.models.enums import HostStatus
from app.schemas.hosts import ConnectionTestResult, HostCreate, HostRead, HostUpdate
from app.services.ssh_collector import HostTarget, test_connection

router = APIRouter(prefix="/hosts", tags=["hosts"])


def to_target(host: Host, credential: str) -> HostTarget:
    return HostTarget(
        host_id=host.id,
        address=host.address,
        port=host.port,
        username=host.username,
        credential=credential,
        use_sudo=host.use_sudo,
    )


def decrypt_credential(host: Host) -> str:
    if not host.credential_cipher:
        return ""
    try:
        return get_cipher().decrypt(host.credential_cipher)
    except CredentialDecryptError:
        host.status = HostStatus.CREDENTIAL_ERROR.value
        raise


@router.get("", response_model=list[HostRead])
async def list_hosts(
    group_id: int | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> list[Host]:
    stmt = select(Host).order_by(Host.id)
    if group_id is not None:
        stmt = stmt.where(Host.group_id == group_id)
    return list(await session.scalars(stmt))


@router.post("", response_model=HostRead, status_code=status.HTTP_201_CREATED)
async def create_host(
    payload: HostCreate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Host:
    group = await session.get(HostGroup, payload.group_id)
    if group is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="主机组不存在")
    host = Host(
        group_id=payload.group_id,
        name=payload.name,
        address=payload.address,
        port=payload.port,
        username=payload.username,
        credential_cipher=get_cipher().encrypt(payload.credential) if payload.credential else "",
        use_sudo=payload.use_sudo,
    )
    session.add(host)
    await session.flush()
    await write_audit(session, current_user, "create_host", "host", str(host.id))
    await session.commit()
    return host


@router.get("/{host_id}", response_model=HostRead)
async def get_host(
    host_id: int,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> Host:
    host = await session.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="主机不存在")
    return host


@router.patch("/{host_id}", response_model=HostRead)
async def update_host(
    host_id: int,
    payload: HostUpdate,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Host:
    host = await session.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="主机不存在")
    credential = payload.credential
    apply_patch(host, payload.model_copy(update={"credential": None}))
    if credential is not None:
        host.credential_cipher = get_cipher().encrypt(credential) if credential else ""
        host.status = HostStatus.UNKNOWN.value
    await write_audit(session, current_user, "update_host", "host", str(host_id))
    await session.commit()
    return host


@router.delete("/{host_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_host(
    host_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    host = await session.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="主机不存在")
    await session.delete(host)
    await write_audit(session, current_user, "delete_host", "host", str(host_id))
    await session.commit()


@router.post("/{host_id}/test-connection", response_model=ConnectionTestResult)
async def test_host_connection(
    host_id: int,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ConnectionTestResult:
    host = await session.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="主机不存在")
    started = time.perf_counter()
    try:
        credential = decrypt_credential(host)
    except CredentialDecryptError:
        await session.commit()
        return ConnectionTestResult(
            ok=False,
            stage="credential",
            message="凭证解密失败，请重新录入主机凭证",
            elapsed_ms=int((time.perf_counter() - started) * 1000),
        )
    ok, stage, message = await test_connection(to_target(host, credential), timeout=5)
    host.status = HostStatus.OK.value if ok else stage_to_status(stage)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    await write_audit(session, current_user, "test_connection", "host", str(host_id))
    await session.commit()
    return ConnectionTestResult(ok=ok, stage=stage, message=message, elapsed_ms=elapsed_ms)


def stage_to_status(stage: str) -> str:
    mapping = {
        "auth": HostStatus.AUTH_FAILED.value,
        "connect": HostStatus.UNREACHABLE.value,
        "command": HostStatus.READ_FAILED.value,
        "credential": HostStatus.CREDENTIAL_ERROR.value,
    }
    return mapping.get(stage, HostStatus.UNKNOWN.value)
