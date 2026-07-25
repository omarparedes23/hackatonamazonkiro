---
inclusion: always
---

# Product Overview

## What is this?

Architecture Intelligence Agent (`arch-agent`) — a CLI tool that evaluates AWS architecture patterns BEFORE any infrastructure is generated. Built for the **Hackathon IA Masivo Online AWS (con Kiro)**.

## Purpose

Given a business requirement in natural language (e.g., "necesito una API de pagos con alta disponibilidad, presupuesto ajustado"), the agent:

1. Extracts structured fields (traffic, budget, availability, PII, team size/experience)
2. Evaluates 3 fixed AWS architecture patterns (Serverless, ECS Fargate, EKS)
3. Scores each option with explicit, auditable trade-offs (cost, complexity, availability, team fit, compliance)
4. Produces an Architecture Decision Record (ADR) with the recommendation
5. Generates a Kiro-compatible `requirements.md` in EARS notation for handoff

## Relationship to Kiro

This agent **complements Kiro, it does not compete with it**:

- Kiro generates ONE architecture in its `design.md` without comparing alternatives or estimating costs
- This agent operates UPSTREAM of Kiro: it decides WHICH architecture to build and WHY
- The output feeds directly into `kiro-cli /spec run` so Kiro handles design → tasks → implementation
- The agent never generates infrastructure itself — it only decides and documents

## Target users

Developers who need to make informed architecture decisions before committing to an implementation path with Kiro.

## Key value proposition

- **Auditable**: every recommendation is traceable to documented rules and verified pricing data
- **Reproducible**: same input always produces same output (deterministic scoring)
- **Transparent**: no opaque scores, no hidden LLM judgments in evaluation
