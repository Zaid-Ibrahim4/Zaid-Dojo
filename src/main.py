# Netveva Internship
# Project: Dojo
# Intern: Zaid
#
# This file is your starting point. Build the project on top of it.
# Read START.md first, then the PDF brief in brief/.
#
# This project runs on Claude Code using your Netveva Claude subscription, not an
# API key. Build the agent with the Claude Agent SDK, which uses your Claude Code
# login automatically:
#     pip install claude-agent-sdk
#     claude        then  /login      (sign in with your Claude subscription)
# Do not set ANTHROPIC_API_KEY. Keep any token in a gitignored .env. Never commit it.
#
# Minimal Claude Agent SDK example:
#     import asyncio
#     from claude_agent_sdk import query, ClaudeAgentOptions
#     async def run():
#         async for message in query(prompt="Say hello", options=ClaudeAgentOptions(allowed_tools=[])):
#             print(message)
#     asyncio.run(run())

# TODO: Design the data schema first: a learner profile and a scenario record.

# TODO: Build the two agent loop: a game master agent that runs branching governance scenarios and a separate evaluator subagent that scores decisions.

# TODO: Build the persistence layer (JSON or SQLite), resume a returning learner from history, and generate the next scenario from saved performance.


def main():
    # TODO: wire up your agent here with the Claude Agent SDK, one small step at a time.
    raise NotImplementedError("Start here. See START.md and the brief in brief/.")


if __name__ == "__main__":
    main()
