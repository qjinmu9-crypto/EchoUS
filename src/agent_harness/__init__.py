"""EchoUS Agent Harness — adapted from DeepSeek Harness (@deepseek-ai/dsh) architecture.

Core pillars ported cleanly to lightweight Python (and 1-to-1 portable to Swift):
  1. SystemPromptRegistry (from dsh-system-prompt): ordered sections + {{var}} interpolation
  2. ToolRegistry + Guard Pipeline (from dsh-tools): typed tool schemas + pre-execute guards
  3. SessionLog + CompactionEngine (from dsh-session & dsh-compaction): JSONL event log + /compact
  4. ReactLoopAgent (from dsh-agent-loop): multi-step LLM <-> Tool execution loop
"""
