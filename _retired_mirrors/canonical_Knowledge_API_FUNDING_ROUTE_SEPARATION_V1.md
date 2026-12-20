# API Route Distinction — Corrected

Effective: 2026-12-15

There are two separate billing routes:

1. **ChatGPT Workspace route**  
   ChatGPT/Workspace model and tool activity. This consumes Workspace credits.

2. **OpenAI API route**  
   Requests sent to `https://api.openai.com/v1` through the existing Project Brain API credential. This consumes the OpenAI API project balance, including the authorized grant credits.

For Fabrica Ultima census and research work, use the **OpenAI API route**. Do not use ChatGPT Workspace calls for that work.

Use the existing API credential and ledger. Do not create or rotate a key. Do not add a new approval layer, scheduler, barrier, or fallback. Record the job ID, model, response ID, usage, and route in the existing ledger.

This distinction is about billing route identification only. It is not a work blocker.
