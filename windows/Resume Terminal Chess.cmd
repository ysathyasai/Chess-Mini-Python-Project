@echo off
setlocal DisableDelayedExpansion
title Terminal Chess - Sathya Sai
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
py -3.12 -I -c "import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)" >nul 2>&1
if not errorlevel 1 goto use312
py -3 -I -c "import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)" >nul 2>&1
if not errorlevel 1 goto usepy
python -I -c "import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)" >nul 2>&1
if not errorlevel 1 goto usepython
echo Python 3.8 or newer is required. Python 3.12 is recommended.
echo Install a user-level Python from https://www.python.org/downloads/windows/ then retry.
echo This launcher does not install Python globally or change PATH.
pause
exit /b 1
:use312
py -3.12 -I -c "import sys,pathlib; p=pathlib.Path(sys.argv.pop(1)); data=p.read_bytes().replace(b'\r\n',b'\n'); exec(compile(data.split(b'\n# === PYTHON ===\n',1)[1],str(p),'exec'))" "%~f0" --resume-dialog %*
goto done
:usepy
py -3 -I -c "import sys,pathlib; p=pathlib.Path(sys.argv.pop(1)); data=p.read_bytes().replace(b'\r\n',b'\n'); exec(compile(data.split(b'\n# === PYTHON ===\n',1)[1],str(p),'exec'))" "%~f0" --resume-dialog %*
goto done
:usepython
python -I -c "import sys,pathlib; p=pathlib.Path(sys.argv.pop(1)); data=p.read_bytes().replace(b'\r\n',b'\n'); exec(compile(data.split(b'\n# === PYTHON ===\n',1)[1],str(p),'exec'))" "%~f0" --resume-dialog %*
:done
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" echo Launcher exited with code %RC%.
pause
exit /b %RC%
# === PYTHON ===
"""Read-only installer/launcher for Terminal Chess (Windows 11)."""
import argparse
import contextlib
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import uuid
import venv
import zipfile

REV = 'ba0fcfc62eee6cfc4e58c0982d340f1af01f8cd8'
REPO = 'ysathyasai/Chess-Mini-Python-Project'
ARCHIVE_URL = 'https://codeload.github.com/' + REPO + '/zip/' + REV
CHESS_URL = ('https://files.pythonhosted.org/packages/93/09/'
             '7d04d7581ae3bb8b598017941781bceb7959dd1b13e3ebf7b6a2cd843bc9/'
             'chess-1.11.2.tar.gz')
CHESS_HASH = 'a8b43e5678fdb3000695bdaa573117ad683761e5ca38e591c4826eba6d25bb39'
FILES = {
    'chess_game.py': 'c5616829507f7258ba39989eab8cbba7bc0516f4',
    'pyproject.toml': '8f50f95d0056a14df11e7c563a4808a99e968d3a',
    'requirements.txt': 'c87940bde9fc6d408deacb9bfedc7212f8e4a5f5',
    'README.md': '75ae4bb72ceee295816b38df9165f27ed7e7ca9c',
    'LICENSE': '43331eea0396db72f82f37368f4d9336366203f8',
    'test_chess_game.py': '62a925bd17e7c33623ea731c1ceb115e7cf7a13d',
}
DIST = 'sathya-sai-terminal-chess'
APP_VERSION = '0.1.0'


def say(message):
    print(message, flush=True)


def app_root():
    if os.name != 'nt' or not os.environ.get('LOCALAPPDATA'):
        raise RuntimeError('This launcher is intended for Windows 11 with LOCALAPPDATA available.')
    return Path(os.environ['LOCALAPPDATA']) / 'SathyaSai' / 'TerminalChess'


def clean_env():
    # Ignore unrelated Python/pip customizations, not the user's OS/proxy settings.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(('PIP_', 'PYTHON')) and k.upper() != 'VIRTUAL_ENV'}
    env['PIP_CONFIG_FILE'] = os.devnull
    return env


def run(command, **kwargs):
    return subprocess.run([str(x) for x in command], env=clean_env(), **kwargs)


def runtime_python(runtime):
    return runtime / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def runtime_command(runtime):
    return runtime / ('Scripts/terminal-chess.exe' if os.name == 'nt' else 'bin/terminal-chess')


def git_blob(data):
    return hashlib.sha1(('blob %d\0' % len(data)).encode('ascii') + data).hexdigest()


def hash_file(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(128 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def source_contents(path):
    # Read only known files; never extract arbitrary archive paths or symlinks.
    result = {}
    with zipfile.ZipFile(path) as archive:
        for name, expected in FILES.items():
            matches = [i for i in archive.infolist()
                       if i.filename.count('/') == 1 and i.filename.endswith('/' + name)]
            if len(matches) != 1 or matches[0].file_size > 1024 * 1024:
                raise ValueError('Invalid source archive member: ' + name)
            data = archive.read(matches[0])
            if git_blob(data) != expected:
                raise ValueError('Git blob checksum mismatch: ' + name)
            result[name] = data
    return result


def verify_chess_archive(path):
    if hash_file(path) != CHESS_HASH:
        raise ValueError('PyPI SHA-256 mismatch for chess-1.11.2.tar.gz')


def cached_download(path, url, validate, limit):
    if path.is_file():
        try:
            validate(path)
            return
        except (OSError, ValueError, zipfile.BadZipFile):
            say('Cached download is invalid; obtaining a fresh copy.')
    partial = path.with_name(path.name + '.part-' + uuid.uuid4().hex)
    say('Downloading ' + path.name + ' (first setup only)...')
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'TerminalChessLauncher/1.0'})
        with urllib.request.urlopen(req, timeout=60) as response, partial.open('xb') as out:
            total = 0
            while True:
                data = response.read(128 * 1024)
                if not data:
                    break
                total += len(data)
                if total > limit:
                    raise ValueError('Download exceeded expected size limit.')
                out.write(data)
        validate(partial)
        os.replace(partial, path)
    finally:
        if partial.exists():
            partial.unlink()


@contextlib.contextmanager
def setup_lock(root):
    # OS-held lock is released even if the process is terminated.
    path = root / 'setup.lock'
    with path.open('a+b') as lock:
        if path.stat().st_size == 0:
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        if os.name == 'nt':
            import msvcrt
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError('Another setup is running. Close it or try again when it finishes.') from exc
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError('Another setup is running.') from exc
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def healthy(runtime):
    py, cli = runtime_python(runtime), runtime_command(runtime)
    if not py.is_file() or not cli.is_file():
        return False
    code = ('import sys,importlib.metadata as m,chess,chess.pgn,chess_game; '
            'assert sys.prefix != sys.base_prefix; '
            'assert chess.__version__ == "1.11.2"; '
            'assert m.version("sathya-sai-terminal-chess") == "0.1.0"; '
            'assert callable(chess_game.cli)')
    try:
        return run([py, '-I', '-c', code], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def installed(root):
    try:
        info = json.loads((root / 'installed.json').read_text(encoding='utf-8'))
        name = info['runtime']
        if info['revision'] != REV or not re.fullmatch(r'runtime-[0-9a-f]{32}', name):
            return None
        runtime = root / name
        return runtime if healthy(runtime) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def install(root, runtime):
    cache = root / 'cache'
    cache.mkdir(exist_ok=True)
    archive = cache / ('source-' + REV + '.zip')
    chess_archive = cache / 'chess-1.11.2.tar.gz'
    cached_download(archive, ARCHIVE_URL, source_contents, 4 * 1024 * 1024)
    cached_download(chess_archive, CHESS_URL, verify_chess_archive, 10 * 1024 * 1024)
    say('Creating an isolated Python virtual environment...')
    venv.EnvBuilder(with_pip=True, system_site_packages=False).create(runtime)
    py = runtime_python(runtime)
    with tempfile.TemporaryDirectory(prefix='terminal-chess-source-') as folder:
        source = Path(folder)
        for name, data in source_contents(archive).items():
            (source / name).write_bytes(data)
        say('Installing the pinned local sources (pip may fetch build tools from PyPI)...')
        run([py, '-I', '-m', 'pip', '--isolated', '--disable-pip-version-check',
             '--no-input', '--cache-dir', cache / 'pip', 'install', '--no-deps',
             '--index-url', 'https://pypi.org/simple', chess_archive, source], check=True)
    run([py, '-I', '-m', 'pip', '--isolated', '--disable-pip-version-check', 'check'], check=True)
    if not healthy(runtime):
        raise RuntimeError('Installed package or isolated environment failed its health check.')
    run([runtime_command(runtime), '--help'], check=True, cwd=root)


def ensure_runtime(root):
    root.mkdir(parents=True, exist_ok=True)
    existing = installed(root)
    if existing:
        return existing
    with setup_lock(root):
        existing = installed(root)
        if existing:
            return existing
        runtime = root / ('runtime-' + uuid.uuid4().hex)
        say('Terminal Chess first setup / repair. Internet is needed only for missing setup files.')
        try:
            install(root, runtime)
            marker = root / ('installed-' + uuid.uuid4().hex + '.tmp')
            marker.write_text(json.dumps({'revision': REV, 'runtime': runtime.name}), encoding='utf-8')
            os.replace(marker, root / 'installed.json')
        except BaseException:
            # This unique runtime was created for this attempt and has never been used for play.
            shutil.rmtree(runtime, ignore_errors=True)
            raise
        say('Setup complete. Future launches use the local installation without pip or downloads.')
        return runtime


def saves_folder(root, custom=None):
    if custom is not None:
        custom = custom.expanduser().resolve()
        if not custom.is_dir():
            raise ValueError('--save-dir must point to an existing folder.')
        return custom
    folder = root / 'Chess_PGN'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def choose_pgn(saves):
    # Tk is optional; fall back to a terminal path prompt if unavailable.
    try:
        import tkinter as tk
        from tkinter import filedialog
        window = tk.Tk()
        try:
            window.withdraw()
            window.attributes('-topmost', True)
            selected = filedialog.askopenfilename(parent=window, initialdir=str(saves),
                title='Choose an unfinished Terminal Chess PGN', filetypes=[('PGN chess games', '*.pgn'), ('All files', '*.*')])
        finally:
            window.destroy()
        return Path(selected) if selected else None
    except Exception:
        selected = input('Enter the path to an unfinished PGN (blank cancels): ').strip().strip('"')
        return Path(selected) if selected else None


def game_args(saves, resume=None, no_clear=False):
    result = ['--save-dir', str(saves)]
    if resume is not None:
        resume = resume.expanduser().resolve()
        if not resume.is_file() or resume.suffix.lower() != '.pgn':
            raise ValueError('Choose an existing .pgn file.')
        result += ['--resume', str(resume)]
    if no_clear:
        result += ['--no-clear']
    return result


def verify_game(runtime, root):
    """Exercise real installed command from a disposable directory; never touch user PGNs."""
    cli = runtime_command(runtime)
    archive = root / 'cache' / ('source-' + REV + '.zip')
    with tempfile.TemporaryDirectory(prefix='terminal-chess-verify-') as folder:
        work = Path(folder)
        saves = work / 'saved games'
        saves.mkdir()
        sentinel = saves / 'existing.pgn'
        sentinel.write_bytes(b'Existing PGN sentinel - do not modify\n')
        def play(lines, extra=()):
            p = run([cli, '--no-clear', '--save-dir', saves, *extra], cwd=work,
                    input='\n'.join(lines) + '\n', text=True, encoding='utf-8',
                    errors='replace', stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
            if p.returncode:
                raise RuntimeError('Game command failed:\n' + p.stdout)
            return p.stdout
        first = play(['', 'White Test', 'Black Test', 'moves', 'e4', 'e5', 'undo', 'redo', 'history', 'flip', 'pieces', 'save', 'q'])
        assert 'Legal moves (20)' in first and 'Move restored' in first and 'Board view: Black' in first, first
        snapshots = list(saves.glob('chess_game_*.pgn'))
        assert len(snapshots) == 1, snapshots
        snapshot = snapshots[0]
        original = snapshot.read_bytes()
        assert b'[Result "*"]' in original and b'1. e4 e5 *' in original, original
        resumed = play(['Nf3', 'Nc6', 'offer draw', 'y', 'y'], ['--resume', snapshot])
        assert 'Resumed saved game' in resumed and 'Draw by agreement' in resumed, resumed
        files = list(saves.glob('chess_game_*.pgn'))
        assert len(files) == 2 and snapshot.read_bytes() == original, files
        final = next(p for p in files if p != snapshot)
        assert b'[Result "1/2-1/2"]' in final.read_bytes()
        assert sentinel.read_bytes() == b'Existing PGN sentinel - do not modify\n'
        mate = play(['', 'W', 'B', 'f3', 'e5', 'g4', 'Qh4#', 'n'])
        assert 'Checkmate! Black wins!' in mate, mate
        rejected = run([cli, '--resume', final, '--save-dir', saves], cwd=work,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        assert rejected.returncode == 2, rejected.stdout
        say('Installed CLI smoke checks passed: legal moves, undo/redo, flip, snapshot, resume, draw, mate, PGN preservation, invalid resume.')
        source = work / 'upstream'
        source.mkdir()
        for name, data in source_contents(archive).items():
            (source / name).write_bytes(data)
        say('Running the pinned upstream unit tests (in a temporary folder)...')
        run([runtime_python(runtime), '-m', 'unittest', 'discover', '-s', source,
             '-p', 'test_chess_game.py', '-v'], cwd=source, check=True)
    say('Verification complete. OS: ' + sys.platform + '; interpreter: ' + str(runtime_python(runtime)))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='Terminal Chess Launcher')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--resume', type=Path, metavar='PGN')
    group.add_argument('--resume-dialog', action='store_true')
    group.add_argument('--open-saves', action='store_true')
    group.add_argument('--verify', action='store_true')
    parser.add_argument('--save-dir', type=Path, metavar='DIRECTORY')
    parser.add_argument('--no-clear', action='store_true')
    parser.add_argument('pgn', type=Path, nargs='?', help='drag-and-drop an unfinished PGN')
    args = parser.parse_args(argv)
    if args.pgn and (args.resume or args.resume_dialog or args.open_saves or args.verify):
        parser.error('Use only one launch mode.')
    root = app_root()
    if args.verify:
        verify_game(ensure_runtime(root), root)
        return 0
    saves = saves_folder(root, args.save_dir)
    if args.open_saves:
        os.startfile(str(saves))
        return 0
    resume = args.resume or args.pgn
    if args.resume_dialog:
        resume = choose_pgn(saves)
        if resume is None:
            return 0
    cli_args = game_args(saves, resume, args.no_clear)
    runtime = ensure_runtime(root)
    say('Saved games: ' + str(saves))
    return run([runtime_command(runtime), *cli_args], cwd=saves.parent).returncode


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        say('\nCancelled.')
        raise SystemExit(130)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile, AssertionError) as exc:
        print('\nTerminal Chess launcher: ' + str(exc), file=sys.stderr, flush=True)
        print('No saved games were removed by the launcher. If setup failed, check your connection and retry.', file=sys.stderr)
        raise SystemExit(1)
