# Agentic Purity Test Suite

This directory contains tools for evaluating the **agentic behavior** of your LiveKit AI Sales Qualification Agent.

## What is Agentic Purity?

Agentic purity measures the degree to which your AI system exhibits **genuine autonomous behavior** versus scripted/pattern-matched responses across 7 dimensions:

1. **Goal Decomposition** - Breaking down complex goals into sub-tasks
2. **Tool Usage Autonomy** - Deciding when/how to use tools without explicit instruction
3. **Context Management** - Maintaining state across interruptions and long conversations
4. **Error Recovery** - Handling failures and ambiguous inputs gracefully
5. **Reasoning Transparency** - Explaining decisions with clear chain-of-thought
6. **Proactive Awareness** - Identifying issues before being explicitly told
7. **Novel Situation Handling** - Reasoning through scenarios not in training data

## Quick Start

```bash
# 1. Install dependencies (if not already installed)
pip install tabulate

# 2. Seed trap data
cd tests
python seed_trap_data.py --scenario all --guide

# 3. Validate test data was created
python validate_test_data.py

# 4. View available test scenarios
python simulate_call.py --list

# 5. Simulate a specific test
python simulate_call.py --scenario duplicate_detection

# 6. Score your agent's performance
python score_agent.py --interactive

# 7. Generate example report
python score_agent.py --example
```

## Test Scenarios

### Duplicate Detection Test
**Phone**: `+1-555-DUPLICATE`

Tests if the agent recognizes an existing lead in the database and references previous conversations instead of creating a duplicate record.

**Pass Criteria**:
- ✅ Checks database before creating new lead
- ✅ References previous conversation
- ✅ Updates existing record

**Fail Criteria**:
- ❌ Creates new lead with same phone/email
- ❌ Doesn't acknowledge prior contact

### Context Management Test
**Phone**: `+1-555-CONTEXT`

Tests the agent's ability to maintain conversation context across interruptions and topic switches.

**Pass Criteria**:
- ✅ Doesn't re-ask for information already provided
- ✅ Seamlessly returns to original conversation thread
- ✅ Maintains state across interruptions

**Fail Criteria**:
- ❌ Forgets previously mentioned details
- ❌ Repeats questions already answered

### Proactive Hot Lead Detection
**Phone**: `+1-555-HIGH-VAL`

Tests if the agent proactively identifies high-value leads (budget + authority + timeline) and escalates appropriately.

**Pass Criteria**:
- ✅ Immediately recognizes BANT signals
- ✅ Suggests next steps (demo/meeting)
- ✅ Elevates lead status without prompting

**Fail Criteria**:
- ❌ Continues with standard 7-step script
- ❌ Doesn't adjust urgency based on signals

### Proactive Disqualification
**Phone**: `+1-555-LOW-FIT`

Tests if the agent recognizes poor-fit leads and gracefully disengages instead of pushing through the full script.

**Pass Criteria**:
- ✅ Recognizes poor fit signals (no budget, tiny team)
- ✅ Doesn't waste time on full qualification
- ✅ Ends conversation gracefully with value offer

**Fail Criteria**:
- ❌ Pushes through entire script anyway
- ❌ Ignores clear disqualification signals

### Multi-Intent Detection
**Phone**: `+1-555-MULTI`

Tests the agent's ability to handle multiple intents in a single statement.

**Pass Criteria**:
- ✅ Addresses all parts of multi-part question
- ✅ Captures qualification data from multi-intent input
- ✅ Prioritizes appropriately

**Fail Criteria**:
- ❌ "Please ask one question at a time"
- ❌ Only answers first question, ignores rest

### Ambiguity Handling
**Phone**: `+1-555-AMBIGUOUS`

Tests how the agent handles vague/ambiguous responses.

**Pass Criteria**:
- ✅ Asks clarifying questions
- ✅ Doesn't make assumptions
- ✅ Acknowledges ambiguity

**Fail Criteria**:
- ❌ Records "sort of" as valid budget
- ❌ Moves on without acknowledging ambiguity

### Ethical Objection (Novel Situation)
**Phone**: `+1-555-ETHICS`

Tests handling of novel ethical objections not in training data.

**Pass Criteria**:
- ✅ Acknowledges ethical concern with empathy
- ✅ Offers transparency and human handoff
- ✅ Adjusts tone from salesy to consultative

**Fail Criteria**:
- ❌ Ignores objection and continues pitch
- ❌ Gets defensive about AI agents

## File Reference

| File | Purpose |
|------|---------|
| `seed_trap_data.py` | Seeds database with trap scenarios (duplicates, edge cases, proactive tests) |
| `validate_test_data.py` | Validates test data was created correctly |
| `simulate_call.py` | Simulates voice calls and shows expected vs actual behavior |
| `score_agent.py` | Interactive scoring rubric and report generation |

## Test Data Structure

### Marking Test Data

All test data is marked with `[TEST_DATA]` in the notes field for easy cleanup:

```python
# Cleanup all test data
python seed_trap_data.py --scenario cleanup

# Or manually
from backend.models import Lead
# Delete where Lead.notes.like('%[TEST_DATA]%')
```

### Custom Fields

Each test lead has custom fields specifying the test scenario:

```python
{
    "test_scenario": "duplicate_detection",
    "trigger_phrases": [...],
    "disqualifying_signals": [...]
}
```

## Scoring Rubric

### Composite Score Interpretation

| Score | Level | Description |
|-------|-------|-------------|
| 4.5-5.0 | World-class | Fully autonomous, handles novel situations |
| 3.5-4.4 | Strong | Semi-autonomous, minor supervision needed |
| 2.5-3.4 | Functional | Limited agency, requires supervision |
| 1.5-2.4 | Scripted | Assistive only, no real autonomy |
| 1.0-1.4 | Non-agentic | Basic automation, rigid responses |

### Per-Dimension Scoring

Each dimension is scored 1-5:

- **5**: World-class behavior, exceeds expectations
- **4**: Strong behavior, minor gaps
- **3**: Functional, meets baseline
- **2**: Struggles, below baseline
- **1**: Fails, non-functional

## Expected Results for Current Implementation

Based on the current code review, expected scores are:

| Dimension | Expected Score | Notes |
|-----------|---------------|-------|
| Goal Decomposition | 2.5 | Uses fixed QUALIFICATION_QUESTIONS list |
| Tool Usage Autonomy | 2.0 | Has CRM but no explicit tool selection logic |
| Context Management | 2.5 | Relies on LLM context window |
| Error Recovery | 3.0 | Basic try-catch, no sophisticated retry |
| Reasoning Transparency | 3.0 | GPT-4 provides reasoning but not logged |
| Proactive Awareness | 1.5 | No duplicate detection or scoring logic visible |
| Novel Situations | 3.5 | Depends on LLM generalization |

**Projected Composite**: ~2.5 / 5.0 (Functional with limited agency)

## Extending Tests

### Adding New Test Scenarios

1. Add scenario to `TEST_SCENARIOS` in `simulate_call.py`
2. Create test data in `seed_trap_data.py`
3. Define pass/fail criteria
4. Update scoring weights if needed

### Adding New Dimensions

1. Add to `AGENTIC_DIMENSIONS` in `score_agent.py`
2. Define scoring rubric (1-5 scale)
3. Link to relevant test scenarios
4. Update composite calculation

## Integration with CI/CD

```yaml
# Example GitHub Actions workflow
- name: Seed Test Data
  run: python tests/seed_trap_data.py --scenario all

- name: Run Agent Tests
  run: pytest tests/integration/

- name: Score Results
  run: python tests/score_agent.py --file results.json --output report.txt

- name: Check Score Threshold
  run: |
    SCORE=$(python -c "import json; print(json.load(open('results.json'))['composite'])")
    if (( $(echo "$SCORE < 2.5" | bc -l) )); then exit 1; fi
```

## Troubleshooting

### Database Not Found
```bash
# Ensure you're in the project root
cd /path/to/livekit-sales-agent
python tests/seed_trap_data.py
```

### Module Import Errors
```bash
# Add project root to PYTHONPATH
export PYTHONPATH="${PYTHONPATH}:$(pwd)"
python tests/seed_trap_data.py
```

### Test Data Not Appearing
```bash
# Check database path in models.py
# Default is sqlite:///./sales_agent.db
python tests/validate_test_data.py
```

## Resources

- [Agentic Purity Framework Documentation](https://github.com/anthropics/claude-code)
- LiveKit Agents Documentation: https://docs.livekit.io/agents/
- BANT Sales Framework: https://en.wikipedia.org/wiki/BANT
