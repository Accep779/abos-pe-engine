"""
Calls API tests for the Sales Agent API.

Tests:
- Start call (success, validation, invalid lead)
- Get call status
- Update call status
- List calls
- Call outcomes
- Multi-tenant isolation
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient


class TestStartCall:
    """Test starting calls."""

    @pytest.mark.asyncio
    async def test_start_call_success(self, authorized_client: AsyncClient, test_lead):
        """Test starting a call successfully."""
        response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "campaign_id": None,
                "notes": "Test call notes"
            }
        )
        assert response.status_code in [200, 201]
        data = response.json()
        assert data["status"] in ["initiated", "queued", "scheduled"]
        assert "call_id" in data

    @pytest.mark.asyncio
    async def test_start_call_lead_not_found(self, authorized_client: AsyncClient):
        """Test starting a call for non-existent lead."""
        response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": "non-existent-id",
                "notes": "Test call"
            }
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_start_call_cross_org(self, authorized_client: AsyncClient, test_lead_other_org):
        """Test starting a call for lead from other organization."""
        response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead_other_org.id,
                "notes": "Test call"
            }
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_start_call_no_auth(self, client: AsyncClient, test_lead):
        """Test starting a call without authentication."""
        response = await client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "notes": "Test call"
            }
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_start_call_missing_lead_id(self, authorized_client: AsyncClient):
        """Test starting a call without lead_id."""
        response = await authorized_client.post(
            "/api/calls",
            json={
                "notes": "Test call"
            }
        )
        assert response.status_code == 422


class TestGetCallStatus:
    """Test getting call status."""

    @pytest.mark.asyncio
    async def test_get_call_status_success(self, authorized_client: AsyncClient, test_lead):
        """Test getting call status."""
        # First start a call
        start_response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "notes": "Test call"
            }
        )
        call_id = start_response.json().get("call_id")

        # Get call status
        response = await authorized_client.get(f"/api/calls/{call_id}")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "lead_id" in data

    @pytest.mark.asyncio
    async def test_get_call_status_not_found(self, authorized_client: AsyncClient):
        """Test getting status for non-existent call."""
        response = await authorized_client.get("/api/calls/non-existent-id")
        assert response.status_code == 404


class TestUpdateCallStatus:
    """Test updating call status."""

    @pytest.mark.asyncio
    async def test_update_call_status_success(self, authorized_client: AsyncClient, test_lead):
        """Test updating call status."""
        # First start a call
        start_response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "notes": "Test call"
            }
        )
        call_id = start_response.json().get("call_id")

        # Update call status
        response = await authorized_client.patch(
            f"/api/calls/{call_id}",
            json={
                "status": "completed",
                "outcome": "qualified",
                "duration": 120,
                "notes": "Call completed successfully"
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"

    @pytest.mark.asyncio
    async def test_update_call_status_invalid_status(self, authorized_client: AsyncClient, test_lead):
        """Test updating call with invalid status."""
        # First start a call
        start_response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "notes": "Test call"
            }
        )
        call_id = start_response.json().get("call_id")

        # Update with invalid status
        response = await authorized_client.patch(
            f"/api/calls/{call_id}",
            json={
                "status": "invalid_status"
            }
        )
        assert response.status_code == 422


class TestListCalls:
    """Test listing calls."""

    @pytest.mark.asyncio
    async def test_list_calls_success(self, authorized_client: AsyncClient):
        """Test listing calls."""
        response = await authorized_client.get("/api/calls")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

    @pytest.mark.asyncio
    async def test_list_calls_pagination(self, authorized_client: AsyncClient):
        """Test call pagination."""
        response = await authorized_client.get("/api/calls?limit=10&offset=0")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_list_calls_filter_by_status(self, authorized_client: AsyncClient):
        """Test filtering calls by status."""
        response = await authorized_client.get("/api/calls?status=completed")
        assert response.status_code == 200
        data = response.json()
        assert all(call["status"] == "completed" for call in data)


class TestCallOutcomes:
    """Test call outcomes."""

    @pytest.mark.asyncio
    async def test_call_outcome_qualified(self, authorized_client: AsyncClient, test_lead):
        """Test qualified call outcome."""
        # Start and complete a call with qualified outcome
        start_response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "notes": "Test call"
            }
        )
        call_id = start_response.json().get("call_id")

        # Update to qualified
        response = await authorized_client.patch(
            f"/api/calls/{call_id}",
            json={
                "status": "completed",
                "outcome": "qualified",
                "duration": 180
            }
        )
        assert response.status_code == 200
        # Lead should be updated
        lead_response = await authorized_client.get(f"/api/leads/{test_lead.id}")
        assert lead_response.json()["status"] == "qualified"

    @pytest.mark.asyncio
    async def test_call_outcome_disqualified(self, authorized_client: AsyncClient, test_lead):
        """Test disqualified call outcome."""
        # Start and complete a call with disqualified outcome
        start_response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "notes": "Test call"
            }
        )
        call_id = start_response.json().get("call_id")

        # Update to disqualified
        response = await authorized_client.patch(
            f"/api/calls/{call_id}",
            json={
                "status": "completed",
                "outcome": "disqualified",
                "duration": 60
            }
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_call_outcome_no_answer(self, authorized_client: AsyncClient, test_lead):
        """Test no-answer call outcome."""
        # Start and complete a call with no-answer outcome
        start_response = await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "notes": "Test call"
            }
        )
        call_id = start_response.json().get("call_id")

        # Update to no-answer
        response = await authorized_client.patch(
            f"/api/calls/{call_id}",
            json={
                "status": "completed",
                "outcome": "no_answer",
                "duration": 0
            }
        )
        assert response.status_code == 200


class TestCallMultiTenancy:
    """Test multi-tenant isolation for calls."""

    @pytest.mark.asyncio
    async def test_calls_isolated_by_organization(
        self,
        authorized_client: AsyncClient,
        other_org_client: AsyncClient,
        test_lead,
        test_lead_other_org
    ):
        """Test that calls are properly isolated by organization."""
        # Create a call in first organization
        await authorized_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead.id,
                "notes": "Call in org 1"
            }
        )

        # Create a call in second organization
        await other_org_client.post(
            "/api/calls",
            json={
                "lead_id": test_lead_other_org.id,
                "notes": "Call in org 2"
            }
        )

        # Get calls for first organization
        response1 = await authorized_client.get("/api/calls")
        data1 = response1.json()

        # Get calls for second organization
        response2 = await other_org_client.get("/api/calls")
        data2 = response2.json()

        # Should be isolated
        call_ids1 = {call.get("id") for call in data1}
        call_ids2 = {call.get("id") for call in data2}
        assert not call_ids1.intersection(call_ids2)
