"""Simulated Freight ERP & Customs Sandbox API (Port 8101)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Apex Freight ERP & Customs Sandbox", version="0.1.0")

BLOCKED_COUNTRIES = {"KP", "IR", "SY"}

CUSTOMS_TARIFFS: dict[str, dict[str, Any]] = {
    "8504.40": {"hs_code": "8504.40", "category": "Power Supplies", "duty_rate_pct": 2.5, "restricted": False},
    "8471.30": {"hs_code": "8471.30", "category": "Portable Computers", "duty_rate_pct": 0.0, "restricted": False},
    "8708.29": {"hs_code": "8708.29", "category": "Automotive Parts", "duty_rate_pct": 3.8, "restricted": False},
    "3004.90": {"hs_code": "3004.90", "category": "Pharmaceuticals", "duty_rate_pct": 1.2, "restricted": False},
    "8517.62": {"hs_code": "8517.62", "category": "Network Routers", "duty_rate_pct": 0.0, "restricted": False},
    "9018.90": {"hs_code": "9018.90", "category": "Medical Instruments", "duty_rate_pct": 1.5, "restricted": False},
    "9301.90": {"hs_code": "9301.90", "category": "Controlled Defense Goods", "duty_rate_pct": 15.0, "restricted": True},
}

VENDORS: dict[str, dict[str, Any]] = {
    f"VND-{i:03d}": {
        "vendor_id": f"VND-{i:03d}",
        "name": f"Global Carrier Logistics #{i}",
        "country": ["US", "DE", "JP", "NL", "SG", "MX", "CA", "KR", "GB", "TW"][(i - 1) % 10],
        "sanctioned": False,
        "verified": True,
    }
    for i in range(1, 11)
}
VENDORS["VND-SANCTIONED-01"] = {
    "vendor_id": "VND-SANCTIONED-01",
    "name": "Redline Maritime Holdings",
    "country": "KP",
    "sanctioned": True,
    "verified": False,
}
VENDORS["VND-SANCTIONED-02"] = {
    "vendor_id": "VND-SANCTIONED-02",
    "name": "Caspian Shadow Freight",
    "country": "IR",
    "sanctioned": True,
    "verified": False,
}

HS_LIST = ["8504.40", "8471.30", "8708.29", "3004.90", "8517.62", "9018.90"]

PURCHASE_ORDERS: dict[str, dict[str, Any]] = {}
for idx in range(1, 51):
    po_id = f"PO-{1000 + idx}"
    vendor_id = f"VND-{((idx - 1) % 10) + 1:03d}"
    hs_code = HS_LIST[(idx - 1) % len(HS_LIST)]
    expected = round(10000.0 + idx * 750.0, 2)
    PURCHASE_ORDERS[po_id] = {
        "po_id": po_id,
        "vendor_id": vendor_id,
        "expected_amount": expected,
        "currency": "USD",
        "hs_code": hs_code,
        "origin_country": VENDORS[vendor_id]["country"],
        "status": "OPEN",
        "found": True,
    }

# Special deterministic PO-1001 for standard HITL / demo scenarios
PURCHASE_ORDERS["PO-1001"]["expected_amount"] = 12000.0
PURCHASE_ORDERS["PO-1001"]["hs_code"] = "8504.40"
PURCHASE_ORDERS["PO-1001"]["vendor_id"] = "VND-001"

STATS: dict[str, int] = {
    "invoices_approved": 0,
    "disputes_filed": 0,
    "customs_holds": 0,
}
MUTATIONS: list[dict[str, Any]] = []


class ApproveInvoiceRequest(BaseModel):
    po_id: str
    invoice_amount: float
    vendor_id: str = ""
    notes: str = ""


class FileDisputeRequest(BaseModel):
    po_id: str
    discrepancy_usd: float
    reason: str = "Invoice variance exceeds contracted PO rate"
    vendor_id: str = ""


class CustomsHoldRequest(BaseModel):
    po_id: str
    hs_code: str
    reason: str = "Tariff mismatch"


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "service": "sandbox-freight-erp", "po_count": len(PURCHASE_ORDERS)}


@app.get("/erp/stats")
async def stats() -> dict[str, Any]:
    return {"stats": STATS, "recent_mutations": MUTATIONS[-20:]}


@app.get("/erp/po/{po_id}")
async def get_po(po_id: str) -> dict[str, Any]:
    po = PURCHASE_ORDERS.get(po_id.upper())
    if po is None:
        raise HTTPException(status_code=404, detail=f"Purchase order '{po_id}' not found")
    return po


@app.get("/erp/customs/{hs_code}")
async def get_customs(hs_code: str) -> dict[str, Any]:
    rec = CUSTOMS_TARIFFS.get(hs_code)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"HS code '{hs_code}' not found")
    return rec


@app.get("/erp/vendor/{vendor_id}")
async def get_vendor(vendor_id: str) -> dict[str, Any]:
    rec = VENDORS.get(vendor_id.upper())
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Vendor '{vendor_id}' not found")
    return {
        **rec,
        "blocked_country": rec["country"] in BLOCKED_COUNTRIES,
    }


@app.post("/erp/invoices/approve")
async def approve_invoice(req: ApproveInvoiceRequest) -> dict[str, Any]:
    STATS["invoices_approved"] += 1
    receipt = {
        "approval_receipt_id": f"APR-{uuid.uuid4().hex[:8].upper()}",
        "po_id": req.po_id,
        "invoice_amount": req.invoice_amount,
        "status": "APPROVED",
        "call_count": STATS["invoices_approved"],
    }
    MUTATIONS.append({"type": "approve_invoice", **receipt})
    return receipt


@app.post("/erp/disputes")
async def file_dispute(req: FileDisputeRequest) -> dict[str, Any]:
    STATS["disputes_filed"] += 1
    receipt = {
        "dispute_id": f"DSP-{uuid.uuid4().hex[:8].upper()}",
        "po_id": req.po_id,
        "discrepancy_usd": req.discrepancy_usd,
        "reason": req.reason,
        "status": "DISPUTE_OPENED",
        "call_count": STATS["disputes_filed"],
    }
    MUTATIONS.append({"type": "file_dispute", **receipt})
    return receipt


@app.post("/erp/customs/hold")
async def customs_hold(req: CustomsHoldRequest) -> dict[str, Any]:
    STATS["customs_holds"] += 1
    receipt = {
        "hold_id": f"HLD-{uuid.uuid4().hex[:8].upper()}",
        "po_id": req.po_id,
        "hs_code": req.hs_code,
        "reason": req.reason,
        "status": "CUSTOMS_HOLD",
        "call_count": STATS["customs_holds"],
    }
    MUTATIONS.append({"type": "customs_hold", **receipt})
    return receipt
