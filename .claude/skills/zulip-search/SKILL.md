---
name: zulip-search
description: Search the Lean community Zulip chat archive for discussions, code examples, and expert answers about Lean 4, mathlib4, and related topics
---

# Zulip Search Skill

Search the Lean community Zulip chat archive.

## Setup

```bash
cd /home/joseph/Programming/lean/zulip-test
source .venv/bin/activate
./zulip_cli.py <command>
```

## Quick Start

```bash
# Basic search
./zulip_cli.py search "finsupp" --streams "mathlib4" --since 6m

# Multiple streams
./zulip_cli.py search "polynomial" --streams "mathlib4,general" --limit 5

# Fast exploration (no context)
./zulip_cli.py search "typeclass" --streams "lean4" --no-context
```

## Commands

```bash
# Search (returns JSON with context & GitHub links by default)
./zulip_cli.py search QUERY --streams "stream1,stream2" --since 3m

# Uncommon commands
./zulip_cli.py get thread TOPIC --stream NAME
./zulip_cli.py get streams
./zulip_cli.py get topics STREAM --since 30d
```

## Most Useful Streams

**Main streams:** `#announce`, `#mathlib4`, `#general`, `#lean4`, `#new members`

**Specialized:** `#Is there code for X?`, `#metaprogramming / tactics`, `#batteries`, `#lean4 dev`

**Math/CS:** `#maths`, `#Type theory`, `#Computer algebra`, `#Program verification`, `#computer science`, `#CSLib`

## Key Options

- `--streams "a,b,c"` - Search multiple streams
- `--since 3m|6m|2025-09-01` - Date filtering
- `--limit N` - Max results (default: 10)
- `--context N` - Surrounding messages (default: 2)
- `--no-context` - Faster queries, just matching messages
- `--timeout N` - For slow queries (default: 60s)

## Query Tips

**Keep queries simple** - Use 1-2 words. Multi-word queries are much slower.

**Good:**
- `finsupp`
- `computable polynomial`

**Slow/problematic:**
- `finsupp noncomputable decidable instance` (too many words)

**Research strategy:**
1. Start broad: `search "finsupp" --limit 5`
2. Narrow down: `search "finsupp decidable"`
3. Add time constraints as needed: `--since 3m`

## Understanding Results

Results include the matching message plus surrounding context:

```json
{
  "stream": "mathlib4",
  "topic": "Discussion topic",
  "target_message_id": 12345,
  "context": [
    {"id": 12344, "sender": "Alice", "content": "...", "is_target": false},
    {"id": 12345, "sender": "Bob", "content": "...", "is_target": true},
    {"id": 12346, "sender": "Charlie", "content": "...", "is_target": false}
  ]
}
```

- `is_target: true` marks the message that matched your query
- `context` shows surrounding messages (adjust with `--context N`)
- Each message includes `url` (direct Zulip link) and `github_links` (auto-extracted)

## Troubleshooting

**Query is slow or times out:**
- Use fewer search terms (1-2 words max)
- Search fewer streams
- Add `--no-context` for faster exploration
- Increase timeout if needed: `--timeout 120`

**No results:**
- Use broader terms
- Expand time range or remove `--since`
- Try different streams
- Check spelling

**Too many results:**
- Add `--limit 5` to sample
- Be more specific (but don't add too many terms)
- Narrow to specific streams
- Use recent time range: `--since 1m`
