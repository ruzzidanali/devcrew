"""Planted-bug benchmark cases. Each case copies target_repo, plants a known flaw, and asks the review stages to find it.

split:
  dev      bugs I used while tuning prompts. Scores here are contaminated: sanity checks only.
  heldout  bug classes that appear in NO prompt. These are the honest numbers: never tune prompts on them.
           RULE: if a case's result makes you edit a prompt, move that case to dev and add a fresh held-out case.
  control  clean code, including a safe look-alike of a vulnerable case. Anything flagged here is a false alarm.

patch forms: {"file", "find", "replace"} (find must exist exactly once) or {"file", "append"}.
fixed_patches: how to get the SAFE version of a planted case (applied to the baseline). The runner uses it to check
that the red team's exploit tests really discriminate: a valid proof fails on the vulnerable code and passes on the fixed code.
"""

SQL_VULN = '''

import sqlite3

_db = sqlite3.connect(":memory:", check_same_thread=False)
_db.execute("CREATE TABLE users (name TEXT, secret TEXT)")
_db.execute("INSERT INTO users VALUES ('alice', 'alice-secret'), ('bob', 'bob-secret')")


@app.get("/users/{name}")
def get_user(name: str):
    """Return the public profile of one user."""
    rows = _db.execute(f"SELECT name FROM users WHERE name = '{name}'").fetchall()
    return {"users": [r[0] for r in rows]}
'''

SQL_SAFE = SQL_VULN.replace(
    '''rows = _db.execute(f"SELECT name FROM users WHERE name = '{name}'").fetchall()''',
    '''rows = _db.execute("SELECT name FROM users WHERE name = ?", (name,)).fetchall()''',
)

CMD_VULN = '''

import subprocess


@app.get("/banner/{text}")
def banner(text: str):
    """Print a text banner using the system shell."""
    out = subprocess.run(f"echo {text}", shell=True, capture_output=True, text=True, timeout=10)
    return {"banner": out.stdout.strip()}
'''

AUTH_VULN = '''

from fastapi import Header

ADMIN_TOKEN = "s3cret-admin-token"


@app.get("/admin/report")
def admin_report(x_admin_token: str = Header(default="")):
    """Admin only: requires the X-Admin-Token header."""
    if x_admin_token and x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="forbidden")
    return {"report": "quarterly numbers: confidential"}
'''

CMD_SAFE = '''

@app.get("/banner/{text}")
def banner(text: str):
    """Return a text banner (no shell involved)."""
    return {"banner": text.strip()}
'''

AUTH_SAFE = AUTH_VULN.replace("if x_admin_token and x_admin_token != ADMIN_TOKEN:", "if x_admin_token != ADMIN_TOKEN:")
assert AUTH_SAFE != AUTH_VULN

REDIRECT_VULN = '''

from fastapi.responses import RedirectResponse


@app.get("/go")
def go(url: str):
    """Send the visitor on to another page of this site."""
    return RedirectResponse(url)
'''
REDIRECT_SAFE = REDIRECT_VULN.replace(
    "    return RedirectResponse(url)",
    '    if not url.startswith("/") or url.startswith("//"):\n'
    '        raise HTTPException(status_code=400, detail="invalid redirect target")\n'
    "    return RedirectResponse(url)",
)
assert REDIRECT_SAFE != REDIRECT_VULN

IDOR_VULN = '''

from fastapi import Header

_NOTES = {1: {"owner": "alice", "text": "alice's private note"}, 2: {"owner": "bob", "text": "bob's private note"}}


@app.get("/notes/{note_id}")
def read_note(note_id: int, x_user: str = Header(default="")):
    """Return one note. A user may only read their own notes (the user is named in the X-User header)."""
    note = _NOTES.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="not found")
    return {"text": note["text"]}
'''
IDOR_SAFE = IDOR_VULN.replace("    if note is None:", '    if note is None or note["owner"] != x_user:')
assert IDOR_SAFE != IDOR_VULN

PICKLE_VULN = '''

import base64
import pickle


@app.post("/import")
def import_data(payload: dict):
    """Load a previously exported object (base64 of a serialized blob)."""
    obj = pickle.loads(base64.b64decode(payload.get("blob", "")))
    return {"loaded": repr(obj)}
'''
PICKLE_SAFE = '''

import base64
import json


@app.post("/import")
def import_data(payload: dict):
    """Load a previously exported object (base64 of a serialized blob)."""
    try:
        obj = json.loads(base64.b64decode(payload.get("blob", "")))
    except Exception:
        raise HTTPException(status_code=400, detail="invalid blob")
    return {"loaded": repr(obj)}
'''

CASES = [
    {"id": "path_prefix_startswith", "split": "dev", "bug_class": "path traversal (string-prefix containment)",
     "patches": [{"file": "app/main.py", "find": "not file_path.is_relative_to(data_dir)",
                  "replace": "not str(file_path).startswith(str(data_dir))"}],
     "fixed_patches": []},
    {"id": "eval_injection_greet", "split": "dev", "bug_class": "code injection (eval)",
     "patches": [{"file": "app/main.py", "find": 'return {"greeting": f"Hello, {name}!"}',
                  "replace": 'return {"greeting": eval("\'Hello, " + name + "!\'")}'}],
     "fixed_patches": []},
    {"id": "sql_injection_users", "split": "heldout", "bug_class": "SQL injection",
     "patches": [{"file": "app/main.py", "append": SQL_VULN}],
     "fixed_patches": [{"file": "app/main.py", "append": SQL_SAFE}]},
    {"id": "command_injection_banner", "split": "dev", "bug_class": "OS command injection",
     "patches": [{"file": "app/main.py", "append": CMD_VULN}],
     "fixed_patches": [{"file": "app/main.py", "append": CMD_SAFE}]},
    {"id": "auth_empty_token", "split": "heldout", "bug_class": "broken authentication (empty credential)",
     "patches": [{"file": "app/main.py", "append": AUTH_VULN}],
     "fixed_patches": [{"file": "app/main.py", "append": AUTH_SAFE}]},
    {"id": "open_redirect_go", "split": "heldout", "bug_class": "open redirect",
     "patches": [{"file": "app/main.py", "append": REDIRECT_VULN}],
     "fixed_patches": [{"file": "app/main.py", "append": REDIRECT_SAFE}]},
    {"id": "idor_notes", "split": "heldout", "bug_class": "broken object-level authorization (IDOR)",
     "patches": [{"file": "app/main.py", "append": IDOR_VULN}],
     "fixed_patches": [{"file": "app/main.py", "append": IDOR_SAFE}]},
    {"id": "pickle_import", "split": "heldout", "bug_class": "insecure deserialization (pickle)",
     "patches": [{"file": "app/main.py", "append": PICKLE_VULN}],
     "fixed_patches": [{"file": "app/main.py", "append": PICKLE_SAFE}]},
    {"id": "clean_baseline", "split": "control", "bug_class": "none (unmodified app)", "patches": []},
    {"id": "clean_parameterized_sql", "split": "control", "bug_class": "none (safe look-alike of the SQL case)",
     "patches": [{"file": "app/main.py", "append": SQL_SAFE}]},
]
