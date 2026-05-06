import { createHash } from "crypto";

// Mocking the cache and pruning logic from supervisor.ts for isolated stress testing
const decisionCache = new Map<string, { content: string, timestamp: number }>();
const MAX_CACHE_SIZE = 1000;

function pruneCache() {
    if (decisionCache.size > MAX_CACHE_SIZE) {
        const firstKey = decisionCache.keys().next().value;
        if (firstKey) decisionCache.delete(firstKey);
    }
}

function getCacheKey(prompt: string): string {
    return createHash('sha256').update(prompt).digest('hex');
}

function runStressTest() {
    console.log("--- Phase 15 Performance Audit: DecisionCache Stress Test ---");

    const iterations = 5000;
    console.log(`Filling cache with ${iterations} items (Limit: ${MAX_CACHE_SIZE})...`);

    for (let i = 0; i < iterations; i++) {
        const prompt = `User prompt version ${i}`;
        const key = getCacheKey(prompt);
        decisionCache.set(key, { content: "mocked response", timestamp: Date.now() });
        pruneCache();
    }

    console.log(`Final Cache Size: ${decisionCache.size}`);

    if (decisionCache.size <= MAX_CACHE_SIZE) {
        console.log("✅ PASSED: Cache size strictly enforced. Memory leak prevented.");
    } else {
        console.log("❌ FAILED: Cache size exceeded limit!");
    }

    // Verify FIFO/LRU (sequential deletion)
    const keyZero = getCacheKey("User prompt version 0");
    if (!decisionCache.has(keyZero)) {
        console.log("✅ PASSED: Older items were evicted.");
    } else {
        console.log("❌ FAILED: Item 0 still exists in cache.");
    }
}

runStressTest();
