# VATE MVP Implementation Plan
## Goal: Fully Functional End-to-End Product

---

## Current State Analysis

### What's Working
| Component | Status | Notes |
|-----------|--------|-------|
| Backend API Structure | ✅ | FastAPI app with routers wired |
| Database Models | ✅ | SQLAlchemy models with pgvector support |
| AI Matching Engine | ✅ | Real vector similarity using pgvector |
| Embedding Service | ✅ | Ollama + OpenAI/Gemini failover |
| Review Queue API | ✅ | `/api/review-queue/*` endpoints exist |
| Frontend Structure | ✅ | Next.js 15, Tailwind, shadcn/ui |
| Sidebar Navigation | ✅ | Simplified for MVP |
| Review Queue UI | ✅ | Page created with mock data |

### What's Missing/Broken
| Component | Status | Issue |
|-----------|--------|-------|
| Database Migrations | ⚠️ | Migration exists but may not match models |
| Upload Page | ❌ | No `/dashboard/upload` page exists |
| CSV Upload API | ❌ | No bulk company upload endpoint |
| Company Matching Trigger | ❌ | No API to trigger matching after upload |
| Frontend API Integration | ⚠️ | Review queue uses mock data |
| Authentication | ⚠️ | Mock auth in frontend, needs wiring |
| Deal Creation Flow | ❌ | Missing link between match → deal → review |
| AIRecommendation Creation | ❌ | No code creates AIRecommendation records |

---

## Implementation Phases

### Phase 1: Database Alignment (Day 1)
**Goal**: Ensure database schema matches models

1. **Audit Migrations vs Models**
   - Compare `backend/models.py` with migration file
   - Identify discrepancies (missing `AIRecommendation` table, field mismatches)
   - Create new migration if needed

2. **Key Tables Required**
   - `companies` - With pgvector embedding column
   - `deal_opportunities` - Match results
   - `ai_recommendations` - For review queue
   - `users` - Authentication
   - `external_buyers` - Buyer database

3. **Verification Steps**
   - Run migrations
   - Test pgvector extension enabled
   - Verify embedding storage/retrieval

---

### Phase 2: Upload & Ingestion (Day 1-2)
**Goal**: Bank can upload portfolio CSV → Companies created with embeddings

**Backend Tasks**:
1. **Create CSV Upload Endpoint** (`backend/api/routers/companies.py`)
   - `POST /companies/upload` - Accept multipart CSV
   - Parse CSV columns: name, industry, revenue, description, etc.
   - Create Company records with role='SELLER'

2. **Generate Embeddings on Upload**
   - Trigger embedding generation for each company
   - Store embedding in `company.embedding` (pgvector)
   - Update status to 'INDEXED' when complete

3. **Background Processing** (Optional for MVP)
   - Use FastAPI BackgroundTasks for embedding generation
   - Or process synchronously if < 100 companies

**Frontend Tasks**:
1. **Create Upload Page** (`frontend/app/dashboard/upload/page.tsx`)
   - Drag-and-drop CSV upload component
   - Column mapping UI (if CSV columns don't match)
   - Progress indicator for upload + embedding
   - Preview of parsed companies before confirm

2. **Add API Method** (`frontend/lib/api.ts`)
   - `companiesApi.uploadCSV(file: File): Promise<UploadResult>`

**Testing**:
- Upload sample CSV with 5-10 companies
- Verify embeddings generated
- Check companies appear in database

---

### Phase 3: AI Matching Pipeline (Day 2-3)
**Goal**: Upload → Automatic AI Matching → Deals Created

**Backend Tasks**:
1. **Matching Trigger** (`backend/services/matcher.py`)
   - After company upload, trigger `find_matching_buyers()`
   - Search against:
     - Portfolio companies with role='BUYER'
     - External buyers table

2. **Deal Creation** (`backend/intelligence/deal_manager.py`)
   - `create_deal_opportunities()` already exists
   - Creates deals in 'PENDING_REVIEW' stage
   - Need to ALSO create `AIRecommendation` records for review queue

3. **Create AIRecommendation Records** (NEW)
   - After creating deals, create AIRecommendation for each
   - Status: 'PENDING_REVIEW'
   - Include reasoning, confidence, recommended_action

4. **New Endpoint** (`backend/api/routers/companies.py`)
   - `POST /companies/{id}/match` - Trigger matching manually
   - Called automatically after upload

**Frontend Tasks**:
1. **Trigger Matching**
   - After successful upload, call match endpoint
   - Show "AI is analyzing..." loading state
   - Redirect to Review Queue when complete

**Testing**:
- Upload seller company
- Verify matches found
- Verify deals created in PENDING_REVIEW
- Verify AIRecommendations created

---

### Phase 4: Review Queue Integration (Day 3-4)
**Goal**: Review Queue UI shows real data from backend

**Backend Tasks**:
1. **Review Queue API** (`backend/api/routers/review_queue.py`)
   - Already exists but verify it joins with deals properly
   - Ensure `GET /review-queue/pending` returns full deal details
   - Ensure `POST /review-queue/{id}/review` updates deal status

2. **Deal Approval/Rejection** (`backend/api/routers/deals.py`)
   - Add endpoints for approve/reject if not present
   - Update deal stage: PENDING_REVIEW → APPROVED/REJECTED
   - Create DealStageHistory records

**Frontend Tasks**:
1. **Wire Up Review Queue** (`frontend/app/dashboard/review/page.tsx`)
   - Replace mock data with API call to `/review-queue/pending`
   - Implement approve/reject handlers
   - Show loading states

2. **Add API Methods** (`frontend/lib/api.ts`)
   - `reviewQueueApi.getPending(): Promise<ReviewItem[]>`
   - `reviewQueueApi.submitDecision(id, decision, notes): Promise<void>`

**Testing**:
- Review queue shows uploaded company's matches
- Approve a deal → Status changes to APPROVED
- Reject a deal → Status changes to REJECTED
- Dashboard stats update

---

### Phase 5: Dashboard & Analytics (Day 4-5)
**Goal**: Dashboard shows real metrics

**Backend Tasks**:
1. **Dashboard Stats Endpoint** (`backend/api/routers/analytics.py`)
   - `GET /analytics/dashboard-stats`
   - Return:
     - Pending review count
     - Approved count (this month)
     - Match rate average
     - Recent activity

**Frontend Tasks**:
1. **Dashboard Data** (`frontend/app/dashboard/page.tsx`)
   - Replace "--" with real API calls
   - Fetch stats on mount
   - Show recent matches from review queue

2. **Quick Actions**
   - Upload Portfolio → Link to /dashboard/upload
   - Review AI Matches → Link to /dashboard/review
   - Browse Companies → Link to /dashboard/companies

**Testing**:
- Dashboard shows real counts
- Stats update after approve/reject

---

### Phase 6: Authentication (Day 5-6)
**Goal**: Real login/logout, protected routes

**Backend Tasks**:
1. **Auth Endpoints** (`backend/api/routers/auth.py` - CREATE)
   - `POST /auth/login` - JWT token generation
   - `POST /auth/register` - User creation
   - `GET /auth/me` - Current user
   - Password hashing with bcrypt

2. **JWT Middleware**
   - Protect all /api/* routes (except /health)
   - Validate token, set current_user

**Frontend Tasks**:
1. **Login Page** (`frontend/app/login/page.tsx`)
   - Email/password form
   - Call login API
   - Store token in localStorage

2. **Auth Context** (`frontend/app/contexts/auth-context.tsx`)
   - Wire up to real API instead of mock
   - Handle token expiration
   - Auto-redirect if not authenticated

**Testing**:
- Can register new user
- Can login
- Protected routes redirect to login
- Token persists across reloads

---

### Phase 7: Companies & Deals Pages (Day 6-7)
**Goal**: Full CRUD for companies and deals

**Backend Tasks**:
1. **Companies API** - Verify complete:
   - `GET /companies` - List with pagination
   - `GET /companies/{id}` - Detail
   - `POST /companies` - Create single
   - `PUT /companies/{id}` - Update
   - `DELETE /companies/{id}` - Delete

2. **Deals API** - Verify complete:
   - `GET /deals` - List deals
   - `GET /deals/{id}` - Deal detail
   - `POST /deals/{id}/status` - Update stage
   - `GET /deals/{id}/thoughts` - AI reasoning log

**Frontend Tasks**:
1. **Companies Page** (`frontend/app/dashboard/companies/page.tsx`)
   - List all companies
   - Search/filter
   - View company detail modal

2. **Deals Page** (`frontend/app/dashboard/deals/page.tsx`)
   - List all deals
   - Filter by stage (Pending, Approved, Rejected)
   - View deal detail

**Testing**:
- Can browse companies
- Can view deal details
- Stage transitions work

---

### Phase 8: Polish & E2E Testing (Day 7-8)
**Goal**: Production-ready polish

1. **Error Handling**
   - Toast notifications for errors
   - Retry logic for failed requests
   - Graceful degradation

2. **Loading States**
   - Skeleton loaders for all pages
   - Progress indicators for long operations

3. **Validation**
   - CSV format validation
   - Field validation on forms
   - File type/size limits

4. **E2E Testing**
   - Full flow: Upload → Match → Review → Approve
   - Test with 10+ companies
   - Test edge cases (no matches, empty CSV, etc.)

---

## Files to Create/Modify

### New Files to Create
```
backend/
├── api/routers/auth.py                    # Authentication endpoints
└── services/csv_importer.py               # CSV parsing & validation

frontend/
├── app/dashboard/upload/page.tsx          # CSV upload page
├── app/login/page.tsx                     # Login page
└── lib/api.ts additions                   # reviewQueueApi methods
```

### Files to Modify
```
backend/
├── api/main.py                            # Add auth router, remove old startup
├── api/routers/companies.py               # Add upload endpoint
├── api/routers/review_queue.py            # Fix any issues
├── api/routers/deals.py                   # Add approve/reject
├── intelligence/deal_manager.py           # Add AIRecommendation creation
└── models.py                              # Verify AIRecommendation table

frontend/
├── app/dashboard/page.tsx                 # Wire up real data
├── app/dashboard/review/page.tsx          # Replace mock with API
├── components/Sidebar.tsx                 # Link to upload
├── lib/api.ts                             # Add reviewQueueApi
└── contexts/auth-context.tsx              # Real auth
```

---

## Critical Dependencies

1. **PostgreSQL with pgvector**
   - Must have pgvector extension installed
   - Test: `SELECT * FROM pg_extension WHERE extname = 'vector'`

2. **Ollama (for embeddings)**
   - Running locally or accessible via network
   - Model: nomic-embed-text (or configured model)
   - Test: `curl http://localhost:11434/api/embeddings -d '{"model":"nomic-embed-text","prompt":"test"}'`

3. **Node.js & Python**
   - Node 20+ for frontend
   - Python 3.11+ for backend

---

## Testing Checklist

### End-to-End Flow
- [ ] Register new bank user
- [ ] Login
- [ ] Upload CSV with seller companies
- [ ] See "AI analyzing" progress
- [ ] Go to Review Queue
- [ ] See AI-generated matches with scores
- [ ] Review rationale
- [ ] Approve a match
- [ ] Reject a match
- [ ] See deals move to appropriate stages
- [ ] Dashboard shows updated stats

### Edge Cases
- [ ] Empty CSV upload
- [ ] CSV with missing columns
- [ ] Duplicate company names
- [ ] No matching buyers found
- [ ] Large CSV (100+ companies)
- [ ] Network failure during upload
- [ ] Invalid login credentials

---

## Success Criteria

The MVP is **fully functional** when:

1. ✅ Bank can upload portfolio via CSV
2. ✅ AI automatically finds matches using vector similarity
3. ✅ Matches appear in Review Queue with rationale
4. ✅ User can approve/reject with one click
5. ✅ Approved deals move to next stage
6. ✅ Dashboard shows real-time stats
7. ✅ Authentication protects all routes
8. ✅ No mock data - everything is real

---

## Timeline Summary

| Phase | Days | Deliverable |
|-------|------|-------------|
| 1. Database | 1 | Migrations aligned |
| 2. Upload | 1-2 | CSV → Companies with embeddings |
| 3. Matching | 2-3 | Auto-match pipeline |
| 4. Review Queue | 3-4 | Working approval flow |
| 5. Dashboard | 4-5 | Real metrics |
| 6. Auth | 5-6 | Login/protected routes |
| 7. CRUD | 6-7 | Companies/Deals pages |
| 8. Polish | 7-8 | Production ready |

**Total: 8 days for full MVP**

---

## Next Steps

1. Review this plan
2. Approve or request changes
3. I will implement Phase 1 first
4. We test each phase before proceeding
5. Exit plan mode and begin implementation

**Ready to begin Phase 1?**
