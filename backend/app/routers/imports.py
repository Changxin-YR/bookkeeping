from __future__ import annotations

import re
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, Request, Response, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.db import get_db
from app.errors import AppError
from app.models import User
from app.parsers.base import MAX_FILE_BYTES
from app.routers.auth import get_current_user
from app.schemas.imports import (
    ImportBatchListResponse,
    ImportCommitRequest,
    ImportCommitResponse,
    ImportPreviewResponse,
    ImportRollbackResponse,
)
from app.services.import_service import (
    abandon_preview,
    commit_import,
    list_import_batches,
    preview_import,
    rollback_import,
)

router = APIRouter(prefix="/imports")


def _multipart_parts(body: bytes, content_type: str) -> dict[str, tuple[str | None, bytes]]:
    match = re.search(r"boundary=(?:\"([^\"]+)\"|([^;]+))", content_type, re.IGNORECASE)
    if match is None:
        raise AppError(422, "VALIDATION_ERROR", detail=[{"field": "file", "message": "multipart 边界无效"}])
    boundary = (match.group(1) or match.group(2)).strip().encode("utf-8")
    parts: dict[str, tuple[str | None, bytes]] = {}
    for section in body.split(b"--" + boundary)[1:]:
        section = section.strip(b"\r\n")
        if not section or section == b"--":
            continue
        if section.endswith(b"--"):
            section = section[:-2].rstrip(b"\r\n")
        header_data, separator, payload = section.partition(b"\r\n\r\n")
        if not separator:
            continue
        headers = {}
        for line in header_data.split(b"\r\n"):
            try:
                decoded_line = line.decode("utf-8")
            except UnicodeDecodeError:
                decoded_line = line.decode("latin-1")
            key, value = decoded_line.split(":", 1)
            headers[key.lower().strip()] = value.strip()
        disposition = headers.get("content-disposition", "")
        name_match = re.search(r'name="([^"]+)"', disposition)
        if name_match is None:
            continue
        filename_star_match = re.search(r"filename\*\s*=\s*([^;]+)", disposition, re.IGNORECASE)
        filename_match = re.search(r'filename="([^"]*)"', disposition)
        name = name_match.group(1)
        if filename_star_match is not None:
            encoded_filename = filename_star_match.group(1).strip().strip('"')
            charset, separator, encoded_value = encoded_filename.partition("''")
            if separator and charset.lower() == "utf-8":
                filename = unquote(encoded_value, encoding="utf-8", errors="strict")
            else:
                filename = unquote(encoded_filename)
        else:
            filename = filename_match.group(1) if filename_match is not None else None
        parts[name] = (filename, payload)
    return parts


async def _read_preview_upload(request: Request) -> tuple[str, str, bytes]:
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise AppError(422, "VALIDATION_ERROR", detail=[{"field": "file", "message": "必须使用 multipart/form-data 上传账单"}])
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError:
            declared_length = -1
        if declared_length > MAX_FILE_BYTES + 2 * 1024 * 1024:
            raise AppError(
                413,
                "FILE_TOO_LARGE",
                message="账单文件超过 10 MB 限制",
                detail={"max_bytes": MAX_FILE_BYTES},
            )
    parts = _multipart_parts(await request.body(), content_type)
    source_part = parts.get("source")
    file_part = parts.get("file")
    if source_part is None or file_part is None or file_part[0] is None:
        raise AppError(422, "VALIDATION_ERROR", detail=[{"field": "file", "message": "必须同时提供 source 和 file"}])
    source = source_part[1].decode("utf-8-sig").strip().upper()
    filename = file_part[0] or "upload.csv"
    return source, filename, file_part[1]


@router.post("/preview", response_model=ImportPreviewResponse)
async def post_preview(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ImportPreviewResponse:
    source, filename, content = await _read_preview_upload(request)
    return await run_in_threadpool(preview_import, db, current_user, source, filename, content)


@router.delete("/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_preview(
    batch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    abandon_preview(db, current_user, batch_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{batch_id}/commit", response_model=ImportCommitResponse)
def post_commit(
    batch_id: int,
    data: ImportCommitRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ImportCommitResponse:
    return commit_import(db, current_user, batch_id, data, idempotency_key)


@router.get("/batches", response_model=ImportBatchListResponse)
def get_batches(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ImportBatchListResponse:
    return list_import_batches(db, current_user)


@router.post("/{batch_id}/rollback", response_model=ImportRollbackResponse)
def post_rollback(
    batch_id: int,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ImportRollbackResponse:
    return rollback_import(db, current_user, batch_id, idempotency_key)
