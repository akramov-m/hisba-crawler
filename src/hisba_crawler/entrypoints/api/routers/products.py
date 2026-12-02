from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status

from hisba_crawler.entrypoints.api.deps import ContainerDep
from hisba_crawler.entrypoints.api.schemas import ErrorOut, ProductOut, ProductPage

router = APIRouter(prefix="/products", tags=["products"])

NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorOut, "description": "Product not found"}
}


@router.get("", response_model=ProductPage, summary="List stored products")
async def list_products(
    container: ContainerDep,
    site: str | None = None,
    q: Annotated[str | None, Query(description="Case-insensitive search in name")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProductPage:
    page = await container.queries.list_products(site=site, search=q, limit=limit, offset=offset)
    return ProductPage(
        items=[ProductOut.model_validate(row) for row in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.get("/{product_id}", response_model=ProductOut, responses=NOT_FOUND)
async def get_product(container: ContainerDep, product_id: int) -> ProductOut:
    row = await container.queries.get_product(product_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "product not found")
    return ProductOut.model_validate(row)
