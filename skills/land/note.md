# The landing note

The user has little time and reads this note instead of the diff. It answers four things: what changed, why it was worth changing, what was decided for them, and where the agent stumbled or stopped. Write for someone who has never seen this code.

**The top part has at most 250 words.** Everything that only backs it up goes under Evidence. Count with `sed '/<details>/,$d' <note> | wc -w`.

```
**Verdict: merge** | **Verdict: look first** — <one line: why>

**What was wrong:** <the problem as a reader of the output would meet it, with one concrete case>
**Why it matters:** <who or what it affected, and how widely>
**What changed:** <the fix in two or three plain sentences>
**Figures:** none moved | <old → new, and why the new one is right; more than three: the largest three and the number of others>
**Decided for you:** nothing | <n>, of which these matter most:
- <the choice>, not <the runner-up>, because <reason>. <What would make the runner-up right.>
**Where the agent stumbled:** nowhere | <a wrong turn that cost rework, a wrong claim in the report, a defect the review caught>
**Left open:** nothing | <what is unfinished or unchecked, and what it affects>
**Next:** `/merge-prs <PR>` | <what the user has to decide or do>

<details><summary>Evidence</summary>

**Checked:** <the suite with its test count, each reachable check with its result, each review with the commit it read>
**Findings:** <fixed, deferred (where), dropped (why)>
**All figures that moved:** <old → new>
**All decisions:** <the ones not listed above, one line each>

</details>
```

- **Verdict:** `merge` means the user can merge without reading the diff. `look first` names the thing to look at.
- **Decided for you:** put first what a reader of the product would notice, then what went against the asking agent's recommendation, then what is costly to change later. Three at most; the rest go under Evidence. A choice the user made themselves is not on the list.
- **Where the agent stumbled:** what the user can learn from for the setup, such as a rule that misled the agent or a check that was missing. A clean run says `nowhere`.
