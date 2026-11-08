# ADR-0003: Anonymous lesson token for polls, reactions and comments

## Status

Accepted

## Context

Polls, reactions, questions and comments are promised as anonymous, yet attendance is identified, and we still need to count one vote per student and keep strangers out.

## Decision

At check-in the server issues a random **lesson token** and stores it without the student's identity. The phone keeps it for that lesson. Polls, reactions, questions and comments carry only the token.

## Consequences

- One vote or reaction per student is enforced without knowing who they are.
- Only students who checked in can take part, including comments after class (open until the next lesson starts).
- Anonymity isn't absolute: server logs and the timing of a check-in and the token's first use could link them. The design states this openly.
