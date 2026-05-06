import { Pool } from "pg";
import dotenv from "dotenv";
import { randomUUID } from "crypto";

dotenv.config();

const pool = new Pool({
    connectionString: process.env.DATABASE_URL
});

async function setup() {
    console.log("Setting up test call...");

    try {
        // Ensure an organization exists
        const orgResult = await pool.query("SELECT id FROM organizations LIMIT 1");
        const orgId = orgResult.rows[0]?.id || randomUUID();

        if (orgResult.rows.length === 0) {
            await pool.query("INSERT INTO organizations (id, name, slug, created_at, updated_at) VALUES ($1, $2, $3, NOW(), NOW())", [orgId, "Test Org", "test-org-" + Date.now()]);
        }

        // Ensure a lead exists
        const leadId = randomUUID();
        await pool.query("INSERT INTO leads (id, organization_id, name, phone, created_at, updated_at) VALUES ($1, $2, $3, $4, NOW(), NOW())", [leadId, orgId, "Test Lead", "1234567890"]);

        // Insert the test call
        const callId = "test-call-id-123";
        // Check if exists
        const exists = await pool.query("SELECT id FROM calls WHERE id = $1", [callId]);
        if (exists.rows.length === 0) {
            await pool.query(`
                INSERT INTO calls (id, organization_id, lead_id, from_number, to_number, status, direction, created_at, updated_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, NOW(), NOW())
            `, [callId, orgId, leadId, "123", "456", "completed", "outbound"]);
            console.log("✅ Test call inserted.");
        } else {
            console.log("ℹ️ Test call already exists.");
        }

    } catch (e) {
        console.error("❌ Failed to setup test call:", e);
    } finally {
        await pool.end();
    }
}

setup();
