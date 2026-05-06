import { Pool } from "pg";
import dotenv from "dotenv";

dotenv.config();

const pool = new Pool({
    connectionString: process.env.DATABASE_URL
});

async function listColumns() {
    try {
        const res = await pool.query(`
            SELECT column_name, data_type 
            FROM information_schema.columns 
            WHERE table_name = 'voltagent_evaluations'
            ORDER BY ordinal_position;
        `);
        console.log("Columns in 'voltagent_evaluations':");
        res.rows.forEach(row => console.log(`- ${row.column_name} (${row.data_type})`));
    } catch (e) {
        console.error("Error listing columns:", e);
    } finally {
        await pool.end();
    }
}

listColumns();
