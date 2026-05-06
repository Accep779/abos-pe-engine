import axios from "axios";
import dotenv from "dotenv";

dotenv.config();

const PYTHON_BACKEND_URL = process.env.PYTHON_BACKEND_URL || "http://localhost:8001";

export interface SetterResult {
    success: boolean;
    appointment_booked: boolean;
    meeting_time?: string;
    next_action: string;
}

export async function runSetterAgent(callId: string, leadData: any, context: any): Promise<SetterResult> {
    console.log(`[SetterAgent] Processing appointment for lead: ${leadData.name}`);

    try {
        const response = await axios.post(
            `${PYTHON_BACKEND_URL}/api/voltagent/execute-skill`,
            {
                call_id: callId,
                skill_name: "setter",
                context: context,
                lead_data: leadData
            }
        );

        const result = response.data.result;

        return {
            success: response.data.success,
            appointment_booked: result.appointment_booked,
            meeting_time: result.meeting_time,
            next_action: response.data.next_action || "closing"
        };

    } catch (error) {
        console.error("[SetterAgent] Error booking appointment:", error);
        return {
            success: false,
            appointment_booked: false,
            next_action: "closing"
        };
    }
}
