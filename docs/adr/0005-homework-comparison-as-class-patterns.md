# ADR-0005: Homework comparison as class-wide patterns, released by the lecturer

## Status

Accepted

## Context

The assignment asks for LLM homework review including comparison with other students. Mockup v0.1 told a student their design was "simpler than 70% of the class". An LLM's score isn't reliable enough for a ranking, a ranking can discourage, and students may read it as a grade.

## Decision

- The review runs once, after the deadline, when the lecturer starts it, because comparison needs every submission.
- Names and IDs are removed before anything goes to the LLM.
- Comparison is shown as class-wide patterns per criterion ("31 of 46 submissions missed this case"). No ranking or distribution chart.
- The lecturer reviews, edits or hides each review and then releases them. Everything is labelled advisory, not a grade.

## Consequences

- Still meets the comparison requirement, without ranking students.
- Late submissions miss the comparison unless the review is run again.
- The lecturer has to check the reviews before release, which costs time but stops a wrong review reaching the whole class.
