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
    python3 scripts/set_agents_model.py --agent lecturer-agent \\
        --model github-copilot/claude-fable-5.2 --check-model
    python3 scripts/set_agents_model.py --save-baseline baseline
    python3 scripts/set_agents_model.py --restore-baseline baseline --global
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
BASELINES = Path('.agents/model-baselines')
NAME_LINE = re.compile(r'^(description:.*)$', re.MULTILINE)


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


def global_dir() -> Path:
    return Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'opencode' / 'agents'


def warn_drift() -> None:
    """Предупреждает, если глобальная копия агента осталась на другой модели."""
    local = Path('.opencode/agents')
    gdir = global_dir()
    if not local.is_dir() or not gdir.is_dir():
        return
    drift = []
    for path in sorted(local.glob('*.md')):
        twin = gdir / path.name
        if twin.exists() and current_model(twin) != current_model(path):
            drift.append(f'{path.stem}: репозиторий {current_model(path)}, '
                         f'глобально {current_model(twin)}')
    if drift:
        print('WARNING: копии разошлись, прогон возьмёт не ту модель. '
              'Добавьте --global:', file=sys.stderr)
        for line in drift:
            print(f'  {line}', file=sys.stderr)


def save_baseline(name: str, files: list[Path], note: str) -> Path:
    BASELINES.mkdir(parents=True, exist_ok=True)
    path = BASELINES / f'{name}.yml'
    roles = {f.stem: current_model(f) for f in files if f.parent.name == 'agents'
             and '.opencode' in str(f)}
    global_roles = {f.stem: current_model(f) for f in files if '.config' in str(f)}
    data = {
        'name': name,
        'saved': __import__('datetime').date.today().isoformat(),
        'note': note,
        'roles': roles or global_roles,
    }
    if roles and global_roles:
        data['global_roles'] = global_roles
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')
    return path


def load_baseline(name: str) -> dict:
    path = BASELINES / f'{name}.yml'
    if not path.exists():
        raise SystemExit(f'ERROR: нет базовой сборки «{name}»: {path}')
    return yaml.safe_load(path.read_text(encoding='utf-8')) or {}


def known_models() -> set[str]:
    """Список моделей, которые видит opencode. Пусто — проверить нечем."""
    try:
        res = __import__('subprocess').run(['opencode', 'models'], capture_output=True,
                                           text=True, timeout=60)
    except Exception:
        return set()
    return {line.strip() for line in res.stdout.splitlines() if '/' in line}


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
    parser.add_argument('--agent', dest='agents', action='append', default=[],
                        metavar='AGENT', help='менять только эту роль (можно несколько раз)')
    parser.add_argument('--save-baseline', metavar='NAME',
                        help='сохранить текущие модели как базовую сборку')
    parser.add_argument('--restore-baseline', metavar='NAME',
                        help='вернуть модели из базовой сборки')
    parser.add_argument('--note', default='', help='пометка к базовой сборке')
    parser.add_argument('--check-model', action='store_true',
                        help='сверить модель со списком opencode models перед сменой')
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

    if args.save_baseline:
        path = save_baseline(args.save_baseline, files, args.note)
        print(f'базовая сборка сохранена: {path}')
        for path_ in files:
            print(f'  {path_.stem:32} {current_model(path_)}')
        return 0

    if args.restore_baseline:
        data = load_baseline(args.restore_baseline)
        roles = data.get('roles') or {}
        known = known_models()
        dead = {role: model for role, model in roles.items()
                if known and '/' in model and model not in known}
        if dead:
            print('WARNING: в базовой сборке есть модели, которых нет в каталоге '
                  '(провайдер мог убрать их):', file=sys.stderr)
            for role, model in dead.items():
                print(f'  {role}: {model}', file=sys.stderr)
        if args.global_config:
            roles = {**roles, **(data.get('global_roles') or {})}
        changed = 0
        for path in files:
            model = roles.get(path.stem)
            if not model:
                continue
            if set_model(path, model):
                changed += 1
        print(f'базовая сборка «{args.restore_baseline}» от {data.get("saved", "?")}: '
              f'обновлено ролей {changed}')
        warn_drift()
        return 0

    if not args.profile and not args.model:
        parser.error('нужен --profile, --model, --save-baseline или --restore-baseline')

    if args.model and args.check_model:
        known = known_models()
        if known and args.model not in known:
            близкие = [m for m in known if args.model.split("/")[-1].split("-")[0] in m][:5]
            print(f'ERROR: модели «{args.model}» нет в opencode models. Похожие: '
                  + (", ".join(близкие) or "нет"), file=sys.stderr)
            return 2
        if not known:
            print('WARNING: opencode models недоступен — модель не проверена', file=sys.stderr)

    if args.agents:
        roles = files and {path.stem for path in files} or set()
        unknown = [role for role in args.agents if role not in roles]
        if unknown:
            print(f'ERROR: неизвестные роли: {", ".join(unknown)}; есть: '
                  + ", ".join(sorted(roles)), file=sys.stderr)
            return 2
        if not args.model:
            parser.error('--agent требует --model')
        changed = 0
        for path in files:
            if path.stem in args.agents and set_model(path, args.model):
                changed += 1
        print(f'модель {args.model}: обновлено ролей {changed} ({", ".join(args.agents)})')
        warn_drift()
        return 0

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
        warn_drift()
        return 0

    changed = 0
    for path in files:
        if path.stem in args.exclude:
            continue
        if set_model(path, args.model):
            changed += 1
    print(f'модель {args.model}: обновлено ролей {changed}')
    warn_drift()
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
