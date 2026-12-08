# Fintech Support Agent

An AI customer-support agent for a UPI payments app ("PayEasy", a made-up company).
It answers payment questions using live transaction data, answers policy questions from a
help center, raises disputes, and hands off to a human for fraud or upset customers.

## How it works

```
You: "TXN1002 failed but money got deducted"
        │
        ▼
   agent loop (support_agent/agent.py)
        │  sends the conversation + tool list to the model
        ▼
   Model: "call check_transaction_status(TXN1002)"
        │
        ▼
   tools.py runs the function → result goes back to the model
        │
        ▼
   Model: "call search_help_articles('failed but debited')"
        │
        ▼
   Model writes the final answer
```

| File | What it is |
|---|---|
| `support_agent/agent.py` | The agent loop and system prompt |
| `support_agent/tools.py` | Tool functions + the schemas the model sees |
| `support_agent/cli.py` | Terminal chat |
| `data/payments.db` | SQLite database: 10,000 fake payments, 500 customers, refunds |
| `data/help_articles.md` | Fake help-center articles |
| `scripts/generate_payments.py` | Rebuilds `payments.db` (same data every run) |
| `tests/` | Tool tests (no API calls) |

## Model

It runs **Qwen3 8B**, an open-source model, on your own Mac through [Ollama](https://ollama.com).
It's free, private and needs no API key. The code uses the OpenAI-compatible API format, so you can
switch to another provider (LM Studio, Groq, Together, OpenRouter, vLLM) by setting `LLM_BASE_URL`,
`LLM_MODEL` and `LLM_API_KEY` in a `.env` file. See `.env.example`.

## Setup

Needs Python 3.10 or newer, and about 6 GB of free disk space for the model.

```bash
brew install ollama
brew services start ollama   # runs Ollama in the background (stop: brew services stop ollama)
ollama pull qwen3:8b         # downloads the model, about 5 GB

cd ~/Code/fintech-support-agent
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Data

All data is made up. `data/payments.db` has three tables:

| Table | Rows | What's in it |
|---|---|---|
| `customers` | 500 | ID, name, city |
| `payments` | 10,000 | Amount, merchant, UPI/card/AutoPay, status, time (last 90 days) |
| `refunds` | 584 | Refund status and dates |

TXN1001 to TXN1004 are hand-written examples; the rest (up to TXN11000) are generated.
To rebuild it: `python scripts/generate_payments.py`. To explore it: `sqlite3 data/payments.db`.

## Run

```bash
python -m pytest                 # tool tests, free
python -m support_agent.cli      # chat with the agent (free, runs locally)
python -m support_agent.cli --customer C002   # log in as a different customer (C001 to C500)
```

Customers can only see their own payments. Another customer's transaction ID gets the same
"No transaction found" answer as an ID that doesn't exist.

Things to try as C001 (the default):
- `show my recent payments`
- `show my failed payments where money was taken`
- `my payment TXN1002 failed but money got deducted`
- `how do I cancel autopay?`

Things to try as C002 (`python -m support_agent.cli --customer C002`):
- `when will I get my refund for TXN1004?`
- `I see a payment TXN1003 I never made!!`

## Roadmap

- [x] Week 1: agent loop, tools, fake data, terminal chat
- [x] Week 1: SQLite database with 10,000 generated payments
- [ ] Week 1: real RAG: embeddings + Chroma instead of keyword search
- [ ] Week 2: FastAPI backend + Flutter chat UI with streaming
- [ ] Week 2: eval set: 50-100 test conversations scored automatically
- [ ] Week 3: improve prompts/retrieval from failed evals, demo video
