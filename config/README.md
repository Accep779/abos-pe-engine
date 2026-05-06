# Centralized Environment Configuration Templates

This directory serves as the "Master" repository for environment variable templates across the aBOS PE Engine monorepo.

### 🎯 Purpose
- **Hygiene**: Prevents configuration drift by centralizing the source of truth for required variables.
- **Onboarding**: Allows new developers to quickly identify all necessary configuration from a single location.
- **Security**: These are **templates only**. Your actual `.env` files containing real secrets should always remain in their respective service directories and **must never** be committed to Git.

### 📂 Master Template Index
- `temporal.env.example`: Template for the Cephly Temporal Backend.
- `voice.env.example`: Template for the Callum Voice / Voltagent services.
- `scraper.env.example`: Template for the VATE Scraper Backend.

### 🛠️ Usage
1. Find the relevant template in this folder.
2. Copy its contents to the `.env` file in the corresponding service directory.
3. Replace the placeholder values with your specific API keys and credentials.
