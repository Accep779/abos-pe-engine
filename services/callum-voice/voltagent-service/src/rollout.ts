// Broadcast function injected from index.ts to avoid circular dependency
let broadcastFn: ((event: string, data: any) => void) | null = null;

export function setBroadcastFn(fn: (event: string, data: any) => void) {
    broadcastFn = fn;
}

export interface RolloutConfig {
    enabled: boolean;
    percentage: number; // 0-100
    allowlist: string[]; // org_ids always included
    blocklist: string[]; // org_ids always excluded
    updatedAt: string;
}

// In-memory config (in production, use a DB table or config service)
let config: RolloutConfig = {
    enabled: true,
    percentage: 100,
    allowlist: [],
    blocklist: [],
    updatedAt: new Date().toISOString(),
};

export function getRolloutConfig(): RolloutConfig {
    return { ...config };
}

export function updateRolloutConfig(updates: Partial<RolloutConfig>): RolloutConfig {
    config = {
        ...config,
        ...updates,
        updatedAt: new Date().toISOString(),
    };
    console.log(`[Rollout] Config updated: enabled=${config.enabled}, percentage=${config.percentage}%`);
    if (broadcastFn) broadcastFn('rollout_config_update', config);
    return { ...config };
}

/**
 * Determines if a specific call/org should be processed by VoltAgent.
 * Used by the supervisor before orchestrating.
 */
export function shouldProcessCall(orgId: string): boolean {
    if (!config.enabled) return false;
    if (config.blocklist.includes(orgId)) return false;
    if (config.allowlist.includes(orgId)) return true;

    // Percentage-based rollout using deterministic hash
    if (config.percentage >= 100) return true;
    if (config.percentage <= 0) return false;

    const hash = simpleHash(orgId);
    return (hash % 100) < config.percentage;
}

function simpleHash(str: string): number {
    let hash = 0;
    for (let i = 0; i < str.length; i++) {
        const char = str.charCodeAt(i);
        hash = ((hash << 5) - hash) + char;
        hash = hash & hash; // Convert to 32-bit int
    }
    return Math.abs(hash);
}
