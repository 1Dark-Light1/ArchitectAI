from openai import OpenAI
import time


# ============================================================
# CONFIG
# ============================================================

MODEL = "Qwen/Qwen2.5-3B-Instruct-AWQ"
BASE_URL = "http://localhost:8000/v1/"

client = OpenAI(
    api_key="not-needed",
    base_url=BASE_URL
)


# ============================================================
# ORIGINAL TASK
# ============================================================

user_prompt = """
Build a production-ready ecommerce clothing website.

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
- user registration
- login
- password reset
- user profile
- user addresses
- order history
- order tracking
- admin panel
- product CRUD
- category CRUD
- inventory management
- order management
- user management
- role-based access control
- Stripe payments
- payment confirmation
- payment failure handling
- Stripe webhooks
- SEO
- responsive design
- fast loading
- image optimization
- smooth but lightweight animations
- form validation
- error handling
- logging
- automated tests
- CI/CD
- environment variables
- basic monitoring

Design the architecture and make concrete technology choices.
Avoid unnecessary complexity.
Do not repeat information.
"""


# ============================================================
# 1. PLANNER
# ============================================================

planner_system = """
You are a senior software architect.

Analyze the user's task and create a concise technical plan.

Principles:
- Understand requirements first.
- Choose practical technologies.
- Prefer simple solutions.
- Identify important risks and dependencies.
- Do not invent requirements.

Return only the plan. Do not write the final answer.
"""

print("=" * 80)
print("PLANNER")
print("=" * 80)

planner_start = time.perf_counter()

planner_reply = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": planner_system},
        {"role": "user", "content": user_prompt}
    ],
    temperature=0.1,
    max_tokens=450
)

planner_time = time.perf_counter() - planner_start
planner_output = planner_reply.choices[0].message.content

print(planner_output)
print(f"\nPlanner time: {planner_time:.2f} sec")


# ============================================================
# 2. REVIEWER
# ============================================================

reviewer_system = """
You are a senior software reviewer.

Review the proposed plan against the original requirements.

Find only important:
- technical mistakes
- contradictions
- unnecessary complexity
- missing requirements
- security problems

For each issue, give a concrete correction.

Do not redesign the whole system.
Do not add technologies unless needed to fix a problem.
Return concise review notes only.
"""

reviewer_prompt = f"""
ORIGINAL PROJECT:
{user_prompt}

PROPOSED PLAN:
{planner_output}
"""

print("\n" + "=" * 80)
print("REVIEWER")
print("=" * 80)

reviewer_start = time.perf_counter()

reviewer_prompt = f"""
ORIGINAL TASK:
{user_prompt}

PLANNER NOTES:
{planner_output}

Review the plan strictly and return corrections.
"""

reviewer_reply = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": reviewer_system},
        {"role": "user", "content": reviewer_prompt}
    ],
    temperature=0.1,
    max_tokens=450
)

reviewer_time = time.perf_counter() - reviewer_start
reviewer_output = reviewer_reply.choices[0].message.content

print(reviewer_output)
print(f"\nReviewer time: {reviewer_time:.2f} sec")


# ============================================================
# 3. FINAL ASSISTANT
# ============================================================

final_system = """
You are a senior full-stack engineer.

Write the final answer using the original task, plan, and review.

Priorities:
1. Correctness
2. Simplicity
3. Requirements coverage

Use the review to fix problems in the plan.
Choose one concrete solution.
Avoid unnecessary complexity.
Do not repeat information.
Do not mention the internal planning or review process.

Return a clear technical answer.

Output exactly:

1. Architecture
2. Stack
3. Database & API
4. Security & Performance
5. Deployment
6. Recommendation

Be concise, concrete, and technical.
"""

final_prompt = f"""
ORIGINAL PROJECT:
{user_prompt}

PLANNER NOTES:
{planner_output}

REVIEWER NOTES:
{reviewer_output}

Now produce the final answer.
"""

print("\n" + "=" * 80)
print("FINAL ASSISTANT")
print("=" * 80)

final_start = time.perf_counter()

final_prompt = f"""
ORIGINAL TASK:
{user_prompt}

PLANNER NOTES:
{planner_output}

STRICT REVIEW:
{reviewer_output}

Now produce the final answer.
"""

final_reply = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": final_system},
        {"role": "user", "content": final_prompt}
    ],
    temperature=0.2,
    max_tokens=1800
)
final_time = time.perf_counter() - final_start
final_output = final_reply.choices[0].message.content

print(final_output)


# ============================================================
# BENCHMARK
# ============================================================

total_time = planner_time + reviewer_time + final_time

print("\n" + "=" * 80)
print("BENCHMARK")
print("=" * 80)

print(f"Planner time:       {planner_time:.2f} sec")
print(f"Reviewer time:      {reviewer_time:.2f} sec")
print(f"Final answer time:  {final_time:.2f} sec")
print(f"TOTAL TIME:         {total_time:.2f} sec")

print()

if planner_reply.usage:
    print(
        f"Planner tokens:     "
        f"{planner_reply.usage.prompt_tokens} in / "
        f"{planner_reply.usage.completion_tokens} out"
    )

if reviewer_reply.usage:
    print(
        f"Reviewer tokens:    "
        f"{reviewer_reply.usage.prompt_tokens} in / "
        f"{reviewer_reply.usage.completion_tokens} out"
    )

if final_reply.usage:
    print(
        f"Final tokens:       "
        f"{final_reply.usage.prompt_tokens} in / "
        f"{final_reply.usage.completion_tokens} out"
    )

    if final_time > 0:
        print(
            f"Final speed:        "
            f"{final_reply.usage.completion_tokens / final_time:.2f} tok/s"
        )

print("=" * 80)