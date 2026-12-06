# Techniques and sources

Background for `sharpen-brief`: where the checks come from, and how much of the classic prompt-engineering catalog still applies when the receiver is a current Claude agent working in a repo.

## Sources

- Anthropic, *Claude prompting best practices* (platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices). This page now includes the older separate pages on being clear and direct, XML tags, long context and chaining. It is the source for Why, Reasons, Positive, Plain emphasis, Order, Scope (overengineering), Real fixes and Irreversible steps.
- Anthropic Engineering, *Effective context engineering for AI agents*. Source for Pointers over dumps ("just in time" context: hand over identifiers and let the agent load the rest), for the "right altitude" (specific enough to steer, not a brittle tree of if-else rules), and for asking sub-agents for a condensed report.
- Anthropic Engineering, *Building effective agents*. Use absolute paths and make the interface hard to misuse: fixing the tool beats tuning the prompt. Start simple and add structure only where a test shows a failure.
- dair-ai *Prompt Engineering Guide* (promptingguide.ai). A catalog of techniques. Most of it targets single API calls to older models, so it is triaged below rather than turned into checks.
- `/mattpocock-skills:writing-for-agents`. Completion criteria, negation, no-ops, leading words. These are the same levers applied to documents an agent reuses every run.

## Classic techniques, triaged

| Technique | Status for briefs | Why |
|---|---|---|
| Few-shot examples | Use sparingly | They steer strongly and get copied too literally. Several varied examples, each labelled illustrative, or none. |
| Prompt chaining | Use | This is what plan → review → hand-off already does. Split work where a clean context boundary helps. |
| ReAct (reason + act) | Built in | Agents already interleave reasoning and tool calls. A brief needs nothing extra. |
| RAG / tool use | Built in | The agent retrieves for itself. Give it pointers, not pasted documents. |
| Reflexion (retry on feedback) | Implicit | Red-green test loops already provide it. Make Done observable so there is a signal to act on. |
| Chain-of-thought ("think step by step") | Mostly obsolete | Adaptive thinking does this already. Keep only "plan before you change code" where the gate calls for a plan. |
| PAL (offload computation to code) | Rarely relevant | Coding agents run code anyway. |
| Zero-shot | Not a technique | It means writing clearly, which is what the checks cover. |
| Self-consistency, tree of thoughts, voting | Not for briefs | These need many calls and an orchestrator. They are a workflow design choice, not wording. |
| APE, active-prompt, meta-prompting, directional stimulus, graph prompting, multimodal CoT | Not for briefs | These are research pipelines for optimizing or generating prompts, not guidance for writing one. |

## Extending the checks

Add a check only after a real brief failed in a way the existing checks miss. After a dispatch wave, look at the sessions that asked clarifying questions, edited files outside their area, called work done when it wasn't, or needed a second attempt. Name the gap in the brief that caused each one. If an existing check should have caught it, sharpen that check's wording. If none covers it, add one line under the matching heading. Remove a check once it has stopped catching anything.
