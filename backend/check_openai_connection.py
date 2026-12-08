
import os

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")
model = os.getenv("LLM_MODEL", "gpt-6-luna")
base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

if not api_key:
    raise RuntimeError("OPENAI_API_KEY is missing in .env")

client = OpenAI(
    api_key=api_key,
    base_url=base_url,
)

try:
    response = client.responses.create(
        model=model,
        instructions=(
            "You are a senior software architect. "
            "Be concise, technical and practical."
        ),
        input=(
            "Design a basic technology stack for an ecommerce "
            "clothing website with a catalog, cart, checkout, "
            "user accounts, order history and admin panel. "
            "Briefly justify each technology."
        ),
        max_output_tokens=500,
    )

    print(f"Model: {model}")
    print("\nResponse:")
    print(response.output_text)

    print("\nUsage:")
    print(response.usage)

except OpenAIError as error:
    print(f"OpenAI API error: {error}")
