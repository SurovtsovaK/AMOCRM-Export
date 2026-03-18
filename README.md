# AMOCRM Export

Scripts for exporting leads/deal notes from amoCRM (v4) into Excel/CSV.

## Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. Auth configuration (not committed):
   - Create `tokens.json` in the project root (amo access/refresh tokens).
   - Create `config/settings.py` with OAuth client credentials (domain, client_id, client_secret, redirect_uri).

3. Run one of the exporters, for example:
   ```bash
   python export_prequal_5_leads.py
   ```

## Notes

This repo intentionally ignores local secrets (`tokens.json`, `config/settings.py`). Make sure you create them after cloning.

