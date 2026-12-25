"""
NYXOR desktop search: type a question, get a short answer.
"open <text>" opens a Google search for that text.
"""

import os
import webbrowser
from urllib.parse import quote_plus

from openai import OpenAI

MODEL = os.getenv("NYXOR_AI_MODEL", "gemini-flash-latest")
client = OpenAI(
    api_key=os.getenv("GEMINI_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    timeout=60,
    max_retries=1,
)


def answer(question: str) -> str:
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": (
                "Answer briefly in 2-4 sentences. Reply in the same language as the "
                "question (Hindi, Hinglish or English).")},
            {"role": "user", "content": question},
        ],
    )
    return (resp.choices[0].message.content or "").strip() or "Jawab nahi mila."


def main() -> None:
    print("NYXOR desktop search. Sawal type karo. 'exit' se band karo.")
    while True:
        q = input("\nYou: ").strip()
        if not q:
            continue
        if q.lower() in ("exit", "quit"):
            break
        if q.lower().startswith("open "):
            webbrowser.open("https://www.google.com/search?q=" + quote_plus(q[5:]))
            continue
        try:
            print("NYXOR:", answer(q))
        except Exception as exc:
            print("Error:", exc)


if __name__ == "__main__":
    main()