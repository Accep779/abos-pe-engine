import dotenv from 'dotenv';
dotenv.config();

import express from 'express';
import { memoryProvider, getLeadMemory, updateLeadMemory, pool } from './memory';
import { orchestrateCall } from './supervisor';
import { evaluateCall } from './evaluation';
import { pauseCall, resumeCall, escalateToHuman } from './hitl';
import fs from 'fs';
import { createServer } from 'http';
import { abosEventBus } from './abosEventBus';
import axios from 'axios';
import cors from 'cors';

const CEPHLY_URL = process.env.CEPHLY_URL || 'http://cephly-temporal:8000';

function logError(msg: string, err: any) {
    const logMsg = `${new Date().toISOString()} - ${msg}: ${err.message}\n${err.stack}\n\n`;
    fs.appendFileSync('error.log', logMsg);
    console.error(msg, err);
}

const app = express();
app.use(cors());
app.use(express.json());

const port = process.env.PORT || 8005;

app.get('/health', (req, res) => {
    res.json({ status: 'ok' });
});

app.get('/', (req, res) => {
    res.json({
        name: "VoltAgent Gateway",
        status: "active",
        endpoints: ["/health", "/api/v1/intent", "/api/v1/stream/:session_id"]
    });
});

// Memory endpoints
app.get('/api/memory/:leadId', async (req, res) => {
    try {
        const memory = await getLeadMemory(req.params.leadId);
        res.json(memory);
    } catch (error) {
        console.error('Error fetching memory:', error);
        res.status(500).json({ error: 'Failed to fetch memory' });
    }
});

app.post('/api/memory/:leadId', async (req, res) => {
    try {
        const updated = await updateLeadMemory(req.params.leadId, req.body);
        res.json(updated);
    } catch (error) {
        console.error('Error updating memory:', error);
        res.status(500).json({ error: 'Failed to update memory' });
    }
});

// Orchestration endpoint
app.post('/api/orchestrate', async (req, res) => {
    try {
        const { call_id, lead_data, context, transcript } = req.body;

        if (!call_id || !lead_data) {
            return res.status(400).json({ error: 'Missing call_id or lead_data' });
        }

        const result = await orchestrateCall(call_id, lead_data, context, transcript);
        res.json(result);
    } catch (error) {
        console.error('Error during orchestration:', error);
        res.status(500).json({ error: 'Orchestration failed' });
    }
});

// Frontend UI bridge: Command Center -> Hub Intent Gateway
app.post('/api/v1/intent', async (req, res) => {
    try {
        const { session_id, message } = req.body;
        if (!session_id || !message) {
            return res.status(400).json({ error: 'Missing session_id or message' });
        }

        // Emit receipt of user intent
        abosEventBus.emit('agent_thought', {
            session_id,
            type: 'user_intent',
            message: `User Directive: ${message}`,
            timestamp: new Date().toISOString()
        });

        // Bridge to orchestrateCall using mock lead data for now, parsing intent from message
        const mockLeadData = { id: session_id, requested_action: message };

        // Asynchronously process so we don't block the UI
        orchestrateCall(session_id, mockLeadData, { objective: message }).then(result => {
            abosEventBus.emit('agent_thought', {
                session_id,
                type: 'orchestration_result',
                message: result.orchestration_log,
                timestamp: new Date().toISOString()
            });
        });

        res.json({ status: 'processing', session_id, response: 'Intent received and routed to orchestrator.' });
    } catch (error) {
        console.error('API Intent Error:', error);
        res.status(500).json({ error: 'Failed to process intent' });
    }
});

// Internal Bridge: Cephly/Vate -> Hub Thought Gateway
app.post('/api/v1/thought', (req, res) => {
    const { session_id, type, message, tool, agent_name, confidence, arguments: args, result, timestamp } = req.body;

    if (!session_id) {
        return res.status(400).json({ error: 'Missing session_id' });
    }

    abosEventBus.emit('agent_thought', {
        session_id,
        type: type || 'agent_reasoning',
        message,
        tool,
        agent_name,
        confidence,
        arguments: args,
        result,
        timestamp: timestamp || new Date().toISOString()
    });

    res.json({ status: 'emitted' });
});

// Evaluation endpoint
app.post('/api/evaluate/:callId', async (req, res) => {
    try {
        const { transcript } = req.body;
        const { callId } = req.params;

        if (!transcript || !Array.isArray(transcript)) {
            return res.status(400).json({ error: 'Missing or invalid transcript' });
        }

        const result = await evaluateCall(callId, transcript);
        if (result) {
            abosEventBus.emit('evaluation_finalized', result);
            res.json(result);
        } else {
            res.status(500).json({ error: 'Evaluation failed' });
        }
    } catch (error) {
        logError('Error during evaluation', error);
        res.status(500).json({ error: 'Evaluation failed' });
    }
});

app.get('/api/evaluations', async (req, res) => {
    try {
        const result = await pool.query('SELECT * FROM voltagent_evaluations ORDER BY created_at DESC LIMIT 50');
        res.json(result.rows);
    } catch (error) {
        logError('Error fetching evaluations', error);
        res.status(500).json({ error: 'Failed to fetch evaluations' });
    }
});

app.get('/api/evaluations/stats', async (req, res) => {
    try {
        const result = await pool.query(`
            SELECT 
                AVG(overall_score) as avg_score,
                COUNT(*) as total_evaluations
            FROM voltagent_evaluations
        `);
        res.json(result.rows[0]);
    } catch (error) {
        logError('Error fetching evaluation stats', error);
        res.status(500).json({ error: 'Failed to fetch evaluation stats' });
    }
});

// Advanced Analytics Endpoints

// Score trends over time (daily averages)
app.get('/api/analytics/trends', async (req, res) => {
    try {
        const days = parseInt(req.query.days as string) || 30;
        const result = await pool.query(`
            SELECT 
                DATE(created_at) as date,
                ROUND(AVG(overall_score)::numeric, 1) as avg_score,
                ROUND(AVG((criteria_scores->>'sentiment')::numeric)::numeric, 1) as avg_sentiment,
                ROUND(AVG((criteria_scores->>'bant')::numeric)::numeric, 1) as avg_bant,
                ROUND(AVG((criteria_scores->>'professionalism')::numeric)::numeric, 1) as avg_professionalism,
                ROUND(AVG((criteria_scores->>'quality')::numeric)::numeric, 1) as avg_quality,
                COUNT(*) as eval_count
            FROM voltagent_evaluations
            WHERE created_at >= NOW() - INTERVAL '1 day' * $1
            GROUP BY DATE(created_at)
            ORDER BY date ASC
        `, [days]);
        res.json(result.rows);
    } catch (error) {
        logError('Error fetching trends', error);
        res.status(500).json({ error: 'Failed to fetch trends' });
    }
});

// Score distribution (histogram buckets)
app.get('/api/analytics/distribution', async (req, res) => {
    try {
        const result = await pool.query(`
            SELECT 
                CASE 
                    WHEN overall_score >= 90 THEN 'excellent'
                    WHEN overall_score >= 75 THEN 'good'
                    WHEN overall_score >= 60 THEN 'average'
                    WHEN overall_score >= 40 THEN 'below_average'
                    ELSE 'poor'
                END as bucket,
                COUNT(*) as count
            FROM voltagent_evaluations
            GROUP BY 1
            ORDER BY 
                MIN(CASE 
                    WHEN overall_score >= 90 THEN 1
                    WHEN overall_score >= 75 THEN 2
                    WHEN overall_score >= 60 THEN 3
                    WHEN overall_score >= 40 THEN 4
                    ELSE 5
                END)
        `);
        res.json(result.rows);
    } catch (error) {
        logError('Error fetching distribution', error);
        res.status(500).json({ error: 'Failed to fetch distribution' });
    }
});

// Per-criteria averages
app.get('/api/analytics/criteria', async (req, res) => {
    try {
        const result = await pool.query(`
            SELECT 
                ROUND(AVG((criteria_scores->>'sentiment')::numeric)::numeric, 1) as sentiment,
                ROUND(AVG((criteria_scores->>'bant')::numeric)::numeric, 1) as bant,
                ROUND(AVG((criteria_scores->>'professionalism')::numeric)::numeric, 1) as professionalism,
                ROUND(AVG((criteria_scores->>'quality')::numeric)::numeric, 1) as quality,
                ROUND(AVG(overall_score)::numeric, 1) as overall
            FROM voltagent_evaluations
        `);
        res.json(result.rows[0]);
    } catch (error) {
        logError('Error fetching criteria', error);
        res.status(500).json({ error: 'Failed to fetch criteria' });
    }
});

// Top and bottom performers
app.get('/api/analytics/performers', async (req, res) => {
    try {
        const limit = parseInt(req.query.limit as string) || 5;
        const [topResult, bottomResult] = await Promise.all([
            pool.query(`
                SELECT id, call_id, overall_score, feedback_text, created_at
                FROM voltagent_evaluations 
                ORDER BY overall_score DESC 
                LIMIT $1
            `, [limit]),
            pool.query(`
                SELECT id, call_id, overall_score, feedback_text, created_at
                FROM voltagent_evaluations 
                ORDER BY overall_score ASC 
                LIMIT $1
            `, [limit])
        ]);
        res.json({
            top: topResult.rows,
            bottom: bottomResult.rows
        });
    } catch (error) {
        logError('Error fetching performers', error);
        res.status(500).json({ error: 'Failed to fetch performers' });
    }
});

// Rollout Configuration Endpoints
import { getRolloutConfig, updateRolloutConfig, setBroadcastFn } from './rollout';

app.get('/api/rollout/config', (req, res) => {
    res.json(getRolloutConfig());
});

app.put('/api/rollout/config', (req, res) => {
    try {
        const updated = updateRolloutConfig(req.body);
        res.json(updated);
    } catch (error) {
        logError('Rollout Config Error', error);
        res.status(500).json({ error: 'Failed to update rollout config' });
    }
});

// HITL Endpoints
app.post('/api/hitl/pause/:callId', async (req, res) => {
    try {
        const result = await pauseCall(req.params.callId);
        res.json(result);
    } catch (error) {
        logError('HITL Pause Error', error);
        res.status(500).json({ error: 'Failed to pause call' });
    }
});

app.post('/api/hitl/resume/:callId', async (req, res) => {
    try {
        const result = await resumeCall(req.params.callId);
        res.json(result);
    } catch (error) {
        logError('HITL Resume Error', error);
        res.status(500).json({ error: 'Failed to resume call' });
    }
});

app.post('/api/hitl/escalate/:callId', async (req, res) => {
    try {
        const result = await escalateToHuman(req.params.callId);
        res.json(result);
    } catch (error) {
        logError('HITL Escalate Error', error);
        res.status(500).json({ error: 'Failed to escalate call' });
    }
});

// PE Engine Seller Qualification Trigger
// Called by Cephly Temporal Activity → Here → LiveKit outbound call

app.post('/api/deals/:dealId/trigger-seller-call', async (req, res) => {
    const { dealId } = req.params;
    const { deal_name, seller_phone } = req.body;

    console.log(`[OpenClaw Gateway] Triggering seller call for Deal ${dealId} → ${seller_phone || 'NO PHONE'}`);

    if (!seller_phone) {
        console.warn(`[Gateway] No seller phone for Deal ${dealId}. Returning skip signal.`);
        return res.json({ status: 'skipped', reason: 'no_phone_number', deal_id: dealId });
    }

    // Emit to observability stream so Command Center can see it
    abosEventBus.emit('agent_thought', {
        session_id: dealId,
        type: 'seller_call_initiated',
        message: `Callum is calling the owner of ${deal_name || dealId} (${seller_phone}) to gauge exit interest.`,
        timestamp: new Date().toISOString()
    });

    // TODO: Integrate with LiveKit Outbound Call API when phone number is available
    // For now, log the intent and return triggered status
    // The PESellerQualificationSkill will handle the call once LiveKit dispatches it
    console.log(`[Gateway] Seller call request logged for Deal ${dealId}. LiveKit dispatch pending.`);

    res.json({
        status: 'triggered',
        deal_id: dealId,
        seller_phone,
        message: 'Outbound call initiated via Callum Voice'
    });
});

// --- PE Engine Acquisition Bridge ---

/**
 * Human-in-the-Loop Approval Bridge
 * Called by Command Center (Frontend) -> Here -> Cephly (Temporal)
 */
app.post('/deals/:dealId/approve', async (req, res) => {
    const { dealId } = req.params;
    const { workflow_id } = req.body;

    console.log(`[OpenClaw Gateway] Received approval request for Deal ${dealId}`);

    try {
        // Forward the signal to Cephly Temporal backbone
        const response = await axios.post(`${CEPHLY_URL}/api/deals/${dealId}/approve`, {
            workflow_id
        });

        abosEventBus.emit('agent_thought', {
            session_id: dealId,
            type: 'human_approval',
            message: `Human Approval Received: Deal ${dealId} has been cleared for acquisition.`,
            timestamp: new Date().toISOString()
        });

        res.json(response.data);
    } catch (error: any) {
        console.error(`[Gateway] Approval failed for Deal ${dealId}:`, error.message);
        res.status(error.response?.status || 500).json({
            error: 'Failed to signal Temporal workflow',
            details: error.message
        });
    }
});

/**
 * Deal Listing Proxy
 * Command Center -> Here -> Cephly (Temporal Backbone)
 */
app.get('/deals', async (req, res) => {
    console.log(`[OpenClaw Gateway] Fetching deals from ${CEPHLY_URL}`);
    try {
        const response = await axios.get(`${CEPHLY_URL}/api/deals/`, {
            params: req.query
        });
        res.json(response.data);
    } catch (error: any) {
        console.error(`[Gateway] Failed to fetch deals:`, error.message);
        res.status(error.response?.status || 500).json({
            error: 'Failed to fetch deals from backbone',
            details: error.message
        });
    }
});

/**
 * Generic Temporal Signal Proxy
 * Command Center -> Here -> Cephly (Temporal Backbone)
 */
app.post('/deals/temporal/signal', async (req, res) => {
    const { workflow_id, signal_name, payload } = req.body;
    console.log(`[OpenClaw Gateway] Routing signal ${signal_name} to ${workflow_id}`);

    try {
        const response = await axios.post(`${CEPHLY_URL}/api/deals/temporal/signal`, {
            workflow_id,
            signal_name,
            payload: payload || {}
        });
        res.json(response.data);
    } catch (error: any) {
        console.error(`[Gateway] Signal routing failed:`, error.message);
        res.status(error.response?.status || 500).json({
            error: 'Failed to route Temporal signal',
            details: error.message
        });
    }
});

// SSE Stream Endpoint (Real-time Observability)
app.get('/api/v1/stream/:session_id', (req, res) => {
    const { session_id } = req.params;

    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');
    res.flushHeaders();

    const onThought = (payload: any) => {
        if (payload.session_id === session_id) {
            res.write(`data: ${JSON.stringify(payload)}\n\n`);
        }
    };

    abosEventBus.on('agent_thought', onThought);

    req.on('close', () => {
        abosEventBus.off('agent_thought', onThought);
    });
});

const httpServer = createServer(app);

httpServer.listen(port, () => {
    console.log(`VoltAgent service running on port ${port} with SSE support`);
});
