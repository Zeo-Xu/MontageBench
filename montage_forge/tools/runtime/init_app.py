#!/usr/bin/env python3
"""init_app.py — Initialize a MontageForge app workspace.

Default workspace root: `$MONTAGE_WORK_ROOT` or current working directory (`--root` overrides).

Usage:
  init_app.py --app <name> [--form toolsite|single_webapp|web_local|electron|native|saas|tool_hub] [--root DIR] [--dry]
  init_app.py --app <name> --from <existing_app_dir> [--form ...] [--root DIR] [--dry]

Behavior (idempotent — existing files are never overwritten):
  - Creates standard workspace skeleton (`mech/`, `guest/`, `app_tools/ext/`, `exploration/`,
    `deps/`, `tasks/`, `demos/`, `logs/`, plus `legacy/` in `--from` migration mode).
  - Writes starter `tier_config.json`, `fields.json`, `skill_version.json`,
    `logs/PROGRESS.md`, `logs/INIT.md`, and `app_tools/ext/README.md`.
  - In `--from` mode, copies editable driver/config/crawl files and symlinks large or read-only
    reference artifacts under `legacy/` (never modifies the source directory).
Exit codes: 0 on success, 2 on invalid arguments or path errors.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = Path(os.environ.get('MONTAGE_FORGE_ROOT') or HERE.parent.parent).resolve()
WORK_ROOT = Path(os.environ.get('MONTAGE_WORK_ROOT') or Path.cwd())

SKELETON = ['mech', 'guest', 'app_tools', 'app_tools/ext', 'exploration', 'deps', 'tasks', 'demos', 'logs']

# ---- Migration mode (--from): paths relative to source workspace ----
COPY_DIRS = ['mech', 'guest']
COPY_FILES = ['manifest.json', 'profile.json']
COPY_EXPLORATION = ['runs', 'inventory.jsonl', 'crawl_runs.jsonl', 'substrate_probe.md', 'web', 'attempts']
COPY_ACCOUNT = ['logs/account_map.json', 'logs/account_baseline', 'account_map.json']
LEGACY_EXPLORATION = ['probe_log', 'dep_probe_log', 'hypotheses.jsonl', 'dependency_inventory.jsonl', 'catalog', 'heldout']
LEGACY_FILES = ['tier_config.json', 'feature_map.json', 'logs/PROGRESS.md', 'fields.json']
LEGACY_DIRS = ['tools']
NOT_COPIED = ['tasks/', 'gate_pass_*.json', 'oracle_generation/', 'oracle_generation_probe/', 'demos/', 'pack/',
              'logs/ (except account_map)', 'other exploration/ receipts']
SKIP_NAMES = {'__pycache__', '.gate_secret'}
BIG_COPY_MB = 100
TC_CARRY = ['shell_paths', 'nonvisible_fields', 'field_cmp', 'field_class', 'reader_ops', 'basic_writer_ops', 'lifecycle_ops',
            'page_field', 'today_field', 'relative_date_fields', 'record_screen', 'reload_op', 'name_arg_keys', 'volatile_fields',
            'ubiq_keep', 'ubiq_force', 'hub_writers', 'config_na', 'random_fields', 'heldout_setting_fields']


def now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def skill_commit():
    try:
        out = subprocess.run(['git', '-C', str(SKILL), 'rev-parse', 'HEAD'], capture_output=True, text=True, timeout=10).stdout.strip()
        if out:
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    ver_file = SKILL / 'tools' / 'idloc' / 'VERSION'
    if ver_file.is_file():
        return 'release-v' + ver_file.read_text(encoding='utf-8').strip()
    return None


def tier_config_template(form, legacy=None):
    tc = {
        '_doc': 'MontageForge tier_config (key reference: standards/TIER_CONFIG.md; form defaults: profiles/forms.json)',
        'form': form,
        'heldout_enabled': True,
        'record_screen': [1280, 800],
        'reload_op': {'op': 'reload'},
        'page_field': 'page',
        'nonvisible_fields': [],
        'field_class': {},
        'wait_stable': {'enabled': True, 'timed_writers': []},
        'config_na': {},
        'showcase': {'writer_alt_cross_page_guard': True},
        'reader_scope_lint': 'blocking',
        'nondeterministic_readers': [],
        'present_norm': {},
        'present_norm_enforce': True,
    }
    carried = []
    for k in TC_CARRY:
        if legacy and k in legacy:
            tc[k] = legacy[k]
            carried.append(k)
    return tc, carried


FIELDS_TEMPLATE = {
    'op_controls': {},
    'derived_pages': {},
    'page_alias': {},
    'fields': {},
    'value_classes': {},
    'present_norm': {},
}


def du_mb(p, cap_files=20000):
    """Estimate directory size in MB; returns inf once file count exceeds cap_files."""
    if p.is_file():
        return p.stat().st_size / 2 ** 20
    tot, n = 0, 0
    for dp, dn, fn in os.walk(p):
        dn[:] = [d for d in dn if d not in SKIP_NAMES]
        for f in fn:
            n += 1
            if n > cap_files:
                return float('inf')
            try:
                tot += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    return tot / 2 ** 20


class Plan:
    def __init__(self, dry, progress=None):
        self.dry, self.ops = dry, []
        self.progress = progress or (lambda m: None)

    def link(self, src, dst):
        if not src.exists():
            return False
        if dst.exists() or dst.is_symlink():
            self.ops.append(('keep', str(dst)))
            return True
        self.ops.append(('link', f'{dst} -> {src}'))
        if not self.dry:
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(src, dst)
        return True

    def mkdir(self, p):
        if not p.exists():
            self.ops.append(('mkdir', str(p)))
            if not self.dry:
                p.mkdir(parents=True, exist_ok=True)

    def write(self, p, text):
        if p.exists():
            self.ops.append(('keep', str(p)))
            return
        self.ops.append(('write', str(p)))
        if not self.dry:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding='utf-8')

    def copy(self, src, dst):
        if not src.exists():
            return False
        if dst.exists():
            self.ops.append(('keep', str(dst)))
            return True
        if self.dry and any(o[0] == 'copy' and str(dst).startswith(o[1].split(' -> ')[1] + os.sep) for o in self.ops):
            return True
        self.ops.append(('copy', f'{src} -> {dst}'))
        t0 = time.time()
        self.progress(f'copy {src.name} ...')
        if not self.dry:
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + '.partial')
            if tmp.is_dir() and not tmp.is_symlink():
                shutil.rmtree(tmp)
            elif tmp.exists() or tmp.is_symlink():
                tmp.unlink()
            if src.is_dir():
                shutil.copytree(src, tmp, symlinks=True, ignore=shutil.ignore_patterns(*SKIP_NAMES, '*.pyc'))
                self.fix_links(src, tmp)
            else:
                shutil.copy2(src, tmp)
            os.replace(tmp, dst)
        if not self.dry:
            self.progress(f'copy {src.name} done {time.time() - t0:.0f}s')
        return True

    def fix_links(self, src, tmp):
        """Post-process symlinks after copytree(symlinks=True):
        keep in-subtree relative links, dereference out-of-subtree files,
        convert out-of-subtree dirs to absolute symlinks, and flag broken links.
        """
        src_r = Path(src).resolve()
        for dirpath, dirnames, files in os.walk(tmp):
            for nm in list(dirnames) + files:
                p_ = Path(dirpath) / nm
                if not p_.is_symlink():
                    continue
                rel = p_.relative_to(tmp)
                orig = Path(src) / rel
                target = Path(os.path.realpath(orig))
                if str(target).startswith(str(src_r) + os.sep) and target.exists():
                    continue
                p_.unlink()
                if target.is_file():
                    shutil.copy2(target, p_)
                    self.ops.append(('deref', f'{rel} <- {target}'))
                elif target.is_dir():
                    os.symlink(target, p_)
                    self.ops.append(('abslink', f'{rel} -> {target}'))
                else:
                    os.symlink(os.readlink(orig), p_)
                    self.ops.append(('broken', f'{rel} -> {os.readlink(orig)}'))


def check_links(ws):
    """Return sorted relative paths of broken symlinks inside workspace `ws`."""
    bad = []
    for dirpath, dirnames, files in os.walk(ws):
        for nm in list(dirnames) + files:
            p_ = Path(dirpath) / nm
            if p_.is_symlink() and not p_.exists():
                bad.append(str(p_.relative_to(ws)))
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
    return sorted(bad)


def init(app, form, root=WORK_ROOT, src=None, dry=False, progress=None):
    ws = Path(root) / app
    P = Plan(dry, progress)
    if src:
        src = Path(src).resolve()
        if not src.is_dir():
            raise SystemExit(f'Source workspace does not exist: {src}')
        if ws.resolve() == src or str(ws.resolve()).startswith(str(src) + os.sep):
            raise SystemExit('Target workspace cannot be inside the source workspace')
    P.mkdir(ws)
    copied, missing, linked = [], [], []

    def cp_or_link(s_, d_, label):
        if s_.is_dir() and du_mb(s_) > BIG_COPY_MB:
            if P.link(s_, ws / 'legacy' / label.replace('/', '__')):
                linked.append(f'{label} (>{BIG_COPY_MB}MB, symlinked under legacy/)')
            return True
        return P.copy(s_, d_)

    legacy_tc = None
    if src:
        for d in COPY_DIRS:
            (copied if cp_or_link(src / d, ws / d, d) else missing).append(d)
        for f in COPY_FILES:
            (copied if P.copy(src / f, ws / f) else missing).append(f)
        for x in COPY_EXPLORATION:
            (copied if cp_or_link(src / 'exploration' / x, ws / 'exploration' / x, 'exploration/' + x) else missing).append('exploration/' + x)
        for x in COPY_ACCOUNT:
            if P.copy(src / x, ws / 'logs' / Path(x).name):
                copied.append(x)
        for x in LEGACY_EXPLORATION:
            if P.link(src / 'exploration' / x, ws / 'legacy' / 'exploration' / x):
                linked.append('exploration/' + x)
        for x in LEGACY_FILES:
            if P.link(src / x, ws / 'legacy' / x.replace('/', '__')):
                linked.append(x)
        for x in LEGACY_DIRS:
            if P.link(src / x, ws / 'legacy' / x):
                linked.append(x + '/')
        try:
            legacy_tc = json.loads((src / 'tier_config.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            legacy_tc = None

    for d in SKELETON + (['legacy', 'legacy/exploration'] if src else []):
        P.mkdir(ws / d)
    tc, carried = tier_config_template(form, legacy_tc)
    P.write(ws / 'tier_config.json', json.dumps(tc, ensure_ascii=False, indent=1) + '\n')
    P.write(ws / 'fields.json', json.dumps(FIELDS_TEMPLATE, ensure_ascii=False, indent=1) + '\n')
    P.write(
        ws / 'skill_version.json',
        json.dumps(
            {
                'skill': 'montage-forge',
                'commit': skill_commit(),
                'started': now(),
                'by': 'init_app',
                'note': 'Provenance record (SCHEMAS.md)',
            },
            ensure_ascii=False,
            indent=1,
        )
        + '\n',
    )
    mode = 'from_existing' if src else 'newapp'
    first = (
        'Stage 0: migrate driver to pass driver-lint and re-verify Gate 1'
        if src
        else 'Stage 0: bring up target app environment, implement driver, configure tier_config.json & fields.json'
    )
    P.write(
        ws / 'logs' / 'PROGRESS.md',
        f'# {app} PROGRESS ({mode})\n\n- {now()} init_app initialized workspace'
        + (f' (migrated from {src})' if src else '')
        + f'\n- NEXT={first}\n',
    )
    P.write(
        ws / 'app_tools' / 'ext' / 'README.md',
        'App extension hooks (loaded by tools/lib/app_ext.py): readers.py (READERS = {field: fn}), '
        'design_hints.md / .json, checks.py (check_*(app) -> list).\n'
        'Files placed directly in app_tools/ matching a shared tool name are tracked as local overrides '
        '(must-class overrides require maintainer approval via tools/lib/overrides.py).\n',
    )
    lines = [f'# INIT ({now()}, {mode})', '', f'- workspace: {ws}', f'- form: {form}', f'- skill commit: {skill_commit()}']
    if src:
        lines += [
            f'- source workspace (read-only): {src}',
            '',
            '## Copied from source',
            *[f'- {x}' for x in copied],
            '',
            '## Not present in source (skipped)',
            *[f'- {x}' for x in missing],
            '',
            '## Read-only symlinks under legacy/',
            *[f'- {x}' for x in linked],
            '',
            '## Intentionally not copied',
            *[f'- {x}' for x in NOT_COPIED],
            '',
            '## tier_config keys carried over',
            '- ' + (', '.join(carried) or '(none)'),
            '',
            'Legacy probe/hypothesis logs live under legacy/ for reference only; re-run probes for Gate 1.',
            'If copied mech/ contains old copies of mech_base.py / readkit*.py / read_stable.py, delete them and import from tools/lib.',
        ]
    P.write(ws / 'logs' / 'INIT.md', '\n'.join(lines) + '\n')
    if not dry:
        bad = check_links(ws)
        if bad:
            raise SystemExit(
                f'init_app: workspace contains {len(bad)} broken symlink(s): {bad[:10]}'
            )
    return ws, P.ops


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--app', required=True, help='App workspace name')
    ap.add_argument('--form', required=True, help='App form (toolsite|single_webapp|web_local|electron|native|saas|tool_hub)')
    ap.add_argument('--from', dest='src', help='Optional existing workspace to migrate from')
    ap.add_argument('--root', default=str(WORK_ROOT), help='Parent directory for the workspace')
    ap.add_argument('--dry', action='store_true', help='Print planned actions without writing files')
    a = ap.parse_args(argv)
    forms = json.loads((SKILL / 'profiles' / 'forms.json').read_text(encoding='utf-8'))
    form = forms.get('_aliases', {}).get(a.form, a.form)
    if form not in forms or form.startswith('_'):
        print(f'Unknown form {a.form!r} (see profiles/forms.json)', file=sys.stderr)
        return 2
    ws, ops = init(a.app, form, a.root, a.src, a.dry)
    for op in ops:
        print(('[dry] ' if a.dry else '') + '\t'.join(op))
    print(f'workspace={ws}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
