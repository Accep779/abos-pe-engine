"""
Leads API tests for the Sales Agent API.

Tests:
- List leads (pagination, filtering, search)
- Create lead (success, validation)
- Get lead (success, not found, unauthorized)
- Update lead (success, partial update)
- Delete lead (soft delete)
- Lead notes (add, list)
- Lead activities (list)
- Lead stats (overview)
- Multi-tenant isolation
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient


class TestListLeads:
    """Test listing leads with filtering and pagination."""

    @pytest.mark.asyncio
    async def test_list_leads_success(self, authorized_client: AsyncClient, multiple_leads):
        """Test listing all leads."""
        response = await authorized_client.get("/api/leads")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 5

    @pytest.mark.asyncio
    async def test_list_leads_pagination(self, authorized_client: AsyncClient, multiple_leads):
        """Test lead pagination."""
        # Get first 2 leads
        response = await authorized_client.get("/api/leads?limit=2&offset=0")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

        # Get next 2 leads
        response = await authorized_client.get("/api/leads?limit=2&offset=2")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2

    @pytest.mark.asyncio
    async def test_list_leads_filter_by_status(self, authorized_client: AsyncClient, multiple_leads):
        """Test filtering leads by status."""
        response = await authorized_client.get("/api/leads?status=new")
        assert response.status_code == 200
        data = response.json()
        assert all(lead["status"] == "new" for lead in data)

    @pytest.mark.asyncio
    async def test_list_leads_filter_by_temperature(self, authorized_client: AsyncClient, multiple_leads):
        """Test filtering leads by temperature."""
        response = await authorized_client.get("/api/leads?temperature=hot")
        assert response.status_code == 200
        data = response.json()
        assert all(lead["temperature"] == "hot" for lead in data)

    @pytest.mark.asyncio
    async def test_list_leads_filter_by_source(self, authorized_client: AsyncClient, multiple_leads):
        """Test filtering leads by source."""
        response = await authorized_client.get("/api/leads?source=outbound")
        assert response.status_code == 200
        data = response.json()
        assert all(lead["source"] == "outbound" for lead in data)

    @pytest.mark.asyncio
    async def test_list_leads_search(self, authorized_client: AsyncClient, multiple_leads):
        """Test searching leads."""
        response = await authorized_client.get("/api/leads?search=Lead 1")
        assert response.status_code == 200
        data = response.json()
        # Should find Lead 1, Lead 10, etc.
        assert len(data) >= 1

    @pytest.mark.asyncio
    async def test_list_leads_filter_by_assigned_to(self, authorized_client: AsyncClient, test_lead):
        """Test filtering leads by assigned user."""
        response = await authorized_client.get(f"/api/leads?assigned_to={test_lead.assigned_to}")
        assert response.status_code == 200
        data = response.json()
        assert all(lead["assigned_to"] == test_lead.assigned_to for lead in data)

    @pytest.mark.asyncio
    async def test_list_leads_no_auth(self, client: AsyncClient):
        """Test listing leads without authentication."""
        response = await client.get("/api/leads")
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_list_leads_isolation(self, authorized_client: AsyncClient, test_lead_other_org):
        """Test that leads from other organizations are not visible."""
        response = await authorized_client.get("/api/leads")
        assert response.status_code == 200
        data = response.json()
        # Should not see the lead from other org
        lead_ids = [lead["id"] for lead in data]
        assert test_lead_other_org.id not in lead_ids

    @pytest.mark.asyncio
    async def test_list_leads_pagination_limits(self, authorized_client: AsyncClient):
        """Test pagination limits."""
        # Test max limit
        response = await authorized_client.get("/api/leads?limit=200")
        assert response.status_code == 422  # Validation error

        # Test invalid offset
        response = await authorized_client.get("/api/leads?offset=-1")
        assert response.status_code == 422  # Validation error


class TestCreateLead:
    """Test creating new leads."""

    @pytest.mark.asyncio
    async def test_create_lead_success(self, authorized_client: AsyncClient):
        """Test creating a lead successfully."""
        response = await authorized_client.post(
            "/api/leads",
            json={
                "name": "New Lead",
                "phone": "+15551234567",
                "email": "newlead@example.com",
                "company": "New Company",
                "title": "Manager",
                "source": "outbound",
                "custom_fields": {"industry": "Technology"}
            }
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "New Lead"
        assert data["phone"] == "+15551234567"
        assert data["email"] == "newlead@example.com"
        assert data["status"] == "new"
        assert data["temperature"] == "warm"  # Default temperature

    @pytest.mark.asyncio
    async def test_create_lead_minimal(self, authorized_client: AsyncClient):
        """Test creating a lead with minimal fields."""
        response = await authorized_client.post(
            "/api/leads",
            json={
                "name": "Minimal Lead",
                "phone": "+15559876543",
            }
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Minimal Lead"
        assert data["status"] == "new"

    @pytest.mark.asyncio
    async def test_create_lead_missing_name(self, authorized_client: AsyncClient):
        """Test creating a lead without name."""
        response = await authorized_client.post(
            "/api/leads",
            json={
                "phone": "+15551234567",
            }
        )
        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_create_lead_missing_phone(self, authorized_client: AsyncClient):
        """Test creating a lead without phone."""
        response = await authorized_client.post(
            "/api/leads",
            json={
                "name": "No Phone",
            }
        )
        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_create_lead_invalid_email(self, authorized_client: AsyncClient):
        """Test creating a lead with invalid email."""
        response = await authorized_client.post(
            "/api/leads",
            json={
                "name": "Invalid Email",
                "phone": "+15551234567",
                "email": "not-an-email",
            }
        )
        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_create_lead_no_auth(self, client: AsyncClient):
        """Test creating a lead without authentication."""
        response = await client.post(
            "/api/leads",
            json={
                "name": "No Auth Lead",
                "phone": "+15551234567",
            }
        )
        assert response.status_code == 403


class TestGetLead:
    """Test getting a single lead."""

    @pytest.mark.asyncio
    async def test_get_lead_success(self, authorized_client: AsyncClient, test_lead):
        """Test getting a lead by ID."""
        response = await authorized_client.get(f"/api/leads/{test_lead.id}")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == test_lead.id
        assert data["name"] == test_lead.name
        assert data["phone"] == test_lead.phone

    @pytest.mark.asyncio
    async def test_get_lead_not_found(self, authorized_client: AsyncClient):
        """Test getting a non-existent lead."""
        response = await authorized_client.get("/api/leads/non-existent-id")
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_get_lead_other_org(self, authorized_client: AsyncClient, test_lead_other_org):
        """Test getting a lead from another organization."""
        response = await authorized_client.get(f"/api/leads/{test_lead_other_org.id}")
        assert response.status_code == 404  # Should not find it

    @pytest.mark.asyncio
    async def test_get_lead_no_auth(self, client: AsyncClient, test_lead):
        """Test getting a lead without authentication."""
        response = await client.get(f"/api/leads/{test_lead.id}")
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_get_lead_deleted(self, authorized_client: AsyncClient, test_lead):
        """Test getting a deleted lead."""
        # First delete the lead
        await authorized_client.delete(f"/api/leads/{test_lead.id}")

        # Try to get it
        response = await authorized_client.get(f"/api/leads/{test_lead.id}")
        assert response.status_code == 404


class TestUpdateLead:
    """Test updating leads."""

    @pytest.mark.asyncio
    async def test_update_lead_success(self, authorized_client: AsyncClient, test_lead):
        """Test updating a lead."""
        response = await authorized_client.patch(
            f"/api/leads/{test_lead.id}",
            json={
                "name": "Updated Lead Name",
                "status": "contacted",
                "score": 75,
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Lead Name"
        assert data["status"] == "contacted"
        assert data["score"] == 75
        assert data["temperature"] == "warm"  # Recalculated

    @pytest.mark.asyncio
    async def test_update_lead_partial(self, authorized_client: AsyncClient, test_lead):
        """Test partial update of a lead."""
        response = await authorized_client.patch(
            f"/api/leads/{test_lead.id}",
            json={
                "company": "Updated Company",
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["company"] == "Updated Company"
        # Other fields should remain unchanged
        assert data["name"] == test_lead.name

    @pytest.mark.asyncio
    async def test_update_lead_temperature_recalculation(self, authorized_client: AsyncClient, test_lead):
        """Test that temperature is recalculated on score update."""
        # Update score to make it hot
        response = await authorized_client.patch(
            f"/api/leads/{test_lead.id}",
            json={
                "score": 85,
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["temperature"] == "hot"

    @pytest.mark.asyncio
    async def test_update_lead_not_found(self, authorized_client: AsyncClient):
        """Test updating a non-existent lead."""
        response = await authorized_client.patch(
            "/api/leads/non-existent-id",
            json={
                "name": "Updated Name",
            }
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_update_lead_other_org(self, authorized_client: AsyncClient, test_lead_other_org):
        """Test updating a lead from another organization."""
        response = await authorized_client.patch(
            f"/api/leads/{test_lead_other_org.id}",
            json={
                "name": "Should Not Update",
            }
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_update_lead_invalid_email(self, authorized_client: AsyncClient, test_lead):
        """Test updating a lead with invalid email."""
        response = await authorized_client.patch(
            f"/api/leads/{test_lead.id}",
            json={
                "email": "not-an-email",
            }
        )
        assert response.status_code == 422


class TestDeleteLead:
    """Test deleting leads (soft delete)."""

    @pytest.mark.asyncio
    async def test_delete_lead_success(self, authorized_client: AsyncClient, test_lead):
        """Test deleting a lead."""
        response = await authorized_client.delete(f"/api/leads/{test_lead.id}")
        assert response.status_code == 200
        assert response.json()["status"] == "success"

    @pytest.mark.asyncio
    async def test_delete_lead_not_found(self, authorized_client: AsyncClient):
        """Test deleting a non-existent lead."""
        response = await authorized_client.delete("/api/leads/non-existent-id")
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_delete_lead_other_org(self, authorized_client: AsyncClient, test_lead_other_org):
        """Test deleting a lead from another organization."""
        response = await authorized_client.delete(f"/api/leads/{test_lead_other_org.id}")
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_delete_lead_already_deleted(self, authorized_client: AsyncClient, test_lead):
        """Test deleting an already deleted lead."""
        # First delete
        await authorized_client.delete(f"/api/leads/{test_lead.id}")

        # Try to delete again
        response = await authorized_client.delete(f"/api/leads/{test_lead.id}")
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_deleted_lead_not_in_list(self, authorized_client: AsyncClient, test_lead):
        """Test that deleted leads are not in the list."""
        # Delete the lead
        await authorized_client.delete(f"/api/leads/{test_lead.id}")

        # Get leads list
        response = await authorized_client.get("/api/leads")
        assert response.status_code == 200
        data = response.json()
        lead_ids = [lead["id"] for lead in data]
        assert test_lead.id not in lead_ids


class TestLeadNotes:
    """Test lead notes functionality."""

    @pytest.mark.asyncio
    async def test_add_note_success(self, authorized_client: AsyncClient, test_lead):
        """Test adding a note to a lead."""
        response = await authorized_client.post(
            f"/api/leads/{test_lead.id}/notes",
            json={
                "content": "Test note content",
                "note_type": "call"
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert "note_id" in data

    @pytest.mark.asyncio
    async def test_add_note_lead_not_found(self, authorized_client: AsyncClient):
        """Test adding a note to non-existent lead."""
        response = await authorized_client.post(
            "/api/leads/non-existent-id/notes",
            json={
                "content": "Test note",
                "note_type": "call"
            }
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_add_note_lead_other_org(self, authorized_client: AsyncClient, test_lead_other_org):
        """Test adding a note to lead from other org."""
        response = await authorized_client.post(
            f"/api/leads/{test_lead_other_org.id}/notes",
            json={
                "content": "Test note",
                "note_type": "call"
            }
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_add_note_missing_content(self, authorized_client: AsyncClient, test_lead):
        """Test adding a note without content."""
        response = await authorized_client.post(
            f"/api/leads/{test_lead.id}/notes",
            json={
                "note_type": "call"
            }
        )
        assert response.status_code == 422  # Validation error


class TestLeadActivities:
    """Test lead activities functionality."""

    @pytest.mark.asyncio
    async def test_get_activities_success(self, authorized_client: AsyncClient, test_lead):
        """Test getting lead activities."""
        response = await authorized_client.get(f"/api/leads/{test_lead.id}/activities")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

    @pytest.mark.asyncio
    async def test_get_activities_lead_not_found(self, authorized_client: AsyncClient):
        """Test getting activities for non-existent lead."""
        response = await authorized_client.get("/api/leads/non-existent-id/activities")
        assert response.status_code == 200  # Returns empty list

    @pytest.mark.asyncio
    async def test_get_activities_lead_other_org(self, authorized_client: AsyncClient, test_lead_other_org):
        """Test getting activities for lead from other org."""
        response = await authorized_client.get(f"/api/leads/{test_lead_other_org.id}/activities")
        assert response.status_code == 200  # Returns empty list


class TestLeadStats:
    """Test lead statistics functionality."""

    @pytest.mark.asyncio
    async def test_get_lead_stats_success(self, authorized_client: AsyncClient, multiple_leads):
        """Test getting lead statistics."""
        response = await authorized_client.get("/api/leads/stats/overview")
        assert response.status_code == 200
        data = response.json()
        assert "total_leads" in data
        assert "by_status" in data
        assert "by_temperature" in data
        assert data["total_leads"] == 5

    @pytest.mark.asyncio
    async def test_get_lead_stats_no_auth(self, client: AsyncClient):
        """Test getting lead statistics without auth."""
        response = await client.get("/api/leads/stats/overview")
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_get_lead_stats_isolation(self, authorized_client: AsyncClient, test_lead_other_org):
        """Test that stats only include current tenant's leads."""
        response = await authorized_client.get("/api/leads/stats/overview")
        assert response.status_code == 200
        data = response.json()
        # Should not include the lead from other org
        assert data["total_leads"] == 0  # Assuming no leads in authorized_client's org


class TestLeadMultiTenancy:
    """Test multi-tenant isolation for leads."""

    @pytest.mark.asyncio
    async def test_leads_isolated_by_organization(
        self,
        authorized_client: AsyncClient,
        other_org_client: AsyncClient,
        test_lead,
        test_lead_other_org
    ):
        """Test that leads are properly isolated by organization."""
        # Get leads for first organization
        response1 = await authorized_client.get("/api/leads")
        data1 = response1.json()
        lead_ids1 = {lead["id"] for lead in data1}

        # Get leads for second organization
        response2 = await other_org_client.get("/api/leads")
        data2 = response2.json()
        lead_ids2 = {lead["id"] for lead in data2}

        # Should have no overlap
        assert not lead_ids1.intersection(lead_ids2)
        assert test_lead.id in lead_ids1
        assert test_lead_other_org.id in lead_ids2

    @pytest.mark.asyncio
    async def test_cross_org_access_denied(
        self,
        authorized_client: AsyncClient,
        test_lead_other_org
    ):
        """Test that cross-organization access is denied."""
        # Try to access lead from other org
        response = await authorized_client.get(f"/api/leads/{test_lead_other_org.id}")
        assert response.status_code == 404

        # Try to update lead from other org
        response = await authorized_client.patch(
            f"/api/leads/{test_lead_other_org.id}",
            json={"name": "Hacked"}
        )
        assert response.status_code == 404

        # Try to delete lead from other org
        response = await authorized_client.delete(f"/api/leads/{test_lead_other_org.id}")
        assert response.status_code == 404
