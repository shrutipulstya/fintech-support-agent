"""Chat with the agent in your terminal.

Run from the project folder:  python -m support_agent.cli
"""

import openai
from dotenv import load_dotenv

load_dotenv()  # loads LLM_* settings from .env (if any) before the client is created

from support_agent.agent import respond  # noqa: E402

GREY, BLUE, RESET = "\033[90m", "\033[94m", "\033[0m"


def show_tool_call(name, tool_input, result):
    preview = result if len(result) < 160 else result[:160] + "..."
    print(f"{GREY}  [tool] {name}({tool_input}) -> {preview}{RESET}")


def main():
    print("PayEasy support (type 'quit' to exit)")
    print("Try: 'my payment TXN1002 failed but money got deducted'\n")
    messages = []
    while True:
        try:
            user_text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if user_text.lower() in {"quit", "exit"}:
            break
        if not user_text:
            continue

        turn_start = len(messages)
        messages.append({"role": "user", "content": user_text})
        try:
            reply = respond(messages, on_tool_call=show_tool_call)
        except openai.APIConnectionError:
            print("Can't reach the model server. Is Ollama running? Try: brew services start ollama")
            del messages[turn_start:]  # drop this half-finished turn
            continue
        except openai.NotFoundError:
            print("Model not found. Download it with: ollama pull qwen3:8b (or check LLM_MODEL in .env)")
            break
        except openai.AuthenticationError:
            print("The model server rejected your API key. Check LLM_API_KEY in .env.")
            break
        except openai.RateLimitError:
            print("Rate limited. Wait a minute and try again.")
            del messages[turn_start:]  # drop this half-finished turn
            continue
        print(f"{BLUE}Bot:{RESET} {reply}\n")


if __name__ == "__main__":
    main()
