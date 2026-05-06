import ws from 'k6/ws';
import { check, sleep } from 'k6';
import http from 'k6/http';

export const options = {
    stages: [
        { duration: '1m', target: 20 }, // ramp up to 20 users
        { duration: '3m', target: 20 }, // stay at 20 users
        { duration: '1m', target: 0 },  // scale down
    ],
    thresholds: {
        http_req_duration: ['p(95)<500'], // 95% of requests must complete below 500ms
        'ws_connecting{status:101}': ['count > 0'],
    },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8001';
const WS_URL = __ENV.WS_URL || 'ws://localhost:8001/ws';

export default function () {
    // 1. Test API endpoint (Dashboard Overview)
    const res = http.get(`${BASE_URL}/api/dashboard/overview`, {
        headers: { 'X-Organization-Id': 'test-org' },
    });
    check(res, { 'status is 200': (r) => r.status === 200 });

    // 2. Test WebSocket connection and message reception
    const url = `${WS_URL}/test-org/test-agent`;
    const params = { tags: { my_tag: 'hello' } };

    ws.connect(url, params, function (socket) {
        socket.on('open', () => {
            console.log('connected');
            socket.send(JSON.stringify({ event: 'ping' }));
        });

        socket.on('message', (data) => {
            console.log('Message received: ', data);
            const msg = JSON.parse(data);
            check(msg, { 'received pong': (m) => m.event === 'pong' });
            socket.close();
        });

        socket.on('close', () => console.log('disconnected'));
        socket.on('error', (e) => console.log('error: ', e.error()));

        // Wait for 10 seconds for messages then timeout
        socket.setTimeout(function () {
            console.log('10 seconds passed, closing');
            socket.close();
        }, 10000);
    });

    sleep(1);
}
