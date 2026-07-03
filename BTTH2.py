from fastapi import FastAPI, HTTPException, Query, Path
from pydantic import BaseModel, Field
from typing import List, Optional
from enum import Enum
from datetime import date
import re

app = FastAPI(title="IT Asset Management API")


class AssetStatus(str, Enum):
    READY = "READY"
    ALLOCATED = "ALLOCATED"
    REPAIRING = "REPAIRING"
    SCRAPPED = "SCRAPPED"


assets_db = [
    {
        "id": 1,
        "serial_number": "SN-MAC-01",
        "model": "MacBook Pro M3",
        "stock_available": 5,
        "status": "READY",
    },
    {
        "id": 2,
        "serial_number": "SN-DELL-02",
        "model": "Dell UltraSharp 27",
        "stock_available": 10,
        "status": "READY",
    },
    {
        "id": 3,
        "serial_number": "SN-THINK-03",
        "model": "ThinkPad X1 Carbon",
        "stock_available": 0,
        "status": "REPAIRING",
    },
]

allocations_db = [
    {
        "id": 1,
        "asset_id": 1,
        "employee_email": "dev.nguyen@company.com",
        "allocated_quantity": 1,
        "start_date": "2026-07-01",
        "duration_months": 12,
    }
]


class AssetBase(BaseModel):
    serial_number: str
    model: str = Field(..., min_length=2, max_length=255)
    stock_available: int = Field(..., ge=0)
    status: AssetStatus


class Asset(AssetBase):
    id: int


class AllocationBase(BaseModel):
    asset_id: int
    # Kiểm tra email hợp lệ bằng Regex Pattern chuẩn
    employee_email: str = Field(
        ..., pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    )
    allocated_quantity: int = Field(..., gt=0)
    start_date: date
    duration_months: int = Field(..., ge=1, le=12)


class Allocation(AllocationBase):
    id: int


@app.post("/assets", response_model=Asset, status_code=201)
def create_asset(asset: AssetBase):
    # Kiểm tra duy nhất serial_number
    if any(a["serial_number"] == asset.serial_number for a in assets_db):
        raise HTTPException(status_code=400, detail="Serial number already exists")

    new_id = max([a["id"] for a in assets_db], default=0) + 1
    new_asset = asset.model_dump()
    new_asset["id"] = new_id
    assets_db.append(new_asset)
    return new_asset


@app.get("/assets", response_model=List[Asset])
def get_assets(
    keyword: Optional[str] = Query(
        None, description="Search by serial_number or model"
    ),
    status: Optional[AssetStatus] = Query(None, description="Filter by status"),
    min_stock: Optional[int] = Query(None, ge=0, description="Minimum stock available"),
):
    results = assets_db

    # 1. Lọc theo Keyword (Sử dụng Regex không phân biệt hoa thường)
    if keyword:
        pattern = re.compile(keyword, re.IGNORECASE)
        results = [
            a
            for a in results
            if pattern.search(a["serial_number"]) or pattern.search(a["model"])
        ]

    # 2. Lọc theo Status
    if status:
        results = [a for a in results if a["status"] == status]

    # 3. Lọc theo Stock tối thiểu
    if min_stock is not None:
        results = [a for a in results if a["stock_available"] >= min_stock]

    return results


@app.get("/assets/{asset_id}", response_model=Asset)
def get_asset(asset_id: int):
    asset = next((a for a in assets_db if a["id"] == asset_id), None)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return asset


@app.put("/assets/{asset_id}", response_model=Asset)
def update_asset(asset_id: int, asset_update: AssetBase):
    asset_idx = next(
        (index for (index, d) in enumerate(assets_db) if d["id"] == asset_id), None
    )
    if asset_idx is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    # Kiểm tra trùng lặp serial_number với thiết bị khác
    if any(
        a["serial_number"] == asset_update.serial_number and a["id"] != asset_id
        for a in assets_db
    ):
        raise HTTPException(status_code=400, detail="Serial number already exists")

    updated_data = asset_update.model_dump()
    updated_data["id"] = asset_id
    assets_db[asset_idx] = updated_data
    return updated_data


@app.delete("/assets/{asset_id}", status_code=204)
def delete_asset(asset_id: int):
    asset_idx = next(
        (index for (index, d) in enumerate(assets_db) if d["id"] == asset_id), None
    )
    if asset_idx is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    assets_db.pop(asset_idx)
    return


@app.post("/allocations", response_model=Allocation, status_code=201)
def create_allocation(allocation: AllocationBase):
    # 1. Kiểm tra tồn tại asset_id
    asset_idx = next(
        (
            index
            for (index, d) in enumerate(assets_db)
            if d["id"] == allocation.asset_id
        ),
        None,
    )
    if asset_idx is None:
        raise HTTPException(status_code=404, detail="Asset not found")

    asset = assets_db[asset_idx]

    # 2. Kiểm tra trạng thái thiết bị
    if asset["status"] != AssetStatus.READY:
        raise HTTPException(
            status_code=400,
            detail=f"Asset is not ready for allocation. Current status: {asset['status']}",
        )

    # 3. Kiểm tra tồn kho khả dụng
    if allocation.allocated_quantity > asset["stock_available"]:
        raise HTTPException(
            status_code=400, detail="Allocated quantity exceeds available stock"
        )

    # 4. Xử lý nghiệp vụ: Trừ tồn kho
    asset["stock_available"] -= allocation.allocated_quantity

    # (Tuỳ chọn) Nếu xuất hết kho, chuyển trạng thái sang ALLOCATED
    if asset["stock_available"] == 0:
        asset["status"] = AssetStatus.ALLOCATED

    # 5. Lưu lịch sử cấp phát
    new_id = max([a["id"] for a in allocations_db], default=0) + 1
    new_allocation = allocation.model_dump()
    new_allocation["id"] = new_id
    # Chuyển đổi date object sang string cho JSON
    new_allocation["start_date"] = new_allocation["start_date"].isoformat()

    allocations_db.append(new_allocation)
    return new_allocation


@app.get("/allocations", response_model=List[Allocation])
def get_allocations():
    return allocations_db
