import { Pool } from "pg";
import dotenv from "dotenv";

dotenv.config();

const pool = new Pool({
    connectionString: process.env.DATABASE_URL
});

async function listTables() {
    try {
        const res = await pool.query(`
            SELECT table_name 
            FROM information_schema.tables 
            WHERE table_schema = 'public'
            ORDER BY table_name;
        `);
        console.log("Tables in 'public' schema:");
        res.rows.forEach(row => console.log("- " + row.table_name));

        console.log("\nAttempting direct query on voltagent_evaluations...");
        try {
            const countRes = await pool.query("SELECT COUNT(*) FROM voltagent_evaluations");
            console.log("✅ Success! Count:", countRes.rows[0].count);
        } catch (e: any) {
            console.error("❌ Failed direct query:", e.message);
        }
    } catch (e) {
        console.error("Error listing tables:", e);
    } finally {
        await pool.end();
    }
}

listTables();
