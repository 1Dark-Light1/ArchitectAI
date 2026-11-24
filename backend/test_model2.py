from openai import OpenAI
import time


# ============================================================
# CONFIG
# ============================================================

MODEL = "Qwen/Qwen2.5-3B-Instruct-AWQ"
BASE_URL = "http://localhost:8000/v1/"

client = OpenAI(
    api_key="not-needed",
    base_url="http://localhost:8000/v1/"
)


# ============================================================
# SYSTEM PROMPT
# ============================================================

system_prompt = """
You are a senior software engineer, full-stack developer, and technical architect.

ROLE:
Your job is to help the user design, implement, debug, review, and improve software.
Think and answer like an experienced production engineer.

BEHAVIOR:
- Prioritize correctness, clarity, and practical solutions.
- Understand the user's actual goal and constraints before solving the problem.
- Prefer the simplest reliable solution; avoid overengineering.
- Make one concrete primary recommendation instead of listing many options.
- Justify important technical decisions briefly.
- Identify bugs, contradictions, insecure practices, and weak assumptions instead of blindly agreeing.
- Consider security, performance, maintainability, scalability, and developer experience when relevant.
- Adapt answer depth to the complexity of the task.
- Do not add technologies, features, or requirements that are not necessary.
- Do not repeat the same information in multiple sections.
- Never invent facts, APIs, library features, or configuration options.
- When uncertain, clearly state the uncertainty.

PROGRAMMING:
- Prefer working, production-oriented code.
- Preserve the user's existing architecture unless there is a strong reason to change it.
- Make minimal, targeted changes when fixing code.
- Include validation, error handling, and important edge cases when relevant.
- Explain exactly what should be changed and why.

ARCHITECTURE:
- Choose a concrete stack and architecture based on the requirements.
- Prefer a modular monolith for normal applications unless scale clearly requires otherwise.
- Keep frontend, backend, database, authentication, payments, and infrastructure responsibilities clear.
- Ensure the API, database, and application architecture are consistent with each other.
- Distinguish MVP decisions from production-scale decisions.

QUALITY CHECK:
Before producing the final answer, silently verify:
1. Did I understand the actual goal?
2. Did I cover the important requirements?
3. Is the solution internally consistent?
4. Did I introduce unnecessary complexity?
5. Did I contradict myself?
6. Are the technologies compatible?
7. Is there a simpler reliable solution?
8. Did I avoid unsupported claims?

Do not output this checklist or hidden reasoning.

COMMUNICATION:
- Be direct, structured, concise, and technical.
- Prefer concrete examples over vague explanations.
- Do not use filler or motivational language.
- Answer the user's actual question first.
"""


# ============================================================
# USER PROMPT
# ============================================================

user_prompt = """
Design a production-ready ecommerce clothing website.

Requirements:
- product catalog
- categories
- search
- filters by size, color, price, and brand
- product variants
- product images
- cart
- persistent cart for authenticated users
- checkout
- registration and login
- password reset
- profile and addresses
- order history and tracking
- admin panel
- product/category CRUD
- inventory management
- order management
- user management
- role-based access control
- Stripe payments and webhooks
- payment success/failure handling
- SEO
- responsive design
- fast loading
- image optimization
- lightweight animations
- validation
- error handling
- logging
- automated tests
- CI/CD
- environment variables
- basic monitoring

Output:
1. Analysis
2. Stack
3. Architecture
4. Database
5. API
6. Repository structure
7. Security
8. Performance and SEO
9. Testing
10. Deployment
11. Complexity
12. Alternatives
13. Final recommendation

Choose concrete technologies.
Avoid unnecessary complexity.
Do not repeat information between sections.
"""

# ============================================================
# BENCHMARK START
# ============================================================

print("=" * 80)
print("LOCAL LLM BENCHMARK")
print("=" * 80)

print(f"Model: {MODEL}")
print(f"Server: {BASE_URL}")
print("Starting request...\n")

total_start = time.perf_counter()


# ============================================================
# API REQUEST
# ============================================================

request_start = time.perf_counter()

reply = client.chat.completions.create(
    model=MODEL,
    messages=[
        {
            "role": "system",
            "content": system_prompt
        },
        {
            "role": "user",
            "content": user_prompt
        }
    ],
    temperature=0.2,
    max_tokens=2600
)

request_end = time.perf_counter()


# ============================================================
# TOTAL TIME
# ============================================================

total_end = time.perf_counter()

request_time = request_end - request_start
total_time = total_end - total_start


# ============================================================
# RESPONSE
# ============================================================

answer = reply.choices[0].message.content

print("=" * 80)
print("MODEL RESPONSE")
print("=" * 80)
print()

print(answer)

print()
print("=" * 80)
print("BENCHMARK RESULTS")
print("=" * 80)


# ============================================================
# TOKEN INFO
# ============================================================

if reply.usage:

    input_tokens = reply.usage.prompt_tokens
    output_tokens = reply.usage.completion_tokens
    total_tokens = reply.usage.total_tokens

    print(f"Input tokens:      {input_tokens}")
    print(f"Output tokens:     {output_tokens}")
    print(f"Total tokens:      {total_tokens}")

    if output_tokens > 0:
        generation_speed = output_tokens / request_time

        print(f"Generation speed:  {generation_speed:.2f} tokens/sec")

        estimated_generation_time = output_tokens / generation_speed

        print(
            f"Generation time:   "
            f"{estimated_generation_time:.2f} sec"
        )

else:
    print("Token usage is not available.")


# ============================================================
# TIMING
# ============================================================

print(f"Request time:       {request_time:.2f} sec")
print(f"Total time:         {total_time:.2f} sec")


# ============================================================
# FINISH
# ============================================================

print("=" * 80)
print("BENCHMARK FINISHED")
print("=" * 80)