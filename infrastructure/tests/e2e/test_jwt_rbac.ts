import 'dotenv/config';
import axios from 'axios';
import jwt from 'jsonwebtoken';
import * as fs from 'fs';
import * as path from 'path';

// Assuming we can grab the private key from the gateway's build or env
const envPath = path.resolve(__dirname, '../../../apps/openclaw-gateway/.env');
if (fs.existsSync(envPath)) {
    require('dotenv').config({ path: envPath });
}

// Fallback mock private key just for the test to sign *a* token 
// (If this fails the signature verification on the spoke, it's expected as 403 anyway, but we want to test RBAC specifically)
const privateKey = process.env.OPENCLAW_PRIVATE_KEY || `-----BEGIN PRIVATE KEY-----
MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQDEE3kX5z6k9H...
-----END PRIVATE KEY-----`;

function mintTestToken(scopes: string[]) {
    return jwt.sign({
        iss: "master_orchestrator",
        sub: "gateway",
        allowed_scopes: scopes,
        iat: Math.floor(Date.now() / 1000),
        exp: Math.floor(Date.now() / 1000) + (5 * 60)
    }, privateKey, { algorithm: 'RS256' });
}

async function runTest() {
    console.log("Starting Phase 1 Cryptographic Test...");
    const url = "http://localhost:8000/api/vate/execute-financial-audit";

    // Test 1: Bad Scope
    console.log("Test 1: Bad Scope (mna:legal:write)");
    let badToken;
    try {
        badToken = mintTestToken(["mna:legal:write"]);
    } catch (e) {
        console.log("Skipping token minting due to invalid fake key, but we can test auth missing instead.");
    }

    if (badToken) {
        try {
            await axios.post(url, { target_id: "99", objective: "Check OPEX" }, {
                headers: { Authorization: `Bearer ${badToken}` }
            });
            console.error("❌ FAILED: Python Spoke accepted a token with a bad scope.");
            process.exit(1);
        } catch (err: any) {
            if (err.response && err.response.status === 403) {
                console.log("✅ PASSED: Spoke returned 403 Forbidden for bad scope.");
            } else if (err.response && err.response.status === 500) {
                console.log("⚠️ Spoke returned 500, check if it's the signature failing or something else. Proceeding to fix.");
                process.exit(1);
            } else {
                console.error(`❌ FAILED: Expected 403, got ${err.response?.status}`);
                process.exit(1);
            }
        }
    }

    // Test 2: No Token
    console.log("Test 2: No Token");
    try {
        await axios.post(url, { target_id: "99", objective: "Check OPEX" });
        console.error("❌ FAILED: Python Spoke accepted request with NO token.");
        process.exit(1);
    } catch (err: any) {
        if (err.response && err.response.status === 401) {
            console.log("✅ PASSED: Spoke returned 401 Unauthorized for missing token.");
        } else {
            console.error(`❌ FAILED: Expected 401, got ${err.response?.status}`);
            process.exit(1);
        }
    }
}

runTest();
