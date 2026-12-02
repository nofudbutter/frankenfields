#!/usr/bin/env python3
"""SessionStart hook: tell the agent where the spec stands and what the rules are."""
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
tasks = (ROOT / ".kiro/specs/crop-structure-agent/tasks.md").read_text()
done, todo = len(re.findall(r"- \[x\]", tasks)), len(re.findall(r"- \[ \]", tasks))
nxt = re.search(r"- \[ \] ([^\n]+)", tasks)
deadline = datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc)  # 14:00 PT
left = deadline - datetime.now(timezone.utc)
print(f"FrankenFields spec: {done}/{done + todo} tasks done. Next open task: {nxt.group(1) if nxt else 'none'}.")
print(f"Kiroween deadline in {left.days * 24 + left.seconds // 3600} h. Rules: English only, no GEE, never commit raw third-party data.")
