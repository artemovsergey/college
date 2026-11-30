#!/usr/bin/env python3
"""Переключает модель у ролей пайплайна: профиль или одна модель на всех.

Модели лежат в frontmatter агентов (`.opencode/agents/*.md`) и продублированы в
`~/.config/opencode/agents/`. Держать их в девяти файлах руками — источник
расхождений, поэтому переключение делает скрипт.

Примеры:

    python3 scripts/set_agents_model.py --profile deepseek
    python3 scripts/set_agents_model.py --profile deepseek --global
    python3 scripts/set_agents_model.py --model opencode-go/hy4-flash-free
    python3 scripts/set_agents_model.py --model deepseek/deepseek-flash \\
        --except methodist-agent
    python3 scripts/set_agents_model.py --show
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print('ERROR: нужен pyyaml: pip install pyyaml', file=sys.stderr)
    raise SystemExit(2)

MODEL_LINE = re.compile(r'^model:\s*(\S+)\s*$', re.MULTILINE)


def agent_files(global_config: bool) -> list[Path]:
    roots = [Path('.opencode/agents')]
    if global_config:
        roots.append(Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config'))
                     / 'opencode' / 'agents')
    files: list[Path] = []
    for root in roots:
        if root.is_dir():
            files.extend(sorted(root.glob('*.md')))
    return files


def current_model(path: Path) -> str:
    match = MODEL_LINE.search(path.read_text(encoding='utf-8'))
    return match.group(1) if match else '—'


def set_model(path: Path, model: str) -> bool:
    text = path.read_text(encoding='utf-8')
    if not MODEL_LINE.search(text):
        return False
    updated = MODEL_LINE.sub(f'model: {model}', text, count=1)
    if updated != text:
        path.write_text(updated, encoding='utf-8')
    return True


def load_profile(name: str) -> dict[str, str]:
    path = Path('.agents/model-profiles.yml')
    if not path.exists():
        raise SystemExit(f'ERROR: нет {path}')
    data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
    profiles = data.get('profiles') or {}
    if name not in profiles:
        raise SystemExit(f'ERROR: нет профиля «{name}»; есть: {", ".join(profiles)}')
    return (profiles[name].get('roles') or {})


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--profile', help='имя профиля из .agents/model-profiles.yml')
    parser.add_argument('--model', help='модель для всех ролей, provider/model')
    parser.add_argument('--except', dest='exclude', action='append', default=[],
                        metavar='AGENT', help='не менять эту роль (можно несколько раз)')
    parser.add_argument('--global', dest='global_config', action='store_true',
                        help='изменить и ~/.config/opencode/agents')
    parser.add_argument('--show', action='store_true', help='показать текущие модели')
    args = parser.parse_args(argv[1:])

    files = agent_files(args.global_config or args.show)
    if not files:
        print('ERROR: не найдены агенты .opencode/agents/*.md', file=sys.stderr)
        return 2

    if args.show:
        for path in files:
            print(f'{str(path):60} {current_model(path)}')
        return 0

    if not args.profile and not args.model:
        parser.error('нужен --profile или --model')

    if args.profile:
        roles = load_profile(args.profile)
        default = roles.get('*') or roles.get('all')
        changed = 0
        for path in files:
            role = path.stem
            if role in args.exclude:
                continue
            model = roles.get(role, default)
            if not model:
                print(f'WARNING: в профиле нет модели для {role} — пропущено',
                      file=sys.stderr)
                continue
            if set_model(path, model):
                changed += 1
        print(f'профиль «{args.profile}»: обновлено ролей {changed}')
        return 0

    changed = 0
    for path in files:
        if path.stem in args.exclude:
            continue
        if set_model(path, args.model):
            changed += 1
    print(f'модель {args.model}: обновлено ролей {changed}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
