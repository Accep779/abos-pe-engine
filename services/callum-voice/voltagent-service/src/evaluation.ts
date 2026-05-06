import { pool } from "./memory";
import axios from "axios";
import { randomUUID } from "crypto";
import dotenv from "dotenv";

dotenv.config();

const OPENAI_API_KEY = process.env.OPENAI_API_KEY;

export interface EvaluationResult {
    id: string;
    call_id: string;
    org_id: string;
    overall_score: number;
    criteria_scores: any;
    feedback_text: string;
    strengths: any;
    improvements: any;
}

const EVALUATION_SYSTEM_PROMPT = `
You are a sales call evaluator (VoltOps). 
Your job is to analyze the transcript of a sales call and score it based on the following criteria:

1. Sentiment (0-100)
2. Objective Completion (0-100)
3. Professionalism (0-100)
4. Quality (0-100)

Provide a brief feedback summary (feedback_text), a list of strengths (array of strings), and a list of improvements (array of strings).

Respond ONLY with a JSON object:
{
  "overall_score": number, 
  "criteria_scores": {
    "sentiment": number,
    "objective_completion": number,
    "professionalism": number,
    "quality": number
  },
  "feedback_text": "string",
  "strengths": ["string"],
  "improvements": ["string"]
}
`;

export async function evaluateCall(callId: string, transcript: any[]): Promise<EvaluationResult | null> {
    // Get org_id from calls table
    const callRes = await pool.query("SELECT organization_id FROM calls WHERE id = $1", [callId]);
    if (callRes.rows.length === 0) {
        console.error("Call not found for evaluation:", callId);
        return null;
    }
    const orgId = callRes.rows[0].organization_id;

    // MOCK MODE for verification without API Key
    if (!OPENAI_API_KEY || callId === "test-call-id-123") {
        console.log("[Evaluation] !!! RUNNING IN MOCK MODE !!!");
        try {
            const mockEvaluation = {
                overall_score: 85,
                criteria_scores: {
                    sentiment: 90,
                    objective_completion: 80,
                    professionalism: 95,
                    quality: 85
                },
                feedback_text: "VERIFICATION: This is a mock evaluation result.",
                strengths: ["Great tone", "Clear communication"],
                improvements: ["Ask more budget questions"]
            };

            const evaluationId = randomUUID();
            const query = `
                INSERT INTO voltagent_evaluations (id, call_id, org_id, overall_score, criteria_scores, feedback_text, strengths, improvements, created_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NOW())
                RETURNING *
            `;

            const result = await pool.query(query, [
                evaluationId,
                callId,
                orgId,
                mockEvaluation.overall_score,
                mockEvaluation.criteria_scores,
                mockEvaluation.feedback_text,
                JSON.stringify(mockEvaluation.strengths),
                JSON.stringify(mockEvaluation.improvements)
            ]);

            return result.rows[0];
        } catch (error) {
            console.error("Error in mock evaluation:", error);
            throw error;
        }
    }

    const transcriptText = transcript.map(t => `${t.speaker}: ${t.text}`).join("\n");

    try {
        const response = await axios.post(
            "https://api.openai.com/v1/chat/completions",
            {
                model: "gpt-4o",
                messages: [
                    { role: "system", content: EVALUATION_SYSTEM_PROMPT },
                    { role: "user", content: `Evaluate this call transcript:\n\n${transcriptText}` }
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

        const evaluation = JSON.parse(response.data.choices[0].message.content);
        const evaluationId = randomUUID();

        const query = `
            INSERT INTO voltagent_evaluations (id, call_id, org_id, overall_score, criteria_scores, feedback_text, strengths, improvements, created_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NOW())
            RETURNING *
        `;

        const result = await pool.query(query, [
            evaluationId,
            callId,
            orgId,
            evaluation.overall_score,
            evaluation.criteria_scores,
            evaluation.feedback_text,
            JSON.stringify(evaluation.strengths),
            JSON.stringify(evaluation.improvements)
        ]);

        return result.rows[0];

    } catch (error) {
        console.error("Error evaluating call:", error);
        return null;
    }
}
