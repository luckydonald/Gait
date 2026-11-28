# AI query log file

#### General AI development guidelines:
- You may refer to `ai/refrences` for code examples of other plugins or extra documentation provided for this task.
- When writing code, follow these guidelines:
  - Always prefer the early-return pattern to reduce nesting of `if`s, etc.
  - Similarly, prefer `if …` -> `continue`/`return`/`break` early in loops over large nested blocks.
- Language/stack-specific style constraints (Vue/TS frontend, Python backend, …), including test-writing expectations, now live in the `code-style` skill under `ai/skills/code-style/references/` — apply those instead of repeating them here.
- Remember to update the `/CHANGELOG.md` and `/README.md` if existent (including other pre-existing documentation).
- If you want to write Markdown summaries of the task you just did (only if specifically asked for by the user!) write those to `ai/summaries/` folder, and never into the root folder.
  - However, usually you don't need to write Markdown summaries.
- Please prefer to use the read file tool over weird constructs with `cat` etc. Terminal should not be needed for searches most of the time, either.

----

#### Previous user prompts:

❯ Read [@`ai/initial.md`](./initial.md) and create a plan containing TUI screen mocks for all the mentioned menus/views in a plan.

This plan with code blocks with ascii/uft8 art for each screen is the goal, not any implementation, that will be later.
I am aware of the limitation of raw text vs the styling options a terminal has, so those styling options may be added as text under that code block of that screen.
In other words we're creating display mocks or terminal screen previews or however you name it.
Again, for this plan you don't need to draft any code, research libraries, etc. Only the `md.md` [/code-style](./skills/code-style/SKILL.md) and the `initial.md` file are relevant here.

