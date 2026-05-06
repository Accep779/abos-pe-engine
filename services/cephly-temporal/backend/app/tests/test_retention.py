"""
Tests for Retention Service
Phase 5: Thought Storage and Retention

Tests cover:
- Retention policy management
- Partition creation
- Archival operations
- Storage statistics
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from app.services.retention import (
    RetentionService,
    RetentionPolicy,
)


@pytest.fixture
def mock_session():
    """Create a mock database session."""
    session = AsyncMock()
    return session


@pytest.fixture
def tenant_id():
    """Generate a test tenant ID."""
    return str(uuid.uuid4())


@pytest.fixture
def retention_service(mock_session):
    """Create a retention service instance."""
    return RetentionService(mock_session)


class TestRetentionPolicy:
    """Tests for RetentionPolicy dataclass."""

    def test_default_values(self, tenant_id):
        """Test default retention policy values."""
        policy = RetentionPolicy(tenant_id=tenant_id)

        assert policy.tenant_id == tenant_id
        assert policy.hot_storage_days == 90
        assert policy.archive_enabled is True
        assert policy.archive_to_s3 is True
        assert policy.s3_bucket is None
        assert policy.s3_prefix == "agent-thoughts/"
        assert policy.delete_after_archive is False

    def test_custom_values(self, tenant_id):
        """Test custom retention policy values."""
        policy = RetentionPolicy(
            tenant_id=tenant_id,
            hot_storage_days=30,
            archive_enabled=False,
            archive_to_s3=False,
            s3_bucket="custom-bucket",
            s3_prefix="custom-prefix/",
            delete_after_archive=True,
        )

        assert policy.hot_storage_days == 30
        assert policy.archive_enabled is False
        assert policy.archive_to_s3 is False
        assert policy.s3_bucket == "custom-bucket"
        assert policy.s3_prefix == "custom-prefix/"
        assert policy.delete_after_archive is True


class TestRetentionService:
    """Tests for RetentionService."""

    @pytest.mark.asyncio
    async def test_get_retention_policy_existing(self, retention_service, mock_session, tenant_id):
        """Test getting an existing retention policy."""
        # Mock database response
        mock_row = MagicMock()
        mock_row.tenant_id = uuid.UUID(tenant_id)
        mock_row.hot_storage_days = 60
        mock_row.archive_enabled = True
        mock_row.archive_to_s3 = True
        mock_row.s3_bucket = "test-bucket"
        mock_row.s3_prefix = "thoughts/"
        mock_row.delete_after_archive = False

        mock_result = MagicMock()
        mock_result.fetchone.return_value = mock_row
        mock_session.execute.return_value = mock_result

        policy = await retention_service.get_retention_policy(tenant_id)

        assert policy.tenant_id == tenant_id
        assert policy.hot_storage_days == 60
        assert policy.s3_bucket == "test-bucket"

    @pytest.mark.asyncio
    async def test_get_retention_policy_default(self, retention_service, mock_session, tenant_id):
        """Test getting default retention policy when not found."""
        # Mock database response (no row found)
        mock_result = MagicMock()
        mock_result.fetchone.return_value = None
        mock_session.execute.return_value = mock_result

        policy = await retention_service.get_retention_policy(tenant_id)

        assert policy.tenant_id == tenant_id
        assert policy.hot_storage_days == 90  # Default value

    @pytest.mark.asyncio
    async def test_update_retention_policy(self, retention_service, mock_session, tenant_id):
        """Test updating retention policy."""
        # Mock the update
        mock_session.execute.return_value = MagicMock()
        mock_session.commit.return_value = None

        # Mock the subsequent get
        mock_row = MagicMock()
        mock_row.tenant_id = uuid.UUID(tenant_id)
        mock_row.hot_storage_days = 30
        mock_row.archive_enabled = True
        mock_row.archive_to_s3 = True
        mock_row.s3_bucket = "updated-bucket"
        mock_row.s3_prefix = "updated-prefix/"
        mock_row.delete_after_archive = True

        mock_result = MagicMock()
        mock_result.fetchone.return_value = mock_row

        # Need to handle both calls (update then get)
        mock_session.execute.side_effect = [MagicMock(), mock_result]

        policy = await retention_service.update_retention_policy(
            tenant_id=tenant_id,
            hot_storage_days=30,
            s3_bucket="updated-bucket",
            delete_after_archive=True,
        )

        assert mock_session.execute.called
        assert mock_session.commit.called

    @pytest.mark.asyncio
    async def test_create_next_month_partition(self, retention_service, mock_session):
        """Test creating next month's partition."""
        # Mock partition doesn't exist
        mock_result = MagicMock()
        mock_result.fetchone.return_value = None
        mock_session.execute.return_value = mock_result

        partition_name = await retention_service.create_next_month_partition()

        # Should return a partition name like 'agent_thoughts_YYYY_MM'
        assert partition_name.startswith("agent_thoughts_")
        assert mock_session.commit.called

    @pytest.mark.asyncio
    async def test_create_partition_already_exists(self, retention_service, mock_session):
        """Test creating partition when it already exists."""
        # Mock partition exists
        mock_result = MagicMock()
        mock_result.fetchone.return_value = MagicMock()
        mock_session.execute.return_value = mock_result

        partition_name = await retention_service.create_next_month_partition()

        # Should return the partition name without creating new one
        assert partition_name.startswith("agent_thoughts_")
        # Should not have called commit since partition exists
        assert mock_session.commit.called is False or mock_session.commit.call_count == 0

    @pytest.mark.asyncio
    async def test_archive_old_thoughts_no_thoughts(self, retention_service, mock_session, tenant_id):
        """Test archival when no thoughts to archive."""
        # Mock policy
        mock_policy_row = MagicMock()
        mock_policy_row.tenant_id = uuid.UUID(tenant_id)
        mock_policy_row.hot_storage_days = 90
        mock_policy_row.archive_enabled = True
        mock_policy_row.archive_to_s3 = True
        mock_policy_row.s3_bucket = "test-bucket"
        mock_policy_row.s3_prefix = "thoughts/"
        mock_policy_row.delete_after_archive = False

        # Mock count (0 thoughts)
        mock_count_result = MagicMock()
        mock_count_result.scalar.return_value = 0

        mock_session.execute.side_effect = [MagicMock(fetchone=MagicMock(return_value=mock_policy_row)), mock_count_result]

        result = await retention_service.archive_old_thoughts(
            tenant_id=tenant_id,
            before_date=datetime.utcnow(),
        )

        assert result["archived"] == 0
        assert result["message"] == "No thoughts to archive"

    @pytest.mark.asyncio
    async def test_archive_old_thoughts_with_thoughts(self, retention_service, mock_session, tenant_id):
        """Test archival with thoughts to archive."""
        # Mock policy
        mock_policy_row = MagicMock()
        mock_policy_row.tenant_id = uuid.UUID(tenant_id)
        mock_policy_row.hot_storage_days = 90
        mock_policy_row.archive_enabled = True
        mock_policy_row.archive_to_s3 = True
        mock_policy_row.s3_bucket = "test-bucket"
        mock_policy_row.s3_prefix = "thoughts/"
        mock_policy_row.delete_after_archive = False

        # Mock count (100 thoughts)
        mock_count_result = MagicMock()
        mock_count_result.scalar.return_value = 100

        mock_session.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=mock_policy_row)),  # Get policy
            mock_count_result,  # Count thoughts
        ]

        result = await retention_service.archive_old_thoughts(
            tenant_id=tenant_id,
            before_date=datetime.utcnow() - timedelta(days=90),
        )

        assert result["archived"] == 100
        assert result["archive_path"] is not None
        assert "test-bucket" in result["archive_path"]

    @pytest.mark.asyncio
    async def test_archive_with_delete(self, retention_service, mock_session, tenant_id):
        """Test archival with delete_after_archive enabled."""
        # Mock policy with delete enabled
        mock_policy_row = MagicMock()
        mock_policy_row.tenant_id = uuid.UUID(tenant_id)
        mock_policy_row.hot_storage_days = 90
        mock_policy_row.archive_enabled = True
        mock_policy_row.archive_to_s3 = True
        mock_policy_row.s3_bucket = "test-bucket"
        mock_policy_row.s3_prefix = "thoughts/"
        mock_policy_row.delete_after_archive = True  # Delete enabled

        # Mock count (50 thoughts)
        mock_count_result = MagicMock()
        mock_count_result.scalar.return_value = 50

        mock_session.execute.side_effect = [
            MagicMock(fetchone=MagicMock(return_value=mock_policy_row)),
            mock_count_result,
        ]

        result = await retention_service.archive_old_thoughts(
            tenant_id=tenant_id,
            before_date=datetime.utcnow() - timedelta(days=90),
        )

        assert result["archived"] == 50
        assert result["deleted"] is True

    @pytest.mark.asyncio
    async def test_get_archive_status(self, retention_service, mock_session, tenant_id):
        """Test getting archive status."""
        # Mock archive records
        mock_row1 = MagicMock()
        mock_row1.partition_name = "agent_thoughts_2025_01"
        mock_row1.start_date = datetime(2025, 1, 1)
        mock_row1.end_date = datetime(2025, 2, 1)
        mock_row1.archive_path = "s3://bucket/thoughts/tenant/2025-01.parquet"
        mock_row1.row_count = 1000
        mock_row1.archived_at = datetime(2025, 2, 1, 2, 0, 0)
        mock_row1.restored_at = None

        mock_result = MagicMock()
        mock_result.fetchall.return_value = [mock_row1]
        mock_session.execute.return_value = mock_result

        archives = await retention_service.get_archive_status(tenant_id)

        assert len(archives) == 1
        assert archives[0]["partition_name"] == "agent_thoughts_2025_01"
        assert archives[0]["row_count"] == 1000

    @pytest.mark.asyncio
    async def test_get_storage_stats(self, retention_service, mock_session, tenant_id):
        """Test getting storage statistics."""
        # Mock total count
        mock_total_result = MagicMock()
        mock_total_result.scalar.return_value = 5000

        # Mock by month
        mock_month_row = MagicMock()
        mock_month_row.month = datetime(2025, 1, 1)
        mock_month_row.count = 500

        mock_month_result = MagicMock()
        mock_month_result.fetchall.return_value = [mock_month_row]

        # Mock by agent
        mock_agent_row = MagicMock()
        mock_agent_row.agent_type = "financial"
        mock_agent_row.count = 2000

        mock_agent_result = MagicMock()
        mock_agent_result.fetchall.return_value = [mock_agent_row]

        mock_session.execute.side_effect = [
            mock_total_result,
            mock_month_result,
            mock_agent_result,
        ]

        stats = await retention_service.get_storage_stats(tenant_id)

        assert stats["total_thoughts"] == 5000
        assert len(stats["by_month"]) == 1
        assert len(stats["by_agent"]) == 1
        # Estimated size: 5000 * 2KB / 1024 ≈ 9.77 MB
        assert stats["estimated_size_mb"] > 0


class TestRetentionAPI:
    """Tests for retention API endpoints."""

    @pytest.mark.asyncio
    async def test_get_policy_endpoint(self, tenant_id):
        """Test GET /api/retention/policy/{tenant_id}."""
        from app.routers.retention import get_retention_policy
        from unittest.mock import AsyncMock

        # Mock dependencies
        mock_db = AsyncMock()
        mock_service = MagicMock()
        mock_service.get_retention_policy = AsyncMock(return_value=RetentionPolicy(
            tenant_id=tenant_id,
            hot_storage_days=60,
        ))

        with patch('app.routers.retention.RetentionService', return_value=mock_service):
            response = await get_retention_policy(tenant_id, mock_db)

            assert response.tenant_id == tenant_id
            assert response.hot_storage_days == 60

    @pytest.mark.asyncio
    async def test_storage_stats_endpoint(self, tenant_id):
        """Test GET /api/retention/stats/{tenant_id}."""
        from app.routers.retention import get_storage_stats
        from unittest.mock import AsyncMock

        # Mock dependencies
        mock_db = AsyncMock()
        mock_service = MagicMock()
        mock_service.get_storage_stats = AsyncMock(return_value={
            "total_thoughts": 1000,
            "by_month": [],
            "by_agent": [],
            "estimated_size_mb": 1.95,
        })

        with patch('app.routers.retention.RetentionService', return_value=mock_service):
            response = await get_storage_stats(tenant_id, mock_db)

            assert response.total_thoughts == 1000
            assert response.estimated_size_mb == 1.95


class TestScheduledTasks:
    """Tests for scheduled tasks."""

    @pytest.mark.asyncio
    async def test_create_monthly_partition_task(self):
        """Test the monthly partition creation task."""
        from app.scheduled_tasks import create_monthly_partition

        with patch('app.scheduled_tasks.async_session_maker') as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            # Mock the service
            with patch('app.scheduled_tasks.RetentionService') as MockService:
                mock_service = MagicMock()
                mock_service.create_next_month_partition = AsyncMock(
                    return_value="agent_thoughts_2026_04"
                )
                MockService.return_value = mock_service

                result = await create_monthly_partition()

                assert result.startswith("agent_thoughts_")

    @pytest.mark.asyncio
    async def test_archive_thoughts_daily_task(self):
        """Test the daily archive task."""
        from app.scheduled_tasks import archive_thoughts_daily

        with patch('app.scheduled_tasks.async_session_maker') as mock_session_maker:
            mock_session = AsyncMock()
            mock_session_maker.return_value.__aenter__.return_value = mock_session

            # Mock tenant query
            mock_result = MagicMock()
            mock_tenant_row = MagicMock()
            mock_tenant_row.tenant_id = uuid.uuid4()
            mock_result.fetchall.return_value = [mock_tenant_row]
            mock_session.execute.return_value = mock_result

            # Mock the service
            with patch('app.scheduled_tasks.RetentionService') as MockService:
                mock_service = MagicMock()
                mock_service.get_retention_policy = AsyncMock(return_value=RetentionPolicy(
                    tenant_id=str(mock_tenant_row.tenant_id),
                ))
                mock_service.archive_old_thoughts = AsyncMock(return_value={"archived": 100})
                MockService.return_value = mock_service

                result = await archive_thoughts_daily()

                assert result["tenants_processed"] == 1
                assert result["total_archived"] == 100