# Dojo

An adaptive governance trainer that remembers you and picks up where you left off.

## What this is

A two agent terminal trainer with a real backend. A game master agent runs branching AI governance scenarios, and a separate evaluator subagent scores the learner's decisions. Learner profiles, scenario history, and scores all persist to a structured local store (JSON or SQLite), so the agent remembers a returning learner and resumes where they left off. The engineering focus is the state layer and the schema.

## In your starter folder

Everything you need to start is already here. You do not need to find any data yourself.

- corpus/governance-scenarios.md: a scenario bank to seed the game master
- corpus/evaluation-rubric.md: what good decisions look like
- src/store/sample_learner.json: a dummy saved learner to test resume

## How to start

1. Create a GitHub account using your Netveva email.
2. Create a new private repository for this project.
3. Add adamnetveva as a collaborator so Adam can see your work.
4. Unzip the starter files Adam sent you and push them to your repository.
5. Open Claude Code in the project folder and type: **Read START.md and begin my onboarding.**
6. Claude Code will walk you through the rest.

## Built on Claude Code

This project runs on Claude Code using your Netveva Claude subscription, not an API key. Build the agent with the Claude Agent SDK (pip install claude-agent-sdk). Sign in once with Claude Code (run claude, then /login), and do not set ANTHROPIC_API_KEY, since it would override your subscription. See .env.example for details.

## The full brief

The complete scope, your two week plan, and the AI rules are in the PDF brief at brief/Dojo-Brief.pdf

## Track

Development
