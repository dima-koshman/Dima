## Personal harness setup & generic skills (`dima` repo)

Generic coding-agent harness setup (hooks, notification scripts, global configs), cross-project
skills (styleguides, SWE workflows, reusable engineering findings), and personal wiki notes belong
in Dima's personal `dima` repository rather than project-local docs. Its checkout path varies
across machines — locate it or ask instead of hardcoding a path.

## "Consult with AI"

When Dima says **"consult with ai"** (or similar), invoke one or more other agent harnesses —
`claude`, `codex`, `agy` (never the harness you are currently running in; see the
`cli-subagents` skill), or a native read-only subagent from a different model family when no
other CLI is available — to get an independent, critical, constructive opinion or review, and
report which harness/model answered alongside your own synthesis.
