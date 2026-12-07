#!/bin/sh
set -eu
repo_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
exec python3 - "$repo_dir" "$@" <<'PY'
import argparse
import os
from pathlib import Path
import shutil
import sys

if sys.version_info < (3, 10):
    raise SystemExit('Python >= 3.10 is required.')

repo = Path(sys.argv[1])
parser = argparse.ArgumentParser(description='Install the local CLI and its agent skill.')
parser.add_argument('--prefix', type=Path, default=Path.home() / '.local')
parser.add_argument('--skill-dir', action='append', type=Path)
parser.add_argument('--dry-run', action='store_true')
args = parser.parse_args(sys.argv[2:])
prefix = args.prefix.expanduser().resolve()
app = prefix / 'share' / 'eval-prompt-loop'
cli = prefix / 'bin' / 'eval-prompt-loop'
home = Path.home()
codex_home = Path(os.environ.get('CODEX_HOME') or home / '.codex')
roots = [home/'.agents', codex_home, home/'.claude', home/'.cursor', home/'.gemini'/'antigravity']
available = [root / 'skills' for root in roots if root.is_dir()]
destinations = args.skill_dir or available or [home/'.agents'/'skills']
skill_files = {(root.expanduser().resolve() / 'eval-prompt-loop' / 'SKILL.md') for root in destinations}

print(f'CLI: {cli}')
for path in sorted(skill_files):
    print(f'Skill: {path}')
if args.dry_run:
    raise SystemExit(0)

for name in ('eval_prompt_loop', 'packs'):
    shutil.copytree(repo/name, app/name, dirs_exist_ok=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
cli.parent.mkdir(parents=True, exist_ok=True)
cli.write_text(
    '#!/usr/bin/env python3\n'
    'import sys\n'
    f'sys.path.insert(0, {str(app)!r})\n'
    'from eval_prompt_loop.cli import main\n'
    'raise SystemExit(main())\n',
    encoding='utf-8',
)
cli.chmod(0o755)
for path in skill_files:
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(repo / 'SKILL.md', path)
PY
