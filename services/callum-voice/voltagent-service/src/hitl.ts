import { abosEventBus } from './abosEventBus';

// Transient state for active calls
// In production, this might be in Redis or a DB table
const callStates: Record<string, {
    status: 'active' | 'paused' | 'escalated';
    lastUpdate: number;
}> = {};

export function getCallState(callId: string) {
    return callStates[callId] || { status: 'active', lastUpdate: Date.now() };
}

export async function pauseCall(callId: string) {
    console.log(`[HITL] Pausing call ${callId}`);
    callStates[callId] = { status: 'paused', lastUpdate: Date.now() };
    abosEventBus.emit('call_status_update', { callId, status: 'paused' });
    return { success: true, status: 'paused' };
}

export async function resumeCall(callId: string) {
    console.log(`[HITL] Resuming call ${callId}`);
    callStates[callId] = { status: 'active', lastUpdate: Date.now() };
    abosEventBus.emit('call_status_update', { callId, status: 'active' });
    return { success: true, status: 'active' };
}

export async function escalateToHuman(callId: string) {
    console.log(`[HITL] Escalating call ${callId} to human`);
    callStates[callId] = { status: 'escalated', lastUpdate: Date.now() };
    abosEventBus.emit('call_status_update', { callId, status: 'escalated' });

    // In a real system, this would trigger a SIP transfer or notify a human agent dashboard
    return { success: true, status: 'escalated', message: 'Handoff initiated' };
}
