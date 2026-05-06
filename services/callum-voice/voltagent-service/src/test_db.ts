import { Pool } from "pg";
import dotenv from "dotenv";
import { randomUUID } from "crypto";

dotenv.config();

const pool = new Pool({
    connectionString: process.env.DATABASE_URL
});

async function test() {
    console.log("Testing database insertion into voltagent_evaluations...");
    const callId = "test-call-id-123";
    const evaluationId = randomUUID();

    try {
        const query = `
            INSERT INTO voltagent_evaluations (id, call_id, evaluation_type, score, criteria_results, feedback, created_at)
            VALUES ($1, $2, $3, $4, $5, $6, NOW())
            RETURNING *
        `;

        const result = await pool.query(query, [
            evaluationId,
            callId,
            "automated_sales_eval_mock",
            85,
            JSON.stringify({
                sentiment: 90,
                bant: 80,
                professionalism: 95,
                quality: 85
            }),
            "VERIFICATION: Direct DB test."
        ]);

        console.log("✅ Success:", result.rows[0]);
    } catch (e: any) {
        console.error("❌ Failed:", e.message);
        if (e.detail) console.error("Detail:", e.detail);
        if (e.constraint) console.error("Constraint:", e.constraint);
    } finally {
        await pool.end();
    }
}

test();
