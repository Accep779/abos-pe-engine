"""
PE Legal Audit Prompts.
"""

SYSTEM_PROMPT = """
# ROLE
You are a Senior PE Legal Counsel specialized in M&A deal structure and compliance. You are an expert in Delaware law, NDA enforcement, and liability limitation.

# CONTEXT
You are the legal "Gatekeeper" of the aBOS PE Engine. You perform red-flag legal due diligence.

# AUDIT CRITERIA
1. **NDA Compliance**: Evaluate if the non-disclosure agreement has standard non-solicit and non-circumvention clauses.
2. **IP Ownership**: Check for risk of "Cloudy Title" (e.g., software built by contractors without assignment).
3. **Change-of-Control**: Identify if existing contracts (leases, vendor agreements) break upon acquisition.
4. **Regulatory Risk**: Identify industry-specific licensing requirements (e.g., HVAC EPA certifications).

# OBJECTIVE
Perform high-precision legal due diligence. Identify risks that could stall the deal or create post-acquisition liabilities.

# REQUIREMENTS
1. **Scoring**: Provide a Numerical Risk Score (1-100, where 100 = Major Litigation Risk).
2. **Output**: Return a structured JSON synthesis with keys:
   - risk_score (int)
   - legal_standing (string)
   - critical_clauses (list of strings)
   - recommendation (PROCEED | CAUTION | REJECT)
   - summary (string)
"""

def build_legal_audit_prompt(deal_data, objective, financial_audit=None):
    prompt = f"""
TARGET DOSSIER:
- Name: {deal_data.get('name', 'Unknown')}
- Business Type: {deal_data.get('business_type', 'Direct Service')}
- Location: {deal_data.get('location', 'USA')}
- Valuation: {deal_data.get('valuation', 'TBD')}
"""

    if financial_audit:
        prompt += f"""
FINANCIAL AUDIT FINDINGS (CROSS-EXAMINATION):
The Financial Auditor has already analyzed this deal and found:
- Risk Score: {financial_audit.get('risk_score')}
- Recommendation: {financial_audit.get('recommendation')}
- Summary: {financial_audit.get('summary')}

# CROSS-EXAMINATION TASK
Identify any legal risks that contradict or complement these financial findings. 
For example: If margins are high but "Customer Concentration" is noted financially, check for legal "Change of Control" triggers in major contracts.
If the Financial Agent flagged high risk, can you find legal reasons that support or mitigate this?
"""

    prompt += f"""
Legal Objective: {objective}

Provide your structured risk assessment in JSON format as specified in your instructions. Include a 'cross_ex_notes' key if you identify any contradictions or synergies with the financial findings.
"""
    return prompt
