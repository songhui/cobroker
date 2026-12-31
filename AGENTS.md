# CoBroker project guidance

CoBroker is a virtual stock market investing use case for the CoAgent project.
It combines a simulated trading platform with multiple agents. Each agent has
a distinct role in investment assistance, automated trading, or both. Keep all
trading within the simulation.

## How to build

- Build incrementally. Follow the user's instructions for the current step
  and leave future components for later conversations.
- Provide a web interface and a backend for the trading platform and for
  each agent.
- Choose the technology stack that best fits the component, taking existing
  repository conventions and ease of deployment into account.
- Make every component easy to deploy to the cloud using Docker Compose.
  Document how to configure and run each component as it is built.
- The user will specify whether each component deploys independently or
  as part of a shared deployment. Leave that decision open until specified.
- Omit authentication for now unless the user requests it.
