import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
    stages: [
        { duration: '30s', target: 20 }, // Ramp up to 20 users
        { duration: '1m', target: 20 },  // Stay at 20 users
        { duration: '30s', target: 0 },  // Ramp down to 0
    ],
};

export default function () {
    const url = 'http://localhost:8000/api/calls/start';
    const payload = JSON.stringify({
        to_number: '+15550000000', // Use a dummy or test number
        campaign_id: 'test-campaign-id', // Replace with valid ID if needed
        lead_id: 'test-lead-id' // Replace with valid ID if needed
    });

    const params = {
        headers: {
            'Content-Type': 'application/json',
            // Add Authorization header if needed
        },
    };

    const res = http.post(url, payload, params);

    check(res, {
        'is status 200': (r) => r.status === 200,
        'transaction time < 500ms': (r) => r.timings.duration < 500,
    });

    sleep(1);
}
