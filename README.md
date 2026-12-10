# JanSetu AI (Code Relay 5.0, AI for Bharat, Governance & Public Services)

Agent-prepared, citizen-consented, officer-approved public-service complaints.
**Synthetic data only. No API keys needed.**

## Run
    pip install -r requirements.txt
    uvicorn app:app --reload      # open http://localhost:8000

## What is built
- Multilingual (Hindi/English/Odia keywords) complaint understanding, department routing from a configurable directory, duration and priority extraction
- Consent read-back before anything is filed; STOP erases personal data
- Simulated department connector with queue and retry; idempotency key stops duplicates on offline retry
- Incident clustering (same department + place share one incident ID)
- SLA escalation, officer approve/reassign/resolve, append-only audit trail
- Failure paths: low confidence goes to a human, emergency keywords alert a human, connector down queues the request

## Pillars
Privacy & Consent, Inclusive Access, Low-bandwidth & Offline, Auditability & Human Oversight, Interoperability (connector contract).

## Demo script (3 min)
1. Hindi outage chip, Prepare, confirm Yes, officer Approve.
2. Failure path: click Connector down, file a second complaint, show "pending", click Connector up + Retry.
3. Click Unclear: no routing, handed to a human. Show the audit trail.

## Next steps
Swap keyword matching for Bhashini speech + an LLM extractor; IVR/SMS gateway; real department APIs.
