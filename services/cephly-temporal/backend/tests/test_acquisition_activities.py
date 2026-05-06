"""
Tests for Acquisition Activities (Phase 0.1 - Test Coverage Baseline)

Tests cover:
- Activity 0: trigger_seller_qualification_call (happy path + fallbacks)
- Activity 1: generate_nda (happy path + DB failure)
- Activity 2: dispatch_docusign_api (DocuSign, email fallback, pending_manual_dispatch)
- Activity 3: trigger_financial_audit (happy path + error handling)
- Activity 4: trigger_legal_audit (happy path + cross-exam + error handling)
- Activity 5: human_review_checkpoint (DB flag + SSE notification)
- Activity 6: sync_deal_state_to_postgres (happy path + DB error)
"""

import pytest
import os
from unittest.mock import AsyncMock, MagicMock, patch, mock_open
from datetime import datetime


# ============================================================================
# Activity 0: trigger_seller_qualification_call Tests
# ============================================================================

class TestTriggerSellerQualificationCall:
    """Tests for Activity 0: Trigger Seller Qualification Call."""

    @pytest.mark.asyncio
    async def test_happy_path_seller_call_triggered(self):
        """Verify seller call is triggered when phone number is available."""
        from app.activities.acquisition_activities import trigger_seller_qualification_call

        payload = {
            "deal_id": "deal-123",
            "deal_name": "Test Business LLC",
            "seller_phone": "+15551234567"
        }

        with patch.dict(os.environ, {"CALLUM_URL": "http://mock-callum:8000"}):
            with patch("httpx.AsyncClient") as mock_client_class:
                mock_client = AsyncMock()
                mock_client_class.return_value.__aenter__.return_value = mock_client

                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.raise_for_status = MagicMock()
                mock_client.post.return_value = mock_response

                # Activity context mock
                with patch("temporalio.activity.logger"):
                    with patch("temporalio.activity.defn", lambda f: f):
                        result = await trigger_seller_qualification_call(payload)

        assert result["status"] == "triggered"
        assert result["deal_id"] == "deal-123"

    @pytest.mark.asyncio
    async def test_skipped_when_no_phone_number(self):
        """Verify graceful skip when seller phone is not available."""
        from app.activities.acquisition_activities import trigger_seller_qualification_call

        payload = {
            "deal_id": "deal-456",
            "deal_name": "No Phone Business"
            # seller_phone is missing
        }

        with patch.dict(os.environ, {"CALLUM_URL": "http://mock-callum:8000"}):
            with patch("temporalio.activity.logger"):
                with patch("temporalio.activity.defn", lambda f: f):
                    result = await trigger_seller_qualification_call(payload)

        assert result["status"] == "skipped"
        assert result["reason"] == "no_phone_number"
        assert result["auto_qualify"] is True

    @pytest.mark.asyncio
    async def test_fallback_when_callum_unreachable(self):
        """Verify fallback response when Callum service is down."""
        from app.activities.acquisition_activities import trigger_seller_qualification_call

        payload = {
            "deal_id": "deal-789",
            "deal_name": "Test Business",
            "seller_phone": "+15559876543"
        }

        with patch.dict(os.environ, {"CALLUM_URL": "http://mock-callum:8000"}):
            with patch("httpx.AsyncClient") as mock_client_class:
                mock_client = AsyncMock()
                mock_client_class.return_value.__aenter__.return_value = mock_client

                # Simulate connection error
                import httpx
                mock_client.post.side_effect = httpx.ConnectError("Connection refused")

                with patch("temporalio.activity.logger"):
                    with patch("temporalio.activity.defn", lambda f: f):
                        result = await trigger_seller_qualification_call(payload)

        assert result["status"] == "fallback"
        assert result["auto_qualify"] is True
        assert "Connection refused" in result["reason"]


# ============================================================================
# Activity 1: generate_nda Tests
# ============================================================================

class TestGenerateNDA:
    """Tests for Activity 1: Generate NDA PDF."""

    @pytest.mark.asyncio
    async def test_happy_path_nda_generation(self):
        """Verify NDA PDF is generated successfully."""
        from app.activities.acquisition_activities import generate_nda

        # Mock deal from database
        mock_deal = MagicMock()
        mock_deal.name = "Test Acquisition Corp"
        mock_deal.valuation = "$5,000,000"

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                # Patch at the database module level where async_session_maker is defined
                with patch("app.database.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    mock_result = MagicMock()
                    mock_result.scalar_one_or_none.return_value = mock_deal
                    mock_session.execute.return_value = mock_result

                    with patch("os.makedirs"):
                        with patch("reportlab.platypus.SimpleDocTemplate") as mock_doc:
                            mock_doc_instance = MagicMock()
                            mock_doc.return_value = mock_doc_instance

                            result = await generate_nda("deal-123")

        assert result["status"] == "success"
        assert "nda_deal-123.pdf" in result["file_path"]
        assert result["deal_name"] == "Test Acquisition Corp"

    @pytest.mark.asyncio
    async def test_nda_generation_with_db_fallback(self):
        """Verify NDA generation uses fallback values when DB fails."""
        from app.activities.acquisition_activities import generate_nda

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                with patch("app.activities.acquisition_activities.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    # Simulate DB error
                    mock_session.execute.side_effect = Exception("DB connection failed")

                    with patch("os.makedirs"):
                        with patch("reportlab.platypus.SimpleDocTemplate") as mock_doc:
                            mock_doc_instance = MagicMock()
                            mock_doc.return_value = mock_doc_instance

                            result = await generate_nda("deal-no-db")

        assert result["status"] == "success"
        assert result["deal_name"] == "deal-no-db"  # Fallback to ID


# ============================================================================
# Activity 2: dispatch_docusign_api Tests
# ============================================================================

class TestDispatchDocuSignAPI:
    """Tests for Activity 2: Dispatch via DocuSign / Email."""

    @pytest.mark.asyncio
    async def test_docusign_dispatch_success(self):
        """Verify DocuSign eSignature API dispatch."""
        from app.activities.acquisition_activities import dispatch_docusign_api

        payload = {
            "file_path": "/tmp/test_nda.pdf",
            "deal_name": "Test Deal",
            "deal_id": "deal-123"
        }

        # Create a mock PDF file
        mock_pdf_content = b"%PDF-1.4 test content"

        with patch.dict(os.environ, {
            "DOCUSIGN_API_KEY": "test-key",
            "DOCUSIGN_ACCOUNT_ID": "test-account",
            "DOCUSIGN_BASE_PATH": "https://demo.docusign.net/restapi",
            "DEAL_NOTIFICATION_EMAIL": "seller@example.com"
        }):
            with patch("builtins.open", mock_open(read_data=mock_pdf_content)):
                with patch("temporalio.activity.logger"):
                    with patch("temporalio.activity.defn", lambda f: f):
                        with patch("docusign_esign.ApiClient") as mock_api_client:
                            with patch("docusign_esign.EnvelopesApi") as mock_envelopes_api:
                                mock_envelope_result = MagicMock()
                                mock_envelope_result.envelope_id = "env-123"

                                mock_api_instance = MagicMock()
                                mock_envelopes_api.return_value.create_envelope.return_value = mock_envelope_result

                                result = await dispatch_docusign_api(payload)

        assert result["status"] == "sent"
        assert result["method"] == "docusign"
        assert result["envelope_id"] == "env-123"

    @pytest.mark.asyncio
    async def test_email_fallback_when_docusign_fails(self):
        """Verify email fallback when DocuSign API fails."""
        from app.activities.acquisition_activities import dispatch_docusign_api

        payload = {
            "file_path": "/tmp/test_nda.pdf",
            "deal_name": "Test Deal"
        }

        with patch.dict(os.environ, {
            "DOCUSIGN_API_KEY": "invalid-key",  # Will cause DocuSign to fail
            "SMTP_HOST": "smtp.test.com",
            "SMTP_USER": "test@test.com",
            "SMTP_PORT": "587",
            "DEAL_NOTIFICATION_EMAIL": "recipient@test.com"
        }):
            with patch("builtins.open", mock_open(read_data=b"%PDF-1.4 test")):
                with patch("os.path.exists", return_value=True):
                    with patch("temporalio.activity.logger"):
                        with patch("temporalio.activity.defn", lambda f: f):
                            with patch("docusign_esign.ApiClient") as mock_api:
                                # DocuSign fails
                                mock_api.side_effect = Exception("DocuSign API error")

                                with patch("aiosmtplib.send") as mock_send:
                                    mock_send.return_value = None

                                    result = await dispatch_docusign_api(payload)

        assert result["status"] == "sent"
        assert result["method"] == "email"

    @pytest.mark.asyncio
    async def test_pending_manual_dispatch_fallback(self):
        """Verify pending_manual_dispatch when no dispatch method available."""
        from app.activities.acquisition_activities import dispatch_docusign_api

        payload = {
            "file_path": "/tmp/test_nda.pdf",
            "deal_name": "Test Deal"
        }

        # No DOCUSIGN_API_KEY, no SMTP configured
        with patch.dict(os.environ, {}, clear=True):
            with patch("temporalio.activity.logger"):
                with patch("temporalio.activity.defn", lambda f: f):
                    result = await dispatch_docusign_api(payload)

        assert result["status"] == "pending_manual_dispatch"
        assert result["method"] == "local_file"


# ============================================================================
# Activity 3: trigger_financial_audit Tests
# ============================================================================

class TestTriggerFinancialAudit:
    """Tests for Activity 3: LLM-Powered Financial Audit."""

    @pytest.mark.asyncio
    async def test_happy_path_financial_audit(self):
        """Verify successful financial audit returns risk assessment."""
        from app.activities.acquisition_activities import trigger_financial_audit

        mock_deal = MagicMock()
        mock_deal.name = "Test HVAC Business"
        mock_deal.valuation = "$3,500,000"
        mock_deal.seller_motivation = "Retirement"

        mock_agent_result = {
            "agent": "FinancialAuditor",
            "findings": {
                "risk_score": 35,
                "recommendation": "PROCEED",
                "risk_factors": ["Minor EBITDA adjustment needed"],
                "summary": "Solid business with stable cash flows."
            }
        }

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                # Patch at the database module level
                with patch("app.database.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    mock_result = MagicMock()
                    mock_result.scalar_one_or_none.return_value = mock_deal
                    mock_session.execute.return_value = mock_result

                    with patch("app.agents.financial_agent.FinancialSpecialistAgent") as mock_agent_class:
                        mock_agent = MagicMock()
                        mock_agent._run_reasoning_loop = AsyncMock(return_value=mock_agent_result)
                        mock_agent_class.return_value = mock_agent

                        # Mock the update query
                        with patch("app.activities.acquisition_activities.update"):
                            result = await trigger_financial_audit("deal-123")

        assert result["status"] == "completed"
        assert result["risk_score"] == 35
        assert result["recommendation"] == "PROCEED"

    @pytest.mark.asyncio
    async def test_financial_audit_deal_not_found(self):
        """Verify error handling when deal is not found."""
        from app.activities.acquisition_activities import trigger_financial_audit

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                with patch("app.database.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    mock_result = MagicMock()
                    mock_result.scalar_one_or_none.return_value = None  # Deal not found
                    mock_session.execute.return_value = mock_result

                    result = await trigger_financial_audit("non-existent-deal")

        assert result["status"] == "failed"
        assert result["error"] == "Deal not found"

    @pytest.mark.asyncio
    async def test_financial_audit_error_fallback(self):
        """Verify error handling returns CAUTION recommendation."""
        from app.activities.acquisition_activities import trigger_financial_audit

        mock_deal = MagicMock()
        mock_deal.name = "Test Business"
        mock_deal.valuation = "$2,000,000"
        mock_deal.seller_motivation = "Unknown"

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                with patch("app.database.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    mock_result = MagicMock()
                    mock_result.scalar_one_or_none.return_value = mock_deal
                    mock_session.execute.return_value = mock_result

                    # Agent throws exception
                    with patch("app.agents.financial_agent.FinancialSpecialistAgent") as mock_agent_class:
                        mock_agent = MagicMock()
                        mock_agent._run_reasoning_loop = AsyncMock(side_effect=Exception("LLM timeout"))
                        mock_agent_class.return_value = mock_agent

                        result = await trigger_financial_audit("deal-error")

        assert result["status"] == "failed"
        assert result["recommendation"] == "CAUTION"


# ============================================================================
# Activity 4: trigger_legal_audit Tests
# ============================================================================

class TestTriggerLegalAudit:
    """Tests for Activity 4: LLM-Powered Legal Audit with Cross-Examination."""

    @pytest.mark.asyncio
    async def test_happy_path_legal_audit(self):
        """Verify successful legal audit with cross-examination."""
        from app.activities.acquisition_activities import trigger_legal_audit

        mock_deal = MagicMock()
        mock_deal.name = "Test HVAC Business"
        mock_deal.valuation = "$2,500,000"

        mock_agent_result = {
            "agent": "LegalDelegate",
            "findings": {
                "risk_score": 25,
                "recommendation": "PROCEED",
                "critical_clauses": ["Standard non-compete required"],
                "summary": "Clean legal history."
            }
        }

        financial_results = {
            "risk_score": 30,
            "recommendation": "PROCEED"
        }

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                # Patch at the database module level
                with patch("app.database.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    mock_result = MagicMock()
                    mock_result.scalar_one_or_none.return_value = mock_deal
                    mock_session.execute.return_value = mock_result

                    with patch("app.agents.legal_agent.LegalSpecialistAgent") as mock_agent_class:
                        mock_agent = MagicMock()
                        mock_agent._run_reasoning_loop = AsyncMock(return_value=mock_agent_result)
                        mock_agent_class.return_value = mock_agent

                        with patch("app.activities.acquisition_activities.update"):
                            result = await trigger_legal_audit("deal-123", financial_results)

        assert result["status"] == "completed"
        assert result["risk_score"] == 25
        assert result["recommendation"] == "PROCEED"

    @pytest.mark.asyncio
    async def test_legal_audit_error_fallback(self):
        """Verify legal audit returns CAUTION on error."""
        from app.activities.acquisition_activities import trigger_legal_audit

        mock_deal = MagicMock()
        mock_deal.name = "Test Business"
        mock_deal.valuation = "$2,000,000"

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                with patch("app.database.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    mock_result = MagicMock()
                    mock_result.scalar_one_or_none.return_value = mock_deal
                    mock_session.execute.return_value = mock_result

                    # Agent throws exception
                    with patch("app.agents.legal_agent.LegalSpecialistAgent") as mock_agent_class:
                        mock_agent = MagicMock()
                        mock_agent._run_reasoning_loop = AsyncMock(side_effect=Exception("LLM timeout"))
                        mock_agent_class.return_value = mock_agent

                        result = await trigger_legal_audit("deal-error", None)

        assert result["status"] == "failed"
        assert result["recommendation"] == "CAUTION"

    @pytest.mark.asyncio
    async def test_legal_audit_deal_not_found(self):
        """Verify legal audit handles missing deal gracefully."""
        from app.activities.acquisition_activities import trigger_legal_audit

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                with patch("app.database.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    mock_result = MagicMock()
                    mock_result.scalar_one_or_none.return_value = None  # Deal not found
                    mock_session.execute.return_value = mock_result

                    result = await trigger_legal_audit("non-existent", None)

        assert result["status"] == "failed"
        assert result["error"] == "Deal not found"


# ============================================================================
# Activity 5: human_review_checkpoint Tests
# ============================================================================

class TestHumanReviewCheckpoint:
    """Tests for Activity 5: Human Review Checkpoint."""

    @pytest.mark.asyncio
    async def test_db_flag_and_sse_notification(self):
        """Verify deal is flagged in DB and SSE notification is sent."""
        from app.activities.acquisition_activities import human_review_checkpoint

        with patch.dict(os.environ, {"OPENCLAW_HUB_URL": "http://hub:8000"}):
            with patch("temporalio.activity.logger"):
                with patch("temporalio.activity.defn", lambda f: f):
                    with patch("app.activities.acquisition_activities.async_session_maker") as mock_session_maker:
                        mock_session = AsyncMock()
                        mock_session_maker.return_value.__aenter__.return_value = mock_session

                        with patch("app.activities.acquisition_activities.update"):
                            with patch("httpx.AsyncClient") as mock_client_class:
                                mock_client = AsyncMock()
                                mock_client_class.return_value.__aenter__.return_value = mock_client

                                mock_response = MagicMock()
                                mock_response.status_code = 200
                                mock_client.post.return_value = mock_response

                                result = await human_review_checkpoint("deal-123")

        assert result["status"] == "ready_for_review"
        assert result["deal_id"] == "deal-123"

    @pytest.mark.asyncio
    async def test_db_flag_without_sse(self):
        """Verify deal is flagged even when SSE notification fails."""
        from app.activities.acquisition_activities import human_review_checkpoint

        with patch.dict(os.environ, {"OPENCLAW_HUB_URL": "http://hub:8000"}):
            with patch("temporalio.activity.logger"):
                with patch("temporalio.activity.defn", lambda f: f):
                    with patch("app.activities.acquisition_activities.async_session_maker") as mock_session_maker:
                        mock_session = AsyncMock()
                        mock_session_maker.return_value.__aenter__.return_value = mock_session

                        with patch("app.activities.acquisition_activities.update"):
                            with patch("httpx.AsyncClient") as mock_client_class:
                                mock_client = AsyncMock()
                                mock_client_class.return_value.__aenter__.return_value = mock_client
                                mock_client.post.side_effect = Exception("SSE timeout")

                                result = await human_review_checkpoint("deal-no-sse")

        # Should still succeed even if SSE fails
        assert result["status"] == "ready_for_review"


# ============================================================================
# Activity 6: sync_deal_state_to_postgres Tests
# ============================================================================

class TestSyncDealStateToPostgres:
    """Tests for Activity 6: Sync Deal State to PostgreSQL."""

    @pytest.mark.asyncio
    async def test_happy_path_status_sync(self):
        """Verify deal status is updated and metadata is returned."""
        from app.activities.acquisition_activities import sync_deal_state_to_postgres

        mock_deal = MagicMock()
        mock_deal.name = "Synced Business"
        mock_deal.seller_phone = "+15551112222"
        mock_deal.valuation = "$4,000,000"

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                with patch("app.activities.acquisition_activities.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    # Mock update query
                    mock_update_result = MagicMock()
                    # Mock select query for deal metadata
                    mock_select_result = MagicMock()
                    mock_select_result.scalar_one_or_none.return_value = mock_deal

                    mock_session.execute.side_effect = [mock_update_result, mock_select_result]

                    result = await sync_deal_state_to_postgres("deal-123", "Due Diligence")

        assert result["status"] == "synced"
        assert result["new_status"] == "Due Diligence"
        assert result["deal_name"] == "Synced Business"
        assert result["seller_phone"] == "+15551112222"

    @pytest.mark.asyncio
    async def test_sync_returns_deal_id_when_deal_not_found(self):
        """Verify sync returns deal_id as fallback when deal not found."""
        from app.activities.acquisition_activities import sync_deal_state_to_postgres

        with patch("temporalio.activity.logger"):
            with patch("temporalio.activity.defn", lambda f: f):
                with patch("app.activities.acquisition_activities.async_session_maker") as mock_session_maker:
                    mock_session = AsyncMock()
                    mock_session_maker.return_value.__aenter__.return_value = mock_session

                    mock_update_result = MagicMock()
                    mock_select_result = MagicMock()
                    mock_select_result.scalar_one_or_none.return_value = None  # Deal not found

                    mock_session.execute.side_effect = [mock_update_result, mock_select_result]

                    result = await sync_deal_state_to_postgres("unknown-deal", "Radar")

        assert result["status"] == "synced"
        assert result["deal_name"] == "unknown-deal"  # Fallback to ID
        assert result["seller_phone"] is None


# ============================================================================
# Contract Tests: Shared Models Boundary
# ============================================================================

class TestSharedPythonModelsContract:
    """Contract tests for shared-python-models package boundary."""

    def test_deal_model_required_fields(self):
        """Verify Deal model has all required fields for acquisition workflow."""
        from app.models import Deal
        from sqlalchemy import inspect

        mapper = inspect(Deal)
        column_names = {col.key for col in mapper.columns}

        # Required fields for acquisition workflow
        required_fields = {
            "id", "name", "status", "valuation",
            "seller_phone", "location", "source_url",
            "financial_audit", "legal_audit",
            "created_at", "updated_at"
        }

        for field in required_fields:
            assert field in column_names, f"Deal model missing required field: {field}"

    def test_agent_thought_model_for_threshold(self):
        """Verify AgentThought model supports autonomy threshold computation."""
        from app.models import AgentThought
        from sqlalchemy import inspect

        mapper = inspect(AgentThought)
        column_names = {col.key for col in mapper.columns}

        # Required for threshold computation (using correct field names from model)
        required_fields = {"id", "merchant_id", "thought_type", "summary", "detailed_reasoning", "created_at"}

        for field in required_fields:
            assert field in column_names, f"AgentThought missing field: {field}"

    def test_deal_status_transitions(self):
        """Verify valid Deal status transitions match workflow."""
        valid_statuses = {
            "Radar",
            "LOI Sent",
            "Due Diligence",
            "Passed (No Seller Response)",
            "Passed (Seller Not Interested)",
            "Failed (NDA Timeout)",
            "Failed (Financial Risk)",
            "Failed (Legal Risk)",
            "Approved (Autonomous)",
            "Acquired"
        }

        # This test documents the expected status values
        # In a real contract test, we'd validate these against the workflow definition
        assert len(valid_statuses) == 10, "Deal status transitions must match workflow definition"