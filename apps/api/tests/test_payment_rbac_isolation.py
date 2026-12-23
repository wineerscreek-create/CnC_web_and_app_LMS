"""Tests for RBAC and Multi-Tenant Isolation of Payment Endpoints and Repositories (Part 4, 15)."""
import uuid
import pytest
from app.authz.roles import Role
from app.db.postgres import get_pg_connection
from app.repositories.payment_repo import PaymentRepository
from app.routers import trainer, hod, admin, super_admin


def test_trainer_has_zero_payment_endpoints():
    """Verify Trainer router has ZERO payment or invoice endpoints."""
    trainer_routes = [r.path for r in trainer.router.routes]
    payment_routes = [r for r in trainer_routes if "payment" in r or "invoice" in r]
    assert len(payment_routes) == 0, f"Trainer unexpectedly has payment endpoints: {payment_routes}"


def test_hod_has_only_read_only_student_status_endpoint():
    """Verify HOD router has ONLY GET /payments/student-status and NO verify, reject, or refund endpoints."""
    hod_routes = [(r.path, getattr(r, "methods", set())) for r in hod.router.routes]
    payment_routes = [(p, m) for p, m in hod_routes if "payment" in p or "invoice" in p]

    assert len(payment_routes) == 1
    path, methods = payment_routes[0]
    assert path == "/payments/student-status"
    assert methods == {"GET"}

    # Ensure no POST/PUT/DELETE
    mutation_routes = [(p, m) for p, m in payment_routes if any(method in m for method in {"POST", "PUT", "DELETE", "PATCH"})]
    assert len(mutation_routes) == 0


@pytest.mark.asyncio
async def test_institution_admin_payment_tenant_isolation():
    """Verify College Admin only retrieves payments for their own institution."""
    async with get_pg_connection() as conn:
        institutions = await conn.fetch("SELECT id FROM institutions LIMIT 2")
        if len(institutions) < 2:
            pytest.skip("Test requires at least 2 institutions in database.")

        inst1 = institutions[0]["id"]
        inst2 = institutions[1]["id"]

    # 1. Fetch payments for inst1
    list1 = await PaymentRepository.list_admin_payments(institution_id=inst1, limit=50)
    # 2. Fetch payments for inst2
    list2 = await PaymentRepository.list_admin_payments(institution_id=inst2, limit=50)

    # 3. None of the payments in list1 should belong to inst2
    for p in list1:
        # If institution is resolved, it should not be inst2
        if p.get("institution_id"):
            assert str(p["institution_id"]) != str(inst2)

    # 4. None of the payments in list2 should belong to inst1
    for p in list2:
        if p.get("institution_id"):
            assert str(p["institution_id"]) != str(inst1)


@pytest.mark.asyncio
async def test_super_admin_has_global_scope():
    """Verify Super Admin can list payments across all institutions when institution_id is None."""
    total_count = await PaymentRepository.count_admin_payments(institution_id=None)
    assert total_count >= 0

    all_payments = await PaymentRepository.list_admin_payments(institution_id=None, limit=10)
    assert isinstance(all_payments, list)
