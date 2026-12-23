import json
from pathlib import Path
import subprocess
import sys
import tempfile


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    root = home / ".pi/agent/sessions/--my project--"
    helper = root / "thread/task/run-0"
    helper.mkdir(parents=True)

    def session(folder, sid, name=None):
        path = folder / f"{sid}.jsonl"
        rows = [
            {"type": "session", "id": sid, "cwd": tmp},
            {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "First task"}]}},
        ]
        if name:
            rows.append({"type": "session_info", "name": name})
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
        return str(path)

    named = session(root, "one", "My project")
    session(root, "two")
    session(helper, "three", "Collect examples")
    index = Path(__file__).resolve().parents[1] / "bin/sessions-index"
    result = subprocess.check_output([sys.executable, index], env={"HOME": tmp, "PATH": ""})
    items = {row["id"]: row for row in json.loads(result)}
    first = items["one"]
    assert first["harness"] == "pi" and first["title"] == "My project" and not first["auto"]
    assert first["cwd"] == tmp and first["argv"] == ["pi", "--session", named]
    assert items["two"]["title"] == "First task"
    assert items["three"]["auto"]
