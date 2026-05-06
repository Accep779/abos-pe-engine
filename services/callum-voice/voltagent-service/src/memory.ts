import { Pool, PoolClient } from "pg";
import dotenv from "dotenv";

dotenv.config();

// Define the interface locally since we can't import it
export interface MemoryProvider {
    get(key: string): Promise<{ value: string } | null>;
    set(key: string, value: string): Promise<void>;
}

// PostgreSQL connection
export const pool = new Pool({
    connectionString: process.env.DATABASE_URL
});

class PostgresMemoryProvider implements MemoryProvider {
    private client: Pool;
    private table: string;

    constructor(client: Pool, table: string) {
        this.client = client;
        this.table = table;
    }

    async get(key: string): Promise<{ value: string } | null> {
        const query = `SELECT value FROM ${this.table} WHERE key = $1`;
        const result = await this.client.query(query, [key]);

        if (result.rows.length === 0) {
            return null;
        }

        return { value: result.rows[0].value };
    }

    async set(key: string, value: string): Promise<void> {
        const query = `
      INSERT INTO ${this.table} (key, value, updated_at)
      VALUES ($1, $2, NOW())
      ON CONFLICT (key)
      DO UPDATE SET value = $2, updated_at = NOW()
    `;
        await this.client.query(query, [key, value]);
    }
}

export const memoryProvider = new PostgresMemoryProvider(pool, "voltagent_memory");

// Memory functions
export async function getLeadMemory(leadId: string) {
    const memory = await memoryProvider.get(`lead:${leadId}`);

    if (!memory) {
        return {
            conversations: [],
            total_calls: 0,
            last_call_date: null,
            qualification_status: "unknown"
        };
    }

    return JSON.parse(memory.value);
}

export async function updateLeadMemory(leadId: string, callData: any) {
    const existing = await getLeadMemory(leadId);

    const updated = {
        conversations: [
            ...existing.conversations,
            {
                call_id: callData.call_id,
                date: callData.date,
                outcome: callData.outcome,
                qualification_score: callData.qualification_score,
                summary: callData.summary
            }
        ].slice(-10),  // Keep last 10 conversations
        total_calls: existing.total_calls + 1,
        last_call_date: callData.date,
        qualification_status: callData.qualification_status || existing.qualification_status
    };

    await memoryProvider.set(`lead:${leadId}`, JSON.stringify(updated));

    return updated;
}
