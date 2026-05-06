"""
VATE MVP Flow Validation Test

This script tests the complete upload → match → review flow
by validating code structure and tracing the data flow.

Run with: python test_flow.py
"""

import sys
import io

# Capture warnings
import warnings
warnings.filterwarnings('ignore')

print("=" * 70)
print("VATE MVP FLOW VALIDATION TEST")
print("=" * 70)

errors = []
warnings_list = []
success = []

def check(name, condition, error_msg, warning_msg=None):
    """Check a condition and log result."""
    if condition:
        success.append(f"[PASS] {name}")
        return True
    else:
        if warning_msg:
            warnings_list.append(f"[WARN] {name}: {warning_msg}")
            return True
        else:
            errors.append(f"[FAIL] {name}: {error_msg}")
            return False

# Test 1: Backend Imports
print("\n1. BACKEND IMPORTS")
print("-" * 70)

try:
    from api.routers.companies import router as companies_router
    check("Companies router imports", True, "")
except Exception as e:
    check("Companies router imports", False, str(e))

try:
    from api.routers.review_queue import router as review_queue_router
    check("Review queue router imports", True, "")
except Exception as e:
    check("Review queue router imports", False, str(e))

try:
    from services.csv_importer import CSVImporter
    check("CSV importer imports", True, "")
except Exception as e:
    check("CSV importer imports", False, str(e))

try:
    from services.matcher import AIBuyerMatcher, get_matcher
    check("Matcher imports", True, "")
except Exception as e:
    check("Matcher imports", False, str(e))

try:
    from models import AIRecommendation, DealOpportunity, Company
    check("Models import", True, "")
except Exception as e:
    check("Models import", False, str(e))

# Test 2: API Routes
print("\n2. API ROUTE REGISTRATION")
print("-" * 70)

try:
    from api.main import fastapi_app
    from fastapi.routing import APIRoute

    routes = [(r.path, r.methods) for r in fastapi_app.routes if isinstance(r, APIRoute)]

    required_routes = [
        ("/api/companies/upload", "POST"),
        ("/api/companies/{client_id}/matches", "POST"),
        ("/api/review-queue/pending", "GET"),
        ("/api/review-queue/{recommendation_id}/review", "POST"),
    ]

    for path, method in required_routes:
        found = any(path == r[0] and method in r[1] for r in routes)
        check(f"Route {path}", found, f"Route not registered")

except Exception as e:
    check("API routes check", False, str(e))

# Test 3: CSV Importer Structure
print("\n3. CSV IMPORTER STRUCTURE")
print("-" * 70)

try:
    from services.csv_importer import CSVImporter

    # Check required methods
    required_methods = ['import_from_csv', '_map_columns', '_process_row']
    for method in required_methods:
        has_method = hasattr(CSVImporter, method)
        check(f"CSVImporter.{method}", has_method, f"Method missing")

    # Check column mappings
    importer = CSVImporter.__new__(CSVImporter)
    check("CSVImporter.COLUMN_MAPPINGS exists",
          hasattr(CSVImporter, 'COLUMN_MAPPINGS'),
          "COLUMN_MAPPINGS missing")

except Exception as e:
    check("CSV Importer structure", False, str(e))

# Test 4: Matcher Structure
print("\n4. MATCHER STRUCTURE")
print("-" * 70)

try:
    from services.matcher import AIBuyerMatcher

    # Check required methods
    required_methods = [
        'find_matching_buyers',
        'create_deal_opportunities',
        '_vector_search_buyers',
        '_generate_rationale'
    ]
    for method in required_methods:
        has_method = hasattr(AIBuyerMatcher, method)
        check(f"AIBuyerMatcher.{method}", has_method, f"Method missing")

except Exception as e:
    check("Matcher structure", False, str(e))

# Test 5: Database Schema Alignment
print("\n5. DATABASE SCHEMA ALIGNMENT")
print("-" * 70)

try:
    from models import AIRecommendation, DealOpportunity, Company
    from sqlalchemy import inspect

    # Check AIRecommendation has required columns
    ai_rec_cols = {c.name for c in AIRecommendation.__table__.columns}
    required_cols = ['id', 'deal_id', 'recommended_action', 'reasoning', 'confidence', 'status']
    for col in required_cols:
        check(f"AIRecommendation.{col}", col in ai_rec_cols, f"Column missing")

    # Check DealOpportunity has required columns
    deal_cols = {c.name for c in DealOpportunity.__table__.columns}
    required_deal_cols = ['id', 'seller_id', 'buyer_id', 'match_score', 'stage']
    for col in required_deal_cols:
        check(f"DealOpportunity.{col}", col in deal_cols, f"Column missing")

    # Check Company has embedding column
    company_cols = {c.name for c in Company.__table__.columns}
    check("Company.embedding", 'embedding' in company_cols, "embedding column missing")
    check("Company.client_id", 'client_id' in company_cols, "client_id column missing")

except Exception as e:
    check("Database schema", False, str(e))

# Test 6: Frontend API Integration
print("\n6. FRONTEND API INTEGRATION")
print("-" * 70)

# Handle running from backend directory
import os
if os.path.exists("../frontend/lib/api.ts"):
    frontend_api_file = "../frontend/lib/api.ts"
    upload_page = "../frontend/app/dashboard/upload/page.tsx"
    review_page = "../frontend/app/dashboard/review/page.tsx"
elif os.path.exists("frontend/lib/api.ts"):
    frontend_api_file = "frontend/lib/api.ts"
    upload_page = "frontend/app/dashboard/upload/page.tsx"
    review_page = "frontend/app/dashboard/review/page.tsx"
else:
    frontend_api_file = None

try:
    if frontend_api_file is None:
        raise FileNotFoundError("Cannot find frontend files")
    with open(frontend_api_file, 'r') as f:
        content = f.read()

    # Check reviewQueueApi exists
    check("reviewQueueApi defined",
          "reviewQueueApi" in content,
          "reviewQueueApi not found in api.ts")

    # Check required methods
    required_api_methods = [
        "getPending",
        "submitDecision",
        "getStats"
    ]
    for method in required_api_methods:
        check(f"reviewQueueApi.{method}",
              method in content,
              f"Method not found")

    # Check Upload page
    with open(upload_page, 'r') as f:
        upload_content = f.read()

    check("Upload page calls API",
          "fetch(" in upload_content and "companies/upload" in upload_content,
          "Upload not calling API")

    check("Upload triggers matching",
          "/matches" in upload_content,
          "Upload not triggering matching")

except Exception as e:
    check("Frontend API", False, str(e))

# Test 7: Review Queue Page
print("\n7. REVIEW QUEUE PAGE")
print("-" * 70)

try:
    if frontend_api_file is None:
        raise FileNotFoundError("Cannot find frontend files")
    with open(review_page, 'r') as f:
        review_content = f.read()

    check("Review page uses API",
          "reviewQueueApi" in review_content,
          "Not using reviewQueueApi")

    check("Review page handles loading",
          "isLoading" in review_content,
          "No loading state")

    check("Review page has approve handler",
          "handleApprove" in review_content,
          "No approve handler")

    check("Review page has reject handler",
          "handleReject" in review_content,
          "No reject handler")

except Exception as e:
    check("Review Queue page", False, str(e))

# Test 8: Data Flow Verification
print("\n8. DATA FLOW VERIFICATION")
print("-" * 70)

try:
    from services.matcher import AIBuyerMatcher
    import inspect

    # Check that create_deal_opportunities imports AIRecommendation
    source = inspect.getsource(AIBuyerMatcher.create_deal_opportunities)

    check("Matcher creates AIRecommendation",
          "AIRecommendation" in source,
          "AIRecommendation not created in matcher")

    check("Matcher sets recommended_action",
          "recommended_action" in source,
          "recommended_action not set")

    check("Matcher sets status=PENDING_REVIEW",
          "PENDING_REVIEW" in source,
          "status not set to PENDING_REVIEW")

except Exception as e:
    check("Data flow", False, str(e))

# Summary
print("\n" + "=" * 70)
print("TEST SUMMARY")
print("=" * 70)

if success:
    print(f"\nPassed: {len(success)} checks")
    for s in success[:10]:  # Show first 10
        print(f"  {s}")
    if len(success) > 10:
        print(f"  ... and {len(success) - 10} more")

if warnings_list:
    print(f"\nWarnings: {len(warnings_list)}")
    for w in warnings_list:
        print(f"  {w}")

if errors:
    print(f"\nFAILED: {len(errors)} checks")
    for e in errors:
        print(f"  {e}")

print("\n" + "=" * 70)
if not errors:
    print("OVERALL RESULT: PASS - Flow is properly wired")
    print("\nNext steps:")
    print("1. Ensure PostgreSQL with pgvector is running")
    print("2. Run migrations: alembic upgrade head")
    print("3. Ensure Ollama is running for embeddings")
    print("4. Start backend: uvicorn api.main:app --reload")
    print("5. Start frontend: npm run dev")
    print("6. Navigate to http://localhost:3000/dashboard/upload")
    sys.exit(0)
else:
    print("OVERALL RESULT: FAIL - Fix errors before testing")
    sys.exit(1)
