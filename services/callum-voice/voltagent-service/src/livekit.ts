/**
 * LiveKit SIP Outbound Call Integration
 * Phase 1.1: LiveKit SIP Outbound Call API
 *
 * This module handles outbound voice calls to sellers via LiveKit SIP trunking.
 */

import { RoomServiceClient, Room, AccessToken } from 'livekit-server-sdk';
import { v4 as uuidv4 } from 'uuid';
import type { CallStatus } from './types/call-session';

// ============================================================================
// Configuration
// ============================================================================

const LIVEKIT_URL = process.env.LIVEKIT_URL || '';
const LIVEKIT_API_KEY = process.env.LIVEKIT_API_KEY || '';
const LIVEKIT_API_SECRET = process.env.LIVEKIT_API_SECRET || '';
const SIP_CALL_TIMEOUT = parseInt(process.env.SIP_CALL_TIMEOUT || '90000', 10); // 90 seconds
const TWILIO_FROM_NUMBER = process.env.TWILIO_FROM_NUMBER || '';

// Validate configuration
function validateConfig(): void {
    if (!LIVEKIT_URL) {
        throw new Error('LIVEKIT_URL is required');
    }
    if (!LIVEKIT_API_KEY) {
        throw new Error('LIVEKIT_API_KEY is required');
    }
    if (!LIVEKIT_API_SECRET) {
        throw new Error('LIVEKIT_API_SECRET is required');
    }
}

// ============================================================================
// Types
// ============================================================================

export interface OutboundCallRequest {
    deal_id: string;
    deal_name: string;
    seller_phone: string;
    caller_id?: string;
}

export interface OutboundCallResult {
    success: boolean;
    session_id?: string;
    room_name?: string;
    error?: string;
}

export interface CallSessionRecord {
    id: string;
    deal_id: string;
    room_name: string;
    participant_identity: string;
    sip_uri: string;
    status: CallStatus;
    started_at: Date;
    ended_at?: Date;
    duration_seconds: number;
    error_message?: string;
    qualification_result?: Record<string, any>;
}

export enum CallStatus {
    INITIATED = 'initiated',
    RINGING = 'ringing',
    CONNECTED = 'connected',
    DISCONNECTED = 'disconnected',
    FAILED = 'failed',
    TIMEOUT = 'timeout',
    NO_ANSWER = 'no_answer',
    COMPLETED = 'completed'
}

// ============================================================================
// LiveKit Client
// ============================================================================

let roomServiceClient: RoomServiceClient | null = null;

function getRoomServiceClient(): RoomServiceClient {
    if (!roomServiceClient) {
        validateConfig();
        roomServiceClient = new RoomServiceClient(LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET);
    }
    return roomServiceClient;
}

// ============================================================================
// Helper Functions
// ============================================================================

/**
 * Generate a unique room name tied to the deal ID.
 * Format: seller-qual-{deal_id}-{timestamp}
 */
export function generateRoomName(dealId: string): string {
    const timestamp = Date.now();
    return `seller-qual-${dealId}-${timestamp}`;
}

/**
 * Format a phone number into SIP URI format.
 * E.164 format: +1XXXXXXXXXX -> sip:+1XXXXXXXXXX@trunk
 */
export function formatSipUri(phoneNumber: string, trunkId?: string): string {
    // Remove any non-digit characters except +
    const cleaned = phoneNumber.replace(/[^\d+]/g, '');

    // Ensure E.164 format
    const e164 = cleaned.startsWith('+') ? cleaned : `+1${cleaned}`;

    // Return SIP URI
    if (trunkId) {
        return `sip:${e164}@${trunkId}`;
    }
    return `sip:${e164}`;
}

/**
 * Generate a participant identity for the seller.
 */
export function generateParticipantIdentity(dealId: string): string {
    return `seller-${dealId}`;
}

/**
 * Create a JWT token for the AI agent to join the room.
 */
export function createAgentToken(roomName: string, identity: string = 'ai-agent'): string {
    validateConfig();

    const token = new AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET, {
        identity: identity,
        name: 'PE Seller Qualification Agent',
        metadata: JSON.stringify({
            type: 'ai_agent',
            created_at: new Date().toISOString()
        })
    });

    token.addGrant({
        room: roomName,
        roomJoin: true,
        roomAdmin: true,
        canPublish: true,
        canSubscribe: true,
        canPublishData: true
    });

    return token.toJwt();
}

// ============================================================================
// Core Functions
// ============================================================================

/**
 * Create a LiveKit room for the call.
 */
export async function createCallRoom(roomName: string, dealId: string): Promise<Room> {
    const client = getRoomServiceClient();

    // Create room with metadata
    const room = await client.createRoom({
        name: roomName,
        emptyTimeout: SIP_CALL_TIMEOUT / 1000, // Convert to seconds
        maxParticipants: 2, // Seller + AI agent
        metadata: JSON.stringify({
            deal_id: dealId,
            type: 'seller_qualification',
            created_at: new Date().toISOString()
        })
    });

    console.log(`[LiveKit] Created room ${roomName} for deal ${dealId}`);
    return room;
}

/**
 * Dispatch a SIP outbound call to the seller's phone.
 */
export async function dispatchSipOutbound(
    roomName: string,
    phoneNumber: string,
    callerId?: string
): Promise<{ success: boolean; error?: string }> {
    const client = getRoomServiceClient();

    try {
        const sipUri = formatSipUri(phoneNumber);
        const caller = callerId || TWILIO_FROM_NUMBER;

        // Create SIP participant in the room
        // This triggers the outbound call via the configured SIP trunk
        await client.createSipParticipant({
            roomName: roomName,
            sipUri: sipUri,
            participantIdentity: generateParticipantIdentity(roomName.split('-')[2]), // Extract deal_id
            participantName: 'Seller',
            // The caller ID shown to the seller
            callerId: caller,
            // Ring timeout
            ringTimeout: Math.floor(SIP_CALL_TIMEOUT / 1000),
            // Wait for the participant to answer
            waitUntilAnswered: false
        });

        console.log(`[LiveKit] Dispatched SIP call to ${phoneNumber} for room ${roomName}`);
        return { success: true };
    } catch (error: any) {
        console.error(`[LiveKit] SIP dispatch failed:`, error);
        return { success: false, error: error.message };
    }
}

/**
 * Create a call session record in the database.
 * Note: This should be replaced with actual database insert.
 */
export async function createCallSession(
    dealId: string,
    roomName: string,
    participantIdentity: string,
    sipUri: string
): Promise<string> {
    const sessionId = uuidv4();

    // TODO: Insert into call_sessions table
    // await db.insert('call_sessions', {
    //     id: sessionId,
    //     deal_id: dealId,
    //     room_name: roomName,
    //     participant_identity: participantIdentity,
    //     sip_uri: sipUri,
    //     status: CallStatus.INITIATED,
    //     started_at: new Date()
    // });

    console.log(`[LiveKit] Created call session ${sessionId} for deal ${dealId}`);
    return sessionId;
}

/**
 * Update call session status.
 * Note: This should be replaced with actual database update.
 */
export async function updateCallSessionStatus(
    sessionId: string,
    status: CallStatus,
    metadata?: Partial<CallSessionRecord>
): Promise<void> {
    // TODO: Update call_sessions table
    // await db.update('call_sessions', sessionId, {
    //     status: status,
    //     ...metadata,
    //     updated_at: new Date()
    // });

    console.log(`[LiveKit] Updated session ${sessionId} to ${status}`);
}

// ============================================================================
// Main Entry Point
// ============================================================================

/**
 * Initiate an outbound call to a seller.
 * This is the main function called by the Cephly Temporal activity.
 */
export async function initiateOutboundCall(
    request: OutboundCallRequest
): Promise<OutboundCallResult> {
    const { deal_id, deal_name, seller_phone, caller_id } = request;

    try {
        // Validate configuration
        validateConfig();

        // Generate unique identifiers
        const roomName = generateRoomName(deal_id);
        const participantIdentity = generateParticipantIdentity(deal_id);
        const sipUri = formatSipUri(seller_phone);

        console.log(`[LiveKit] Initiating outbound call for Deal ${deal_id}`);
        console.log(`[LiveKit] Phone: ${seller_phone}, Room: ${roomName}`);

        // Step 1: Create the room
        const room = await createCallRoom(roomName, deal_id);

        // Step 2: Create call session record
        const sessionId = await createCallSession(
            deal_id,
            roomName,
            participantIdentity,
            sipUri
        );

        // Step 3: Update status to RINGING
        await updateCallSessionStatus(sessionId, CallStatus.RINGING);

        // Step 4: Dispatch the SIP call
        const dispatchResult = await dispatchSipOutbound(roomName, seller_phone, caller_id);

        if (!dispatchResult.success) {
            // Call dispatch failed
            await updateCallSessionStatus(sessionId, CallStatus.FAILED, {
                error_message: dispatchResult.error
            });

            return {
                success: false,
                session_id: sessionId,
                room_name: roomName,
                error: dispatchResult.error || 'SIP dispatch failed'
            };
        }

        // Success
        return {
            success: true,
            session_id: sessionId,
            room_name: roomName
        };

    } catch (error: any) {
        console.error(`[LiveKit] Error initiating call for Deal ${deal_id}:`, error);

        return {
            success: false,
            error: error.message || 'Unknown error'
        };
    }
}

/**
 * Handle SIP call status events from webhooks.
 * Called by the webhook handler when LiveKit sends status updates.
 */
export async function handleSipCallStatusEvent(
    roomName: string,
    event: string,
    data: Record<string, any>
): Promise<void> {
    console.log(`[LiveKit] Received event ${event} for room ${roomName}`, data);

    // TODO: Implement event handling based on event type
    // - room_started: Update session to INITIATED
    // - participant_joined: Update session to CONNECTED
    // - participant_left: Update session to DISCONNECTED or FAILED
    // - room_finished: Update session to COMPLETED

    // The webhook handler will also need to signal the Temporal workflow
}

// ============================================================================
// Exports
// ============================================================================

export default {
    initiateOutboundCall,
    handleSipCallStatusEvent,
    createAgentToken,
    generateRoomName,
    formatSipUri,
    CallStatus
};