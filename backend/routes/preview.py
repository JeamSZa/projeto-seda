from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from .. import config
from ..auth.deps import authorized_document_row, get_current_user
from ..database import stored_file_path
from ..extraction.locate import (
    DEFAULT_DPI,
    locate_text,
    page_count,
    render_page_png,
)


router = APIRouter(dependencies=[Depends(get_current_user)])


def _stored_file(doc_id: str, user: dict):
    row = authorized_document_row(doc_id, user)
    file_path = stored_file_path(row["file_path"])
    if file_path is None or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    try:
        file_path.resolve().relative_to(config.UPLOAD_DIR.resolve())
    except ValueError as exc:
        raise HTTPException(
            status_code=500,
            detail="O arquivo associado ao documento está inválido.",
        ) from exc
    return file_path


@router.get("/documents/{doc_id}/pages/{page}/image")
async def page_image(
    doc_id: str,
    page: int,
    dpi: int = Query(default=DEFAULT_DPI, ge=60, le=200),
    user: dict = Depends(get_current_user),
) -> Response:
    file_path = _stored_file(doc_id, user)
    total = await run_in_threadpool(page_count, file_path)
    if page < 1 or page > total:
        raise HTTPException(status_code=404, detail="Página não encontrada.")
    content = await run_in_threadpool(render_page_png, file_path, page, dpi)
    return Response(
        content=content,
        media_type="image/png",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents/{doc_id}/locate")
async def locate(
    doc_id: str,
    text: str = Query(min_length=1, max_length=600),
    user: dict = Depends(get_current_user),
) -> dict:
    """Informa onde, no arquivo original, aparece o texto de um valor extraído."""
    file_path = _stored_file(doc_id, user)
    return await run_in_threadpool(locate_text, file_path, text)
