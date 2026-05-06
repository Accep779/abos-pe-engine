"""
Temporal Activities for the 60-day Autonomous PE Acquisition Workflow.
Each activity is a unit of work that Temporal retries independently.
"""

from temporalio import activity
import os
import asyncio
from datetime import datetime


# ============================================================================
# Activity 0: Trigger Seller Qualification Call (Callum Voice)
# ============================================================================

@activity.defn
async def trigger_seller_qualification_call(payload: dict) -> dict:
    """
    Triggers Callum to make an outbound call to the business owner to gauge
    exit interest before the NDA flow begins.

    If Callum/LiveKit is unreachable, returns a fallback result so the
    workflow can continue uninterrupted — seller qualification is an
    enhancement, not a hard requirement.
    """
    import httpx

    deal_id = payload.get("deal_id")
    deal_name = payload.get("deal_name", "the business")
    seller_phone = payload.get("seller_phone")  # May be None if not scraped

    callum_url = os.getenv("CALLUM_URL", "http://callum-voice:8000")
    activity.logger.info(f"[SellerCall] Triggering outbound call for deal {deal_id} → {seller_phone or 'NO PHONE'}")

    if not seller_phone:
        activity.logger.warning(
            f"[SellerCall] No phone number for deal {deal_id}. "
            f"Skipping outbound call — will require manual outreach."
        )
        return {
            "status": "skipped",
            "reason": "no_phone_number",
            "deal_id": deal_id,
            "auto_qualify": True  # Allow workflow to continue
        }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{callum_url}/api/deals/{deal_id}/trigger-seller-call",
                json={
                    "deal_id": deal_id,
                    "deal_name": deal_name,
                    "seller_phone": seller_phone,
                }
            )
            response.raise_for_status()
            activity.logger.info(f"[SellerCall] Call triggered for deal {deal_id}: {response.status_code}")
            return {"status": "triggered", "deal_id": deal_id}

    except Exception as e:
        activity.logger.warning(
            f"[SellerCall] Callum unreachable for deal {deal_id}: {e}. "
            f"Auto-qualifying to preserve workflow continuity."
        )
        return {
            "status": "fallback",
            "reason": str(e),
            "deal_id": deal_id,
            "auto_qualify": True
        }


# ============================================================================
# Activity 1: Generate NDA PDF
# ============================================================================

@activity.defn
async def generate_nda(target_business_id: str, tenant_id: str = None) -> dict:
    """
    Generates a legally-formatted NDA PDF using ReportLab.
    The PDF is stored on the local volume and the path is returned for dispatch.

    Phase 2.3: Now accepts tenant_id for tenant-scoped DB queries.
    """
    activity.logger.info(f"Generating NDA PDF for target {target_business_id} (tenant: {tenant_id})")

    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.units import inch

    # Fetch deal info from DB for the PDF content
    from app.database import async_session_maker
    from sqlalchemy import select
    from app.models import Deal

    deal_name = target_business_id
    deal_valuation = "TBD"

    try:
        async with async_session_maker() as session:
            query = select(Deal).where(Deal.id == target_business_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)
            result = await session.execute(query)
            deal = result.scalar_one_or_none()
            if deal:
                deal_name = deal.name
                deal_valuation = deal.valuation or "TBD"
                # Validate tenant ownership if tenant_id provided
                if tenant_id and str(deal.tenant_id) != str(tenant_id):
                    activity.logger.error(
                        f"[Security] Tenant mismatch: deal tenant={deal.tenant_id}, request tenant={tenant_id}"
                    )
                    return {"status": "error", "error": "Tenant mismatch"}
    except Exception as e:
        activity.logger.warning(f"Could not fetch deal details: {e}. Using fallback values.")

    # Build PDF
    output_dir = "/app/generated_documents"
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, f"nda_{target_business_id}.pdf")

    doc = SimpleDocTemplate(output_path, pagesize=letter,
                            topMargin=1*inch, bottomMargin=1*inch)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'NDATitle', parent=styles['Title'],
        fontSize=18, spaceAfter=30
    )
    body_style = ParagraphStyle(
        'NDABody', parent=styles['Normal'],
        fontSize=11, leading=16, spaceAfter=12
    )

    today = datetime.utcnow().strftime("%B %d, %Y")

    content = [
        Paragraph("NON-DISCLOSURE AGREEMENT", title_style),
        Paragraph(f"<b>Date:</b> {today}", body_style),
        Paragraph(f"<b>Target Entity:</b> {deal_name}", body_style),
        Paragraph(f"<b>Estimated Valuation:</b> {deal_valuation}", body_style),
        Spacer(1, 20),
        Paragraph(
            "This Non-Disclosure Agreement (\"Agreement\") is entered into by and between "
            "the undersigned parties. The Receiving Party agrees to maintain the confidentiality "
            "of all proprietary information disclosed by the Disclosing Party during the course "
            "of evaluating a potential acquisition transaction.",
            body_style
        ),
        Spacer(1, 12),
        Paragraph(
            "<b>1. Definition of Confidential Information.</b> \"Confidential Information\" means "
            "any financial statements, customer lists, business plans, trade secrets, pricing models, "
            "and any other information marked as confidential or that reasonably should be understood "
            "to be confidential given the nature of the information.",
            body_style
        ),
        Paragraph(
            "<b>2. Obligations of Receiving Party.</b> The Receiving Party shall: (a) use the "
            "Confidential Information solely for evaluating the potential transaction; (b) not "
            "disclose the Confidential Information to any third party without prior written consent; "
            "(c) protect the Confidential Information using at least the same degree of care used "
            "to protect its own confidential information.",
            body_style
        ),
        Paragraph(
            "<b>3. Term.</b> This Agreement shall remain in effect for a period of two (2) years "
            "from the date of execution.",
            body_style
        ),
        Spacer(1, 40),
        Paragraph("_________________________", body_style),
        Paragraph("Authorized Signature (Buyer)", body_style),
        Spacer(1, 20),
        Paragraph("_________________________", body_style),
        Paragraph("Authorized Signature (Seller)", body_style),
    ]

    doc.build(content)

    activity.logger.info(f"NDA PDF generated: {output_path}")
    return {
        "status": "success",
        "file_path": output_path,
        "deal_name": deal_name,
        "deal_id": target_business_id,
        "tenant_id": tenant_id,
        "generated_at": today
    }


# ============================================================================
# Activity 2: Dispatch via DocuSign / Email
# ============================================================================

@activity.defn
async def dispatch_docusign_api(payload: dict) -> dict:
    """
    Dispatches the generated NDA to the target seller.
    Uses DocuSign API if configured, otherwise falls back to email notification.

    Phase 2.3: Now includes tenant_id for tenant-scoped tracking.
    """
    file_path = payload.get("file_path")
    deal_name = payload.get("deal_name", "Unknown Target")
    deal_id = payload.get("deal_id", "unknown")
    tenant_id = payload.get("tenant_id")  # Phase 2.3: Tenant context

    activity.logger.info(f"Dispatching NDA for {deal_name} via DocuSign/Email (tenant: {tenant_id})")

    docusign_api_key = os.getenv("DOCUSIGN_API_KEY")

    if docusign_api_key:
        # Production: DocuSign eSignature API
        activity.logger.info("Using DocuSign eSignature API")

        try:
            from docusign_esign import ApiClient, EnvelopesApi, EnvelopeDefinition, Document, Signer, CarbonCopy, SignHere, Tabs, Recipients
            import base64

            # Setup API client
            account_id = os.getenv("DOCUSIGN_ACCOUNT_ID")
            base_path = os.getenv("DOCUSIGN_BASE_PATH", "https://demo.docusign.net/restapi")
            recipient_email = os.getenv("DEAL_NOTIFICATION_EMAIL", "test@test.com")

            api_client = ApiClient()
            api_client.host = base_path
            api_client.set_default_header("Authorization", f"Bearer {docusign_api_key}")

            # Read and encode PDF
            with open(file_path, "rb") as file:
                content_bytes = file.read()
            base64_file_content = base64.b64encode(content_bytes).decode('ascii')

            # Create Document
            document = Document(
                document_base64=base64_file_content,
                name="Non-Disclosure Agreement",
                file_extension="pdf",
                document_id="1"
            )

            # Create the signer recipient
            signer = Signer(
                email=recipient_email,
                name="Seller Representative",
                recipient_id="1",
                routing_order="1"
            )

            # Create a sign here tab
            sign_here = SignHere(
                anchor_string="Authorized Signature (Seller)",
                anchor_units="pixels",
                anchor_y_offset="-30",
                anchor_x_offset="20"
            )

            # Add tabs to signer
            signer.tabs = Tabs(sign_here_tabs=[sign_here])

            # Create envelope definition
            env_def = EnvelopeDefinition(
                email_subject=f"Signature Required: NDA for {deal_name}",
                documents=[document],
                recipients=Recipients(signers=[signer]),
                status="sent" # send immediately
            )

            # IMPORTANT: Inject Deal ID and Tenant ID as custom fields for webhook routing
            from docusign_esign import TextCustomField, CustomFields
            custom_fields = CustomFields(
                text_custom_fields=[
                    TextCustomField(
                        name="target_business_id",
                        value=deal_id,
                        show="false"
                    ),
                    TextCustomField(
                        name="tenant_id",
                        value=tenant_id or "unknown",
                        show="false"
                    )
                ]
            )
            env_def.custom_fields = custom_fields

            # Send the envelope
            envelopes_api = EnvelopesApi(api_client)
            results = envelopes_api.create_envelope(account_id=account_id, envelope_definition=env_def)

            activity.logger.info(f"DocuSign: Envelope {results.envelope_id} created and sent.")
            return {
                "status": "sent",
                "method": "docusign",
                "envelope_id": results.envelope_id,
                "file_path": file_path,
                "tenant_id": tenant_id
            }
        except Exception as e:
            activity.logger.error(f"DocuSign dispatch failed: {e}")
            # Fall through to email

    # Fallback: Email notification
    smtp_host = os.getenv("SMTP_HOST")
    smtp_user = os.getenv("SMTP_USER")

    if smtp_host and smtp_user:
        try:
            import aiosmtplib
            from email.mime.multipart import MIMEMultipart
            from email.mime.text import MIMEText
            from email.mime.application import MIMEApplication

            msg = MIMEMultipart()
            msg["Subject"] = f"NDA Ready for Signature — {deal_name}"
            msg["From"] = smtp_user

            # Use DEAL_NOTIFICATION_EMAIL or fallback to smtp_user.
            # Ensure it's not None to prevent MIMEMultipart error.
            recipient = os.getenv("DEAL_NOTIFICATION_EMAIL", smtp_user)
            if not recipient:
                activity.logger.error("No recipient email configured (DEAL_NOTIFICATION_EMAIL or SMTP_USER).")
                return {"status": "failed", "reason": "No recipient email"}

            msg["To"] = recipient

            body = (
                f"The NDA for {deal_name} has been generated and is attached.\n\n"
                f"Please review, sign, and return at your earliest convenience.\n\n"
                f"— aBOS Autonomous PE Engine"
            )
            msg.attach(MIMEText(body, "plain"))

            # Attach the PDF
            if os.path.exists(file_path):
                with open(file_path, "rb") as f:
                    pdf_attachment = MIMEApplication(f.read(), _subtype="pdf")
                    pdf_attachment.add_header("Content-Disposition", "attachment", filename=os.path.basename(file_path))
                    msg.attach(pdf_attachment)

            await aiosmtplib.send(
                msg,
                hostname=smtp_host,
                port=int(os.getenv("SMTP_PORT", "587")),
                username=smtp_user,
                password=os.getenv("SMTP_PASSWORD", ""),
                use_tls=False, # Use STARTTLS for 587
                start_tls=True
            )

            activity.logger.info(f"NDA dispatched via email to {msg['To']}")
            return {"status": "sent", "method": "email", "file_path": file_path, "tenant_id": tenant_id}
        except Exception as e:
            activity.logger.error(f"Email dispatch failed: {e}")

    # Final fallback: Log and continue (don't block the workflow)
    activity.logger.warning(
        f"No dispatch method configured (set DOCUSIGN_API_KEY or SMTP_HOST). "
        f"NDA available locally at: {file_path}"
    )
    return {
        "status": "pending_manual_dispatch",
        "method": "local_file",
        "file_path": file_path,
        "tenant_id": tenant_id
    }


# ============================================================================
# Activity 3: LLM-Powered Financial Audit
# ============================================================================

@activity.defn
async def trigger_financial_audit(target_business_id: str, tenant_id: str = None) -> dict:
    """
    Runs an LLM-powered financial risk assessment.
    Uses the shared LLMClient protocol and refactored FinancialSpecialistAgent.
    """
    activity.logger.info(f"Running Refactored Financial Audit for {target_business_id}")

    from app.database import async_session_maker
    from sqlalchemy import select, update
    from app.models import Deal
    from app.agents.financial_agent import FinancialSpecialistAgent
    from app.llm.adapters import OpenAIAdapter, AnthropicAdapter, OpenClawLLMAdapter
    from app.services.memory import MemoryService

    try:
        async with async_session_maker() as session:
            query = select(Deal).where(Deal.id == target_business_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)
            result = await session.execute(query)
            deal = result.scalar_one_or_none()

            if not deal:
                return {"status": "failed", "error": "Deal not found"}

            # 1. Select and instantiate the appropriate LLM adapter (Seam 1)
            provider = os.getenv("PRIMARY_LLM_PROVIDER", "openai")
            if provider == "anthropic":
                client = AnthropicAdapter(api_key=os.getenv("ANTHROPIC_API_KEY"))
            elif provider == "gateway":
                client = OpenClawLLMAdapter(
                    gateway_url=os.getenv("OPENCLAW_GATEWAY_URL", "http://cephly-gateway:3001"),
                    api_key=os.getenv("GATEWAY_INTERNAL_KEY"),
                    tenant_id=tenant_id or "system"
                )
            else:
                client = OpenAIAdapter(
                    api_key=os.getenv("OPENAI_API_KEY"),
                    base_url=os.getenv("OPENAI_BASE_URL") # Supports Ollama if set
                )

            # 2. Access episodic memory via shared logic
            memory = MemoryService(merchant_id="system")
            human_patterns = await memory.recall_thoughts(agent_type="human", limit=5)

            # 3. Instantiate Agent with Dependency Injection
            agent = FinancialSpecialistAgent(llm_client=client)
            
            # 4. Execute audit brief
            finding = await agent.execute_brief({
                "target_id": target_business_id,
                "deal_data": {
                    "name": deal.name,
                    "valuation": deal.valuation or "Unknown",
                    "seller_motivation": deal.seller_motivation or "Unknown",
                    "business_type": deal.business_type or "Service"
                },
                "human_patterns": human_patterns,
                "objective": f"Perform 'Red Flag' P&L and Valuation audit for {deal.name}."
            })

            # 5. Persist and return
            findings_dict = {
                "risk_score": finding.risk_score,
                "summary": finding.summary,
                "risk_factors": finding.flags,
                "recommendation": "PROCEED" if finding.risk_score < 40 else "CAUTION" if finding.risk_score < 70 else "REJECT"
            }
            
            await session.execute(
                update(Deal).where(Deal.id == target_business_id).values(financial_audit=findings_dict)
            )
            await session.commit()

            return {
                "status": "completed",
                "risk_score": finding.risk_score,
                "recommendation": findings_dict["recommendation"],
                "summary": finding.summary,
                "tenant_id": tenant_id
            }

    except Exception as e:
        activity.logger.error(f"Financial Audit Activity Failed: {e}")
        return {"status": "failed", "error": str(e)}


@activity.defn
async def trigger_legal_audit(target_business_id: str, financial_results: dict = None, tenant_id: str = None) -> dict:
    """
    Runs an LLM-powered legal audit with adversarial cross-examination.
    Uses shared run_cross_examination utility.
    """
    activity.logger.info(f"Running Cross-Examination Legal Audit for {target_business_id}")

    from app.database import async_session_maker
    from sqlalchemy import select, update
    from app.models import Deal
    from app.agents.financial_agent import FinancialSpecialistAgent
    from app.agents.legal_agent import LegalSpecialistAgent
    from app.llm.adapters import OpenAIAdapter, AnthropicAdapter
    from shared.py.audit_agents.base_agent import run_cross_examination

    try:
        async with async_session_maker() as session:
            query = select(Deal).where(Deal.id == target_business_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)
            result = await session.execute(query)
            deal = result.scalar_one_or_none()

            if not deal:
                return {"status": "failed", "error": "Deal not found"}

            # 1. Setup LLM Clients
            client = OpenAIAdapter(api_key=os.getenv("OPENAI_API_KEY"))

            # 2. Instantiate both agents for cross-ex
            financial_agent = FinancialSpecialistAgent(llm_client=client)
            legal_agent = LegalSpecialistAgent(llm_client=client)

            # 3. Run adversarial cross-examination (Seam 2)
            # The shared utility handles the multi-turn loop and consensus computation
            context = {
                "target_id": target_business_id,
                "deal_data": {
                    "name": deal.name,
                    "business_type": deal.business_type or "Direct Service",
                    "location": "USA",
                    "valuation": deal.valuation
                }
            }
            
            # If we already have financial results from workflow state, inject them
            if financial_results:
                context["primary_audit"] = financial_results

            cross_ex_result = await run_cross_examination(
                primary_agent=financial_agent,
                challenger_agent=legal_agent,
                context=context
            )

            # 4. Persist findings
            consensus_findings = {
                "risk_score": cross_ex_result.consensus_risk,
                "primary_findings": cross_ex_result.primary.summary,
                "challenger_findings": cross_ex_result.challenger.summary,
                "unresolved_conflicts": cross_ex_result.unresolved_conflicts,
                "recommendation": "PROCEED" if cross_ex_result.consensus_risk < 50 else "CAUTION"
            }

            await session.execute(
                update(Deal).where(Deal.id == target_business_id).values(legal_audit=consensus_findings)
            )
            await session.commit()

            return {
                "status": "completed",
                "risk_score": cross_ex_result.consensus_risk,
                "conflicts": cross_ex_result.unresolved_conflicts,
                "summary": cross_ex_result.challenger.summary,
                "tenant_id": tenant_id
            }

    except Exception as e:
        activity.logger.error(f"Legal Audit Activity Failed: {e}")
        return {"status": "failed", "error": str(e)}


# ============================================================================
# Activity 4: Human Review Checkpoint
# ============================================================================

@activity.defn
async def human_review_checkpoint(target_business_id: str, tenant_id: str = None) -> dict:
    """
    Flags the deal in PostgreSQL as requiring human attention.
    The React dashboard polls this field and surfaces the DealApprovalModal.
    Optionally sends a webhook to OpenClaw for SSE push notification.

    Phase 2.3: Now accepts tenant_id for tenant-scoped DB queries.
    """
    activity.logger.info(f"Flagging {target_business_id} for Human Review (tenant: {tenant_id})")

    from app.database import async_session_maker
    from sqlalchemy import update, select
    from app.models import Deal

    # Set a review flag on the deal with tenant validation
    try:
        async with async_session_maker() as session:
            # Build query with tenant filter
            query = update(Deal).where(Deal.id == target_business_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)

            result = await session.execute(query.values(status="Due Diligence"))
            await session.commit()

            # Check if update affected any rows (tenant validation)
            if result.rowcount == 0:
                activity.logger.warning(
                    f"[Security] Deal {target_business_id} not found or tenant mismatch for tenant {tenant_id}"
                )

            activity.logger.info(f"Deal {target_business_id} flagged for human review in DB")
    except Exception as e:
        activity.logger.error(f"Failed to flag deal for review: {e}")

    # Push SSE notification to OpenClaw Gateway (if configured)
    hub_url = os.getenv("OPENCLAW_HUB_URL")
    if hub_url:
        try:
            import httpx
            async with httpx.AsyncClient() as client:
                await client.post(
                    f"{hub_url}/api/v1/notify",
                    json={
                        "type": "human_review_required",
                        "deal_id": target_business_id,
                        "tenant_id": tenant_id,
                        "message": f"Deal {target_business_id} requires investment committee approval."
                    },
                    timeout=5.0
                )
                activity.logger.info("SSE notification pushed to OpenClaw")
        except Exception as e:
            activity.logger.warning(f"Could not push SSE notification: {e}")

    return {"status": "ready_for_review", "deal_id": target_business_id, "tenant_id": tenant_id}


# ============================================================================
# Activity 5: Sync Deal State to PostgreSQL (Already Production-Grade)
# ============================================================================

from app.database import async_session_maker
from sqlalchemy import update, select
from app.models import Deal

@activity.defn
async def sync_deal_state_to_postgres(target_business_id: str, new_status: str, tenant_id: str = None) -> dict:
    """
    Updates the PostgreSQL database to keep the Next.js UI in sync with Temporal.
    Returns full deal metadata so callers (e.g., Step 0 seller qualification)
    can access deal_name and seller_phone without a separate DB query.

    Phase 2.3: Now accepts tenant_id for tenant-scoped queries.
    """
    activity.logger.info(f"Syncing Deal {target_business_id} to status: {new_status} (tenant: {tenant_id})")
    async with async_session_maker() as session:
        # Build query with optional tenant filter for security
        query = update(Deal).where(Deal.id == target_business_id)
        if tenant_id:
            # Validate that the deal belongs to this tenant
            query = query.where(Deal.tenant_id == tenant_id)

        result = await session.execute(query.values(status=new_status))
        await session.commit()

        # Check if update affected any rows (tenant validation)
        if result.rowcount == 0 and tenant_id:
            activity.logger.warning(
                f"[Security] Deal {target_business_id} not found or tenant mismatch for tenant {tenant_id}"
            )

        # Fetch deal metadata for callers that need it (e.g., Step 0 seller call)
        select_query = select(Deal).where(Deal.id == target_business_id)
        if tenant_id:
            select_query = select_query.where(Deal.tenant_id == tenant_id)

        result = await session.execute(select_query)
        deal = result.scalar_one_or_none()

        if not deal:
            activity.logger.warning(f"Deal {target_business_id} not found for tenant {tenant_id}")
            return {
                "status": "error",
                "error": "Deal not found or tenant mismatch",
                "deal_id": target_business_id,
            }

        deal_name = deal.name if deal else target_business_id
        seller_phone = getattr(deal, "seller_phone", None) if deal else None
        valuation = deal.valuation if deal else None

    return {
        "status": "synced",
        "new_status": new_status,
        "deal_name": deal_name,
        "seller_phone": seller_phone,
        "valuation": valuation,
        "tenant_id": str(deal.tenant_id) if deal and deal.tenant_id else None,
    }


@activity.defn
async def run_retail_matchmaking(target_business_id: str, tenant_id: str = None) -> dict:
    """
    Executes post-acquisition growth analysis via the Matchmaker Agent.
    Identifies high-affinity audience segments and suggests the first growth campaign.

    Phase 2.3: Now accepts tenant_id for tenant-scoped DB queries.
    """
    activity.logger.info(f"[MATCH] Running Strategic Matchmaker for {target_business_id} (tenant: {tenant_id})")

    from app.agents.matchmaker import MatchmakerAgent
    from app.database import async_session_maker
    from app.models import Deal
    from sqlalchemy import select

    # In a real scenario, merchant_id would be mapped from target_business_id
    # (e.g., the ID of the new sub-account created for the acquired business)
    merchant_id = f"m_{target_business_id}"

    try:
        agent = MatchmakerAgent(merchant_id=merchant_id)

        # 1. Fetch acquired business profile for context (as 'product_data' abstraction)
        async with async_session_maker() as session:
            # Build query with optional tenant filter
            query = select(Deal).where(Deal.id == target_business_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)

            res = await session.execute(query)
            deal = res.scalar_one_or_none()

            if not deal:
                activity.logger.warning(f"Deal {target_business_id} not found for matchmaking (tenant: {tenant_id})")
                return {"status": "skipped", "reason": "Deal not found"}

            # Validate tenant ownership if tenant_id provided
            if tenant_id and str(deal.tenant_id) != str(tenant_id):
                activity.logger.error(
                    f"[Security] Tenant mismatch in matchmaking: deal tenant={deal.tenant_id}, request tenant={tenant_id}"
                )
                return {"status": "skipped", "reason": "Tenant mismatch"}

            product_data = {
                "id": target_business_id,
                "title": deal.name if deal else "Acquired Business",
                "type": "ACQUISITION_POST_MERGER",
                "valuation": deal.valuation if deal else "Unknown"
            }

            # 2. Run the analysis
            # Strategy: 'Clearance' abstraction for 'Growth Initial Push'
            analysis = await agent.get_optimal_audience(
                product_data=product_data,
                strategy="INITIAL_GROWTH_LEVERAGE",
                session=session
            )

            activity.logger.info(f"Matchmaker Analysis Complete for {target_business_id}: {analysis.get('reasoning')[:100]}...")

            return {
                "status": "success",
                "segments": analysis.get("target_segments"),
                "estimated_reach": analysis.get("estimated_reach"),
                "reasoning": analysis.get("reasoning"),
                "confidence": analysis.get("confidence"),
                "tenant_id": tenant_id
            }

    except Exception as e:
        activity.logger.error(f"Matchmaker Activity Failed: {e}")
        return {"status": "failed", "error": str(e)}

@activity.defn
async def emit_workflow_heartbeat(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Sends a progress heartbeat to Cephly's AgentBrain.
    Enables the Brain to monitor aBOS workflow progress and intervene if needed.
    """
    import os
    import httpx
    
    tenant_id = payload.get("tenant_id", "system")
    prompt = payload.get("prompt", "Workflow update")
    metadata = payload.get("metadata", {})
    
    gateway_url = os.getenv("OPENCLAW_GATEWAY_URL", "http://cephly-gateway:3001")
    api_key = os.getenv("GATEWAY_INTERNAL_KEY")
    
    activity.logger.info(f"Emitting Workflow Heartbeat for {tenant_id}: {prompt}")
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{gateway_url}/api/internal/heartbeat",
                json={
                    "tenant_id": tenant_id,
                    "prompt": prompt,
                    "metadata": metadata
                },
                headers={"Authorization": f"Bearer {api_key}"}
            )
            response.raise_for_status()
            return response.json()
    except Exception as e:
        activity.logger.error(f"Heartbeat failed: {e}")
        return {"status": "failed", "error": str(e)}


