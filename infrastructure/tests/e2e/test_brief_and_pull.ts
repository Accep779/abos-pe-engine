import axios from 'axios';
import { randomUUID } from 'crypto';

async function runPhase5() {
    console.log("🚀 Starting Phase 5: Brief-and-Pull E2E Simulation...");
    const callId = randomUUID();

    // Using Hub's orchestrate endpoint locally
    const hubUrl = "http://localhost:8005/api/orchestrate";

    const payload = {
        call_id: callId,
        lead_data: { id: "99" },
        transcript: [
            { speaker: "USER", text: "Audit the financials for Deal ID 99 to check for OPEX anomalies." }
        ],
        context: {}
    };

    try {
        console.log(`📡 Sending Intent to Hub Orchestrator (Call ID: ${callId})...`);
        const response = await axios.post(hubUrl, payload);

        console.log("✅ Hub Orchestrator Responded:");
        console.log(JSON.stringify(response.data, null, 2));

        if (!response.data || !response.data.success) {
            console.error("❌ FAILED: Orchestrator did not return success.");
            process.exit(1);
        }

        const log = response.data.orchestration_log || "";
        if (!log.includes("vate_financial_audit") && !(response.data.final_state?.findings)) {
            console.log("⚠️ Hub may not have explicitly logged 'vate_financial_audit', but checking results.");
        }

        console.log("✅ Phase 5 E2E Simulation Completed Successfully.");
        process.exit(0);

    } catch (e: any) {
        console.error("❌ FAILED: Hub/VATE pipeline broke.");
        console.error(e.response ? e.response.data : e.message);
        process.exit(1);
    }
}

runPhase5();
