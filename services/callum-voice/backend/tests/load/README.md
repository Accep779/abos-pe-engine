# Load Testing with k6

This directory contains load testing scripts using [k6](https://k6.io/).

## Prerequisites

1.  Install k6:
    *   **Windows**: `winget install k6` or download from [k6.io](https://k6.io/docs/get-started/installation/)
    *   **Mac**: `brew install k6`
    *   **Linux**: `sudo apt-get install k6` or equivalent.

## Running the Test

1.  Ensure the backend server is running locally on port 8000.
2.  Navigate to this directory:
    ```bash
    cd backend/tests/load
    ```
3.  Run the test:
    ```bash
    k6 run k6_load_test.js
    ```

## Configuration

*   Modify `k6_load_test.js` to adjust the `stages` (load profile).
*   Update `to_number`, `campaign_id`, etc., in the payload to match your database data if strictly verified.
