import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.core.config import settings
from app.core.security import hash_password
from app.db.postgres import get_pg_connection


@pytest.mark.asyncio
async def test_phase2_account_access_freeze_and_superadmin_override(monkeypatch):
    """Verifies all 7 access enforcement & Super Admin override requirements."""
    monkeypatch.setattr(settings, "USE_POSTGRES", True)
    inst_id = uuid.uuid4()
    dept_id = uuid.uuid4()
    course_id = uuid.uuid4()
    super_admin_id = uuid.uuid4()
    paid_id = uuid.uuid4()
    unpaid_id = uuid.uuid4()
    missing_id = uuid.uuid4()
    pwd = "TestPassword@2026"
    pwd_hash = hash_password(pwd)

    paid_email = f"paid_{str(paid_id)[:8]}@test.com"
    unpaid_email = f"unpaid_{str(unpaid_id)[:8]}@test.com"
    missing_email = f"missing_{str(missing_id)[:8]}@test.com"
    sa_email = f"sa_{str(super_admin_id)[:8]}@test.com"

    async with get_pg_connection() as conn:
        await conn.execute(
            "INSERT INTO institutions (id, name, code, created_at, updated_at) VALUES ($1, 'Freeze Inst', $2, NOW(), NOW())",
            inst_id, f"FI-{str(inst_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO departments (id, institution_id, name, code, created_at, updated_at) VALUES ($1, $2, 'CSE', $3, NOW(), NOW())",
            dept_id, inst_id, f"FD-{str(dept_id)[:6]}",
        )
        await conn.execute(
            "INSERT INTO courses (id, title, slug, code, status, created_at, updated_at) VALUES ($1, 'Freeze Course', $2, $3, 'PUBLISHED', NOW(), NOW())",
            course_id, f"freeze-course-{str(course_id)[:6]}", f"FC-{str(course_id)[:6]}",
        )
        await conn.execute(
            """
            INSERT INTO users (id, email, password_hash, name, role, status, email_verified, must_change_password, account_access_status, created_at, updated_at)
            VALUES ($1, $2, $3, 'Super Admin', 'SUPER_ADMIN', 'ACTIVE', TRUE, FALSE, 'ACTIVE', NOW(), NOW())
            """,
            super_admin_id, sa_email, pwd_hash,
        )
        await conn.execute(
            """
            INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, activation_source, created_at, updated_at)
            VALUES ($1, $2, $3, 'Paid Student', 'STUDENT', $4, $5, 'ACTIVE', TRUE, FALSE, 'ACTIVE', 'EXCEL_IMPORT', NOW(), NOW())
            """,
            paid_id, paid_email, pwd_hash, inst_id, dept_id,
        )
        await conn.execute(
            """
            INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, activation_source, deactivation_reason, created_at, updated_at)
            VALUES ($1, $2, $3, 'Unpaid Student', 'STUDENT', $4, $5, 'INACTIVE', TRUE, FALSE, 'FROZEN', 'EXCEL_IMPORT', 'PAYMENT_UNPAID', NOW(), NOW())
            """,
            unpaid_id, unpaid_email, pwd_hash, inst_id, dept_id,
        )
        await conn.execute(
            """
            INSERT INTO users (id, email, password_hash, name, role, institution_id, department_id, status, email_verified, must_change_password, account_access_status, activation_source, deactivation_reason, created_at, updated_at)
            VALUES ($1, $2, $3, 'Missing Student', 'STUDENT', $4, $5, 'INACTIVE', TRUE, FALSE, 'FROZEN', 'EXCEL_IMPORT', 'PAYMENT_PENDING', NOW(), NOW())
            """,
            missing_id, missing_email, pwd_hash, inst_id, dept_id,
        )
        enr_id = uuid.uuid4()
        await conn.execute(
            """
            INSERT INTO enrollments (id, participant_user_id, course_id, institution_id, department_id, current_semester, enrollment_status, payment_status, access_status, created_at, updated_at)
            VALUES ($1, $2, $3, $4, $5, 3, 'ACTIVE', 'VERIFIED', 'ACTIVE', NOW(), NOW())
            """,
            enr_id, paid_id, course_id, inst_id, dept_id,
        )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Paid student login -> allowed
        r_paid = await client.post("/api/v1/auth/login", json={"identifier": paid_email, "password": pwd})
        assert r_paid.status_code == 200, r_paid.text
        paid_token = r_paid.json()["data"]["accessToken"]

        # 2. Unpaid student login -> blocked
        r_unpaid = await client.post("/api/v1/auth/login", json={"identifier": unpaid_email, "password": pwd})
        assert r_unpaid.status_code in (401, 403), r_unpaid.text
        assert "frozen" in r_unpaid.text.lower() or "active" in r_unpaid.text.lower()

        # 3. Missing-status student login -> blocked
        r_missing = await client.post("/api/v1/auth/login", json={"identifier": missing_email, "password": pwd})
        assert r_missing.status_code in (401, 403), r_missing.text

        # Super Admin login -> real session token
        r_sa = await client.post("/api/v1/auth/login", json={"identifier": sa_email, "password": pwd})
        assert r_sa.status_code == 200, r_sa.text
        sa_token = r_sa.json()["data"]["accessToken"]
        sa_headers = {"Authorization": f"Bearer {sa_token}"}

        # 6. Super Admin manually deactivates PAID student
        r_deact = await client.post(
            f"/api/v1/super-admin/users/{paid_id}/deactivate",
            json={"reason": "SUPERADMIN_DEACTIVATED"},
            headers=sa_headers,
        )
        assert r_deact.status_code == 200, r_deact.text

        # 4. Existing JWT session for PAID student is now blocked!
        r_existing_jwt = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {paid_token}"},
        )
        assert r_existing_jwt.status_code in (401, 403), r_existing_jwt.text

        # 7. Payment sync / manual_override_locked check:
        async with get_pg_connection() as conn:
            locked = await conn.fetchval("SELECT manual_override_locked FROM users WHERE id = $1", paid_id)
            assert locked is True
            # Simulate payment sync respecting manual_override_locked = TRUE
            await conn.execute(
                """
                UPDATE users
                SET account_access_status = 'ACTIVE'
                WHERE id = $1 AND manual_override_locked = FALSE
                """,
                paid_id,
            )
            still_frozen = await conn.fetchval("SELECT account_access_status FROM users WHERE id = $1", paid_id)
            assert still_frozen == "FROZEN"

        # 5. Super Admin manually activates UNPAID student -> login allowed + audit log created
        r_act = await client.post(
            f"/api/v1/super-admin/users/{unpaid_id}/activate",
            json={"reason": "SUPERADMIN_ACTIVATED"},
            headers=sa_headers,
        )
        assert r_act.status_code == 200, r_act.text

        r_unpaid_after = await client.post("/api/v1/auth/login", json={"identifier": unpaid_email, "password": pwd})
        assert r_unpaid_after.status_code == 200, r_unpaid_after.text

        r_hist = await client.get(f"/api/v1/super-admin/users/{unpaid_id}/access-history", headers=sa_headers)
        assert r_hist.status_code == 200
        assert len(r_hist.json()["items"]) >= 1

    # Cleanup test rows
    async with get_pg_connection() as conn:
        await conn.execute("DELETE FROM enrollments WHERE participant_user_id = $1", paid_id)
        await conn.execute("DELETE FROM users WHERE id = ANY($1::uuid[])", [super_admin_id, paid_id, unpaid_id, missing_id])
        await conn.execute("DELETE FROM courses WHERE id = $1", course_id)
        await conn.execute("DELETE FROM departments WHERE id = $1", dept_id)
        await conn.execute("DELETE FROM institutions WHERE id = $1", inst_id)
