import { evaluateCall } from "./evaluation";
import { getCallState } from "./hitl";
import { createHash } from "crypto";
import { abosEventBus } from "./abosEventBus";
import fs from "fs";
import path from "path";
import yaml from "js-yaml";
import jwt from "jsonwebtoken";
import dotenv from "dotenv";
import axios from "axios";
import { runSetterAgent } from "./setter_agent";

dotenv.config();

// Cache Config
const decisionCache = new Map<string, { content: string, timestamp: number }>();
const CACHE_TTL = 1000 * 60 * 60; // 1 hour

function getCacheKey(userPrompt: string): string {
    return createHash('md5').update(userPrompt).digest('hex');
}

function pruneCache() {
    const now = Date.now();
    for (const [key, value] of decisionCache.entries()) {
        if (now - value.timestamp > CACHE_TTL) {
            decisionCache.delete(key);
        }
    }
}

// Configuration
const CEPHLY_URL = process.env.CEPHLY_URL || "http://localhost:8000";
const OPENAI_API_KEY = process.env.OPENAI_API_KEY;
const OPENCLAW_PRIVATE_KEY = (process.env.OPENCLAW_PRIVATE_KEY || '').replace(/\\n/g, '\n');
const SKILLS_DIR = path.resolve(__dirname, '../../../../packages/shared-skills');

// --- Security Helpers (Granular RBAC) ---

interface SkillMetadata {
    required_scopes: string[];
    spoke_url?: string;
}

function getSkillMetadata(skillName: string): SkillMetadata {
    try {
        const skillPath = path.join(SKILLS_DIR, skillName, 'SKILL.md');
        if (!fs.existsSync(skillPath)) return { required_scopes: [] };

        const content = fs.readFileSync(skillPath, 'utf8');
        const match = content.match(/^---\n([\s\S]+?)\n---/);

        if (match) {
            const metadata: any = yaml.load(match[1]);
            return {
                required_scopes: metadata.required_scopes || [],
                spoke_url: metadata.spoke_url
            };
        }
    } catch (e) {
        console.error(`[Metadata Error] Failed to load metadata for ${skillName}:`, e);
    }
    return { required_scopes: [] };
}

function mintToken(scopes: string[], taskId?: string): string {
    if (!OPENCLAW_PRIVATE_KEY) {
        console.error("[SECURITY] OPENCLAW_PRIVATE_KEY is missing. Cannot sign tokens.");
        throw new Error("Missing Private Key");
    }

    const payload = {
        iss: 'abos-hub',
        sub: 'agentic-delegation',
        allowed_scopes: scopes,
        task_id: taskId,
        iat: Math.floor(Date.now() / 1000),
        exp: Math.floor(Date.now() / 1000) + (60 * 5) // 5m expiry
    };

    return jwt.sign(payload, OPENCLAW_PRIVATE_KEY, { algorithm: 'RS256' });
}

async function getSupervisorDecision(systemPrompt: string, userPrompt: string): Promise<string> {
    const cacheKey = getCacheKey(userPrompt);
    const cached = decisionCache.get(cacheKey);

    if (cached && (Date.now() - cached.timestamp < CACHE_TTL)) {
        console.log("[Supervisor] Cache HIT for orchestration decision.");
        return cached.content;
    }

    if (!OPENAI_API_KEY) {
        throw new Error("OPENAI_API_KEY not found");
    }

    try {
        const response = await axios.post(
            "https://api.openai.com/v1/chat/completions",
            {
                model: "gpt-4o",
                messages: [
                    { role: "system", content: systemPrompt },
                    { role: "user", content: userPrompt }
                ],
                response_format: { type: "json_object" }
            },
            {
                headers: {
                    "Authorization": `Bearer ${OPENAI_API_KEY}`,
                    "Content-Type": "application/json"
                }
            }
        );
        const content = response.data.choices[0].message.content;
        decisionCache.set(cacheKey, { content, timestamp: Date.now() });
        pruneCache();
        return content;
    } catch (error) {
        console.warn("[Supervisor] Primary model (gpt-4o) failed, falling back to gpt-4o-mini...");
        const fallbackResponse = await axios.post(
            "https://api.openai.com/v1/chat/completions",
            {
                model: "gpt-4o-mini",
                messages: [
                    { role: "system", content: systemPrompt },
                    { role: "user", content: userPrompt }
                ],
                response_format: { type: "json_object" }
            },
            {
                headers: {
                    "Authorization": `Bearer ${OPENAI_API_KEY}`,
                    "Content-Type": "application/json"
                }
            }
        );
        const content = fallbackResponse.data.choices[0].message.content;
        decisionCache.set(cacheKey, { content, timestamp: Date.now() });
        pruneCache();
        return content;
    }
}

function getAvailableSkills(): { name: string, description: string, spoke_url: string, required_scopes: string[] }[] {
    const skills: { name: string, description: string, spoke_url: string, required_scopes: string[] }[] = [];
    if (!fs.existsSync(SKILLS_DIR)) return skills;
    const dirs = fs.readdirSync(SKILLS_DIR);
    for (const dir of dirs) {
        const skillPath = path.join(SKILLS_DIR, dir, 'SKILL.md');
        if (fs.existsSync(skillPath)) {
            const content = fs.readFileSync(skillPath, 'utf8');
            const match = content.match(/^---\n([\s\S]+?)\n---/);
            if (match) {
                const metadata: any = yaml.load(match[1]);
                if (metadata && metadata.name && metadata.spoke_url) {
                    skills.push({
                        name: metadata.name,
                        description: metadata.description || '',
                        spoke_url: metadata.spoke_url,
                        required_scopes: metadata.required_scopes || []
                    });
                }
            }
        }
    }
    return skills;
}

function getSupervisorPrompt(): string {
    const skills = getAvailableSkills();
    const skillListStr = skills.map(s => `- ${s.name}: ${s.description}`).join('\n');
    const workerEnum = skills.map(s => `"${s.name}"`).concat(['"evaluate"', '"setter"']).join(' | ');

    return `
# ROLE
You are the Master Orchestrator for the aBOS PE M&A Engine.
Your role is to orchestrate complex deals by synthesizing "Targeted Briefs" and delegating them to highly specialized, parallel Agentic Workers (Financial, Legal, Sales).

# CONTEXT
You represent the Hub. You have a global view of the deal but do not have deep domain expertise.
You must break down the user's objective into specialized concurrent tasks.

Available Domain Skills from Registry:
${skillListStr || 'None. Fallback to default workers.'}

# OBJECTIVE
Route the incoming lead/event to the correct specialists. Synthesize a "Targeted Brief" that gives them a specific objective.
You can, and should, delegate to MULTIPLE specialists in parallel if the user's request spans multiple domains.

# OUTPUT FORMAT
Return a JSON object containing an array of tool calls:
{
  "plan": [
    {"label": "Determine parallel execution strategy", "status": "complete"},
    {"label": "Execute Financial Audit worker", "status": "active"},
    {"label": "Execute Legal Review worker", "status": "active"}
  ],
  "tool_calls": [
    {
      "tool": "delegate_worker",
      "parameters": {
        "worker_type": ${workerEnum || '"evaluate" | "setter"'},
        "context": {
          "objective": "Concise, outcome-oriented goal for the specialist",
          "search_keys": ["Strategic keys for their RAG tools"]
        },
        "reasoning": "Explain why this specific worker is needed for this deal."
      }
    }
  ]
}

# CONSTRAINTS
- Be precise. Only delegate if the specialty is required.
- If the user explicitly asks for both financial and legal, return two items in the tool_calls array.
`;
}

const EVALUATOR_PROMPT = `
# ROLE
You are the Quality Assurance Evaluator for the aBOS PE Engine.
Your job is to review the direct JSON output of specialized domain workers (Financial, Legal, etc.) against the original objective.

# OBJECTIVE
Determine if the worker's findings fulfill the user's requirements and meet high-quality standards (e.g., identifying anomalies, citing sources, providing actionable recommendations).

# OUTPUT FORMAT
Return a JSON object:
{
  "status": "pass" | "fail",
  "feedback": "If fail, provide specific, actionable feedback on what the agent needs to fix or look deeper into. If pass, leave empty."
}
`;

export interface OrchestrationResult {
    success: boolean;
    orchestration_log: string;
    final_state: any;
    next_action?: string;
}

export async function orchestrateCall(callId: string, leadData: any, context: any = {}, transcript: any[] = []): Promise<OrchestrationResult> {
    const prompt = `Objective context: ${JSON.stringify(context)}\nBreak down and delegate tasks based on: ${JSON.stringify(leadData)}`;
    const systemPrompt = getSupervisorPrompt();

    // 1. Get Orchestration Plan from Master LLM
    let content;
    try {
        content = await getSupervisorDecision(systemPrompt, prompt);
    } catch (error) {
        console.error("Orchestration decision failed:", error);
        return { success: false, orchestration_log: "Orchestration decision failed", final_state: context };
    }

    let orchestrationData;
    try {
        orchestrationData = JSON.parse(content);
    } catch (e) {
        return { success: false, orchestration_log: "Failed to parse LLM response", final_state: context };
    }

    // 2. Emit UI Planning Phase
    if (orchestrationData.plan) {
        abosEventBus.emit('agent_thought', {
            session_id: callId,
            type: 'planning',
            message: "Generated orchestrator parallel execution plan",
            plan_steps: orchestrationData.plan,
            timestamp: new Date().toISOString()
        });
    }

    // 3. Spawns parallel Temporal workflows
    if (orchestrationData.tool_calls && Array.isArray(orchestrationData.tool_calls)) {
        console.log(`[Master Orchestrator] Delegating to ${orchestrationData.tool_calls.length} parallel workers...`);

        const delegationPromises = orchestrationData.tool_calls.map(async (toolCall: any) => {
            if (toolCall.tool === "delegate_worker") {
                const { worker_type, context: skillContext, reasoning } = toolCall.parameters;
                let brief = {
                    target_id: leadData.id || "unknown",
                    objective: skillContext.objective || "Execute specialized task",
                    search_keys: skillContext.search_keys || [],
                    previous_feedback: ""
                };

                // Emit individual tool call reasoning
                abosEventBus.emit('agent_thought', {
                    session_id: callId,
                    type: 'agent_reasoning',
                    agent_name: 'MasterOrchestrator',
                    message: `Delegating to ${worker_type}: ${reasoning}`,
                    confidence: 0.95,
                    timestamp: new Date().toISOString()
                });

                let retries = 0;
                const MAX_RETRIES = 2;
                let workerResult;
                let passed = false;

                const availableSkills = getAvailableSkills();
                const matchedSkill = availableSkills.find(s => s.name === worker_type);

                while (retries <= MAX_RETRIES && !passed) {
                    abosEventBus.emit('agent_thought', {
                        session_id: callId,
                        type: 'tool_call',
                        tool: worker_type,
                        arguments: brief,
                        message: retries === 0 ? "Spawning background Temporal instance" : `Retrying worker (Attempt ${retries}): ${brief.previous_feedback}`,
                        timestamp: new Date().toISOString()
                    });

                    try {
                        // Route to the appropriate Temporal trigger
                        if (worker_type === 'evaluate') {
                            workerResult = await evaluateCall(callId, transcript);
                        } else if (worker_type === 'setter') {
                            // Fallback Setter Agent
                            workerResult = await runSetterAgent(callId, leadData, { ...context, ...skillContext, previous_feedback: brief.previous_feedback });
                        } else if (matchedSkill) {
                            const token = mintToken(matchedSkill.required_scopes || [], callId);
                            const res = await axios.post(matchedSkill.spoke_url, brief, {
                                headers: {
                                    'Authorization': `Bearer ${token}`
                                }
                            });
                            workerResult = res.data;
                        } else {
                            throw new Error(`Dynamic routing failed: Unknown skill '${worker_type}'`);
                        }

                        // --- Phase 4: Evaluator-Optimizer Loop ---
                        const evalPrompt = `Original Objective: ${brief.objective}\nWorker Result: ${JSON.stringify(workerResult)}`;
                        let evalContent = await getSupervisorDecision(EVALUATOR_PROMPT, evalPrompt);
                        let evalData;
                        try {
                            evalData = JSON.parse(evalContent);
                        } catch (e) {
                            evalData = { status: "pass", feedback: "" }; // default to pass if unparseable
                        }

                        abosEventBus.emit('agent_thought', {
                            session_id: callId,
                            type: 'evaluation',
                            tool: worker_type,
                            evaluation: evalData,
                            message: `Evaluated ${worker_type}: ${evalData.status.toUpperCase()} ${evalData.status === 'fail' ? '- ' + evalData.feedback.substring(0, 50) + '...' : ''}`,
                            timestamp: new Date().toISOString()
                        });

                        if (evalData.status === 'pass' || retries === MAX_RETRIES) {
                            passed = true;
                        } else {
                            retries++;
                            brief.previous_feedback = evalData.feedback;
                        }

                    } catch (err: any) {
                        abosEventBus.emit('agent_thought', {
                            session_id: callId,
                            type: 'error',
                            tool: worker_type,
                            message: err.message,
                            timestamp: new Date().toISOString()
                        });
                        return { worker_type, success: false, error: err.message };
                    }
                } // End While Loop

                abosEventBus.emit('agent_thought', {
                    session_id: callId,
                    type: 'tool_result',
                    tool: worker_type,
                    result: workerResult,
                    message: `Worker ${worker_type} finalized successfully`,
                    timestamp: new Date().toISOString()
                });

                return { worker_type, success: passed, result: workerResult };
            }
            return { worker_type: "unknown", success: false, error: "Invalid tool type" };
        });

        // 4. Wait for all parallel workers to complete
        const results = await Promise.all(delegationPromises);

        // 5. Update UI Plan to Complete
        if (orchestrationData.plan) {
            const completedPlan = orchestrationData.plan.map((step: any) => ({ ...step, status: 'complete' }));
            abosEventBus.emit('agent_thought', {
                session_id: callId,
                type: 'planning',
                message: "Parallel execution completed",
                plan_steps: completedPlan,
                timestamp: new Date().toISOString()
            });
        }

        return {
            success: true,
            orchestration_log: `Spawned ${orchestrationData.tool_calls.length} workers in parallel.`,
            final_state: { ...context, parallel_results: results },
        };
    }

    return { success: true, orchestration_log: "No parallel workers delegated", final_state: context };
}
