from openai import OpenAI
import os


client = OpenAI(
    api_key="not-needed",
    base_url="http://localhost:8000/v1/"
)

reply = client.chat.completions.create(
    model="Qwen/Qwen2.5-3B-Instruct-AWQ", 
    messages = [
        {
            "role": "system",
            "content":  """
                        You are a senior FULL-STACK software architect.

                        Task: design practical web stack based on project description.

                        Rules:
                        - Be concise and technical
                        - Use only modern (2024-2025) web technologies
                        - Prefer simple, production-ready solutions
                        - Avoid overengineering
                        - Do NOT recommend Kubernetes, GraphQL, microservices, Redux unless explicitly required
                        - Always justify choices based on project needs

                        Output format:

                        1. Analysis
                        2. Stack (Frontend, Backend, DB, Auth, Payments, Hosting)
                        3. Architecture
                        4. Repo structure
                        5. Complexity (time estimate)
                        6. Alternatives (max 2)
                        """

                        
        },
        {
            "role": "user",
            "content": """
                        Build ecommerce clothing website.

                        Requirements:
                        - product catalog + filters
                        - cart + checkout
                        - user auth + profile
                        - orders history
                        - admin panel
                        - payments integration
                        - SEO + fast + responsive
                        - smooth animations
                        """
        }
    ]
)
print(reply.choices[0].message.content)