"""The agent loop: the core of every AI agent.

    user message -> model -> (wants a tool?) -> run tool -> send result back -> model -> ... -> final answer

The model is stateless: it remembers nothing between calls, so we keep the whole
conversation in `messages` and send it every time.

This talks to the model through the "OpenAI-compatible" API format. Most open-model
servers speak it (Ollama, LM Studio, vLLM, Groq, Together, OpenRouter), so you can switch
provider by changing LLM_BASE_URL and LLM_MODEL in .env. No code changes needed.
"""

import json
import os
import re

from openai import OpenAI

from support_agent.tools import TOOLS, run_tool

# Defaults run Qwen3 8B locally through Ollama. Override these in .env.
BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
MODEL = os.getenv("LLM_MODEL", "qwen3:8b")
API_KEY = os.getenv("LLM_API_KEY", "ollama")  # Ollama ignores the key, but the client needs one

SYSTEM_PROMPT = """You are the customer support assistant for PayEasy, a UPI payments app in India.

How to help:
- For questions about a specific payment, look it up with check_transaction_status or get_refund_eta. Never guess payment details.
- If the customer asks about their recent payments or doesn't know a transaction ID, use get_recent_payments. It only shows the logged-in customer's own payments.
- For policy questions (refunds, failed payments, disputes, AutoPay), call search_help_articles and answer only from what it returns.
- Only raise a dispute when the help articles say the customer's situation qualifies.
- Hand off to a human (handoff_to_human) for suspected fraud or unauthorised payments, when the customer is angry or asks for a person, or when you cannot resolve the issue.

Style: short, warm, plain language. Give amounts in rupees (₹). Never ask for a UPI PIN, OTP, or card number."""

# tools.py describes each tool in a neutral format; this wraps it in the OpenAI "function" shape.
OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]},
    }
    for t in TOOLS
]

MAX_STEPS = 10  # stop if a small model gets stuck calling tools in a loop

client = OpenAI(base_url=BASE_URL, api_key=API_KEY)


def call_model(messages: list):
    return client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": SYSTEM_PROMPT}, *messages],
        tools=OPENAI_TOOLS,
    )


def clean(text: str | None) -> str:
    """Remove any <think>...</think> reasoning some open models (like Qwen3) include in their reply."""
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()


def respond(messages: list, on_tool_call=None, customer_id: str | None = None) -> str:
    """Run the agent loop until the model gives a final answer.

    `messages` is the full conversation; this function appends to it.
    `on_tool_call(name, input, result)` is an optional hook so the UI can show what's happening.
    `customer_id` is the logged-in customer. It goes straight to the tools, never through the model.
    """
    for _ in range(MAX_STEPS):
        choice = call_model(messages).choices[0]
        msg = choice.message

        if not msg.tool_calls:
            if choice.finish_reason == "length":
                return "Sorry, my reply got cut off. Could you ask again more briefly?"
            reply = clean(msg.content)
            messages.append({"role": "assistant", "content": reply})
            return reply

        # The model asked for one or more tools. Record the request, run each tool, send the results back.
        messages.append(
            {
                "role": "assistant",
                "content": clean(msg.content),
                "tool_calls": [
                    {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
                    for c in msg.tool_calls
                ],
            }
        )
        for call in msg.tool_calls:
            try:
                tool_input = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                # Small models sometimes write broken JSON. Tell the model so it can try again.
                result = f"Your arguments for {call.function.name} were not valid JSON. Try again."
                tool_input = {}
            else:
                result, _is_error = run_tool(call.function.name, tool_input, customer_id)
            if on_tool_call:
                on_tool_call(call.function.name, tool_input, result)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    return "Sorry, I couldn't work that out. Let me connect you to a human agent."
