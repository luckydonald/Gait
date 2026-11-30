gait: syncing the AI tool settings would drop or restore entries.
  .codex/rules/generated.rules
    restored: # {"type": "bash", "command": "find * /*"}

--- a/.codex/rules/generated.rules
+++ b/.codex/rules/generated.rules
@@ -109,9 +109,8 @@
 prefix_rule(pattern = ["echo", "---"], decision = "allow")
 prefix_rule(pattern = ["curl", "-fsS", "http://localhost:4458/"], decision = "allow")
 prefix_rule(pattern = ["find", "/"], decision = "forbidden")
-prefix_rule(pattern = ["curl", "-fsS", "http://localhost:4458/"], decision = "allow")
 
-# 13 command permission(s) could not be translated to a Codex prefix rule and were skipped (compound/redirected/substituted commands).
+# 15 command permission(s) could not be translated to a Codex prefix rule and were skipped (shell syntax or non-prefix wildcards).
 # {"type": "bash", "command": "echo \"exit: $?\""}
 # {"type": "bash", "command": "rm ai/git/pending-commit.md || echo 'was gone'"}
 # {"type": "bash", "command": "./scripts/tag_backup.py && git commit -F ai/git/pending-commit.md"}
@@ -119,10 +118,11 @@
 # {"type": "bash", "command": "GIT_SEQUENCE_EDITOR=/tmp/git-rebase-todo.sh git *"}
 # {"type": "bash", "command": "GIT_SEQUENCE_EDITOR=/tmp/git-rebase-todo.sh git rebase *"}
 # {"type": "bash", "command": "mv .claude/settings.local.json \".claude.settings.local.json.$(date +%Y-%m-%d).bak\""}
-# {"type": "bash", "command": "find /*"}
 # {"type": "bash", "command": "UV_CACHE_DIR=/tmp/ai-usage-uv-cache uv run ai-usage:*"}
 # {"type": "bash", "command": "UV_CACHE_DIR=/tmp/ai-usage-uv-cache uv run ai-usage provider list"}
 # {"type": "bash", "command": "UV_CACHE_DIR=/tmp/ai-usage-uv-cache uv run ai-usage provider status:*"}
 # {"type": "bash", "command": "UV_CACHE_DIR=/tmp/ai-usage-uv-cache uv run ai-usage provider status claude statusline --no-input"}
 # {"type": "bash", "command": "UV_CACHE_DIR=/tmp/ai-usage-uv-cache uv run --with ruff ruff check:*"}
 # {"type": "bash", "command": "UV_CACHE_DIR=/tmp/ai-usage-uv-cache uv run --with ruff ruff check --ignore E501,ASYNC240 src/ai_usage/providers/claude.py tests/test_providers.py"}
+# {"type": "bash", "command": "find /*"}
+# {"type": "bash", "command": "find * /*"}

  gait continue --sync-settings /Users/user/Documents/programming/Python/ai-usage         apply this sync and commit
  gait continue --skip-settings-sync /Users/user/Documents/programming/Python/ai-usage    commit without it
  gait abort /Users/user/Documents/programming/Python/ai-usage                            restore the original branch
exit 1

[exited with code 0]
