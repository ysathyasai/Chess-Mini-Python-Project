import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import importlib.util

spec = importlib.util.spec_from_file_location("launcher", Path(__file__).with_name("launcher-source.py"))
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)

class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='Terminal Chess test ')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_git_blob_matches_reviewed_requirement(self):
        self.assertEqual(L.git_blob(b'chess==1.11.2\n'), L.FILES['requirements.txt'])

    def test_archive_exact_members_only(self):
        p = self.root / 'source.zip'
        with zipfile.ZipFile(p,'w') as z:
            z.writestr('repo/requirements.txt',b'chess==1.11.2\n')
            z.writestr('../outside.txt',b'not extracted')
        with patch.object(L,'FILES',{'requirements.txt':L.FILES['requirements.txt']}):
            self.assertEqual(L.source_contents(p),{'requirements.txt':b'chess==1.11.2\n'})
        self.assertFalse((self.root/'outside.txt').exists())

    def test_archive_rejects_wrong_hash(self):
        p = self.root / 'source.zip'
        with zipfile.ZipFile(p,'w') as z:
            z.writestr('repo/requirements.txt',b'chess==2.0.0\n')
        with patch.object(L,'FILES',{'requirements.txt':L.FILES['requirements.txt']}):
            with self.assertRaisesRegex(ValueError,'checksum mismatch'):
                L.source_contents(p)

    def test_archive_rejects_duplicate(self):
        p = self.root / 'source.zip'
        with zipfile.ZipFile(p,'w') as z:
            z.writestr('repo/requirements.txt',b'chess==1.11.2\n')
            z.writestr('other/requirements.txt',b'chess==1.11.2\n')
        with patch.object(L,'FILES',{'requirements.txt':L.FILES['requirements.txt']}):
            with self.assertRaises(ValueError): L.source_contents(p)

    def test_cached_download_never_network_when_valid(self):
        p = self.root/'cached'
        p.write_bytes(b'valid')
        with patch.object(L.urllib.request,'urlopen',side_effect=AssertionError('network')):
            L.cached_download(p,'https://example.invalid',lambda path: self.assertEqual(path.read_bytes(),b'valid'),100)

    def test_download_validates_before_publish_and_cleans_partial(self):
        p = self.root/'download'
        def check(path):
            if path.read_bytes()!=b'valid': raise ValueError('checksum')
        with patch.object(L.urllib.request,'urlopen',return_value=io.BytesIO(b'bad')):
            with self.assertRaises(ValueError): L.cached_download(p,'https://example.invalid',check,100)
        self.assertFalse(p.exists()); self.assertEqual(list(self.root.iterdir()),[])
        with patch.object(L.urllib.request,'urlopen',return_value=io.BytesIO(b'valid')):
            L.cached_download(p,'https://example.invalid',check,100)
        self.assertEqual(p.read_bytes(),b'valid')

    def test_sha256_verification(self):
        p = self.root/'dependency'; p.write_bytes(b'fixture')
        with patch.object(L,'CHESS_HASH',hashlib.sha256(b'fixture').hexdigest()): L.verify_chess_archive(p)
        with self.assertRaises(ValueError): L.verify_chess_archive(p)

    def test_save_directory_and_resume_never_modify_pgn(self):
        saves=L.saves_folder(self.root)
        p=saves/'old & game.pgn'; p.write_bytes(b'old PGN')
        other=self.root/'Other Games'; other.mkdir()
        self.assertEqual(L.saves_folder(self.root),saves)
        self.assertEqual(L.saves_folder(self.root,other),other.resolve())
        self.assertEqual(L.game_args(saves,p,True),['--save-dir',str(saves),'--resume',str(p.resolve()),'--no-clear'])
        self.assertEqual(p.read_bytes(),b'old PGN')
        with self.assertRaises(ValueError): L.game_args(saves,saves/'missing.pgn')
        with self.assertRaises(ValueError): L.saves_folder(self.root,self.root/'missing')

    def test_install_marker_written_only_after_success_and_offline_reuse(self):
        saves=L.saves_folder(self.root); p=saves/'existing.pgn'; p.write_bytes(b'keep')
        def fixture_install(root,runtime): runtime.mkdir()
        with patch.object(L,'install',side_effect=fixture_install) as install, patch.object(L,'healthy',side_effect=lambda p:p.is_dir()):
            runtime=L.ensure_runtime(self.root)
            self.assertEqual(L.ensure_runtime(self.root),runtime)
            self.assertEqual(install.call_count,1)
        self.assertEqual(p.read_bytes(),b'keep')
        self.assertEqual(json.loads((self.root/'installed.json').read_text())['revision'],L.REV)

    def test_failed_install_keeps_games_and_can_retry(self):
        saves=L.saves_folder(self.root); p=saves/'existing.pgn'; p.write_bytes(b'keep')
        def bad(root,runtime): runtime.mkdir(); raise RuntimeError('setup failure')
        with patch.object(L,'install',side_effect=bad):
            with self.assertRaises(RuntimeError): L.ensure_runtime(self.root)
        self.assertFalse((self.root/'installed.json').exists())
        self.assertFalse(list(self.root.glob('runtime-*')))
        self.assertEqual(p.read_bytes(),b'keep')
        with patch.object(L,'install',side_effect=lambda root,runtime:runtime.mkdir()), patch.object(L,'healthy',side_effect=lambda p:p.is_dir()):
            self.assertTrue(L.ensure_runtime(self.root).is_dir())

    def test_rejects_malformed_marker_path(self):
        (self.root/'installed.json').write_text(json.dumps({'revision':L.REV,'runtime':'../outside'}))
        self.assertIsNone(L.installed(self.root))

    def test_lock_excludes_concurrent_setup(self):
        with L.setup_lock(self.root):
            with self.assertRaises(RuntimeError):
                with L.setup_lock(self.root): pass
        with L.setup_lock(self.root): pass

    def test_real_venv_isolation_and_environment(self):
        runtime=self.root/'runtime'
        L.venv.EnvBuilder(with_pip=True,system_site_packages=False).create(runtime)
        p=L.run([L.runtime_python(runtime),'-I','-c','import sys; assert sys.prefix != sys.base_prefix; print(sys.prefix)'],stdout=subprocess.PIPE,text=True,check=True)
        self.assertEqual(Path(p.stdout.strip()).resolve(),runtime.resolve())
        cfg=(runtime/'pyvenv.cfg').read_text()
        self.assertIn('include-system-site-packages = false',cfg.lower())
        with patch.dict(os.environ,{'PYTHONPATH':'bad','PIP_INDEX_URL':'bad'}):
            env=L.clean_env(); self.assertNotIn('PYTHONPATH',env); self.assertNotIn('PIP_INDEX_URL',env)

    def test_direct_argument_passthrough(self):
        p=self.root/'Original Game.pgn'; p.write_bytes(b'keep')
        runtime=self.root/'runtime'
        with patch.object(L,'app_root',return_value=self.root),patch.object(L,'ensure_runtime',return_value=runtime),patch.object(L,'run',return_value=subprocess.CompletedProcess([],0)) as run:
            self.assertEqual(L.main([str(p),'--no-clear']),0)
            self.assertEqual(run.call_args.args[0],[L.runtime_command(runtime),'--save-dir',str(self.root/'Chess_PGN'),'--resume',str(p.resolve()),'--no-clear'])
        self.assertEqual(p.read_bytes(),b'keep')

    def test_embedded_sources_match(self):
        folder=Path(__file__).parent
        source=(folder/'launcher-source.py').read_bytes().replace(b'\r\n',b'\n')
        for name in ('Play Terminal Chess.cmd','Resume Terminal Chess.cmd','Open Saved Games.cmd','Verify Terminal Chess.cmd'):
            with self.subTest(name=name):
                data=(folder/name).read_bytes().replace(b'\r\n',b'\n')
                header, embedded=data.split(b'\n# === PYTHON ===\n',1)
                self.assertEqual(embedded,source)
                compile(embedded,name,'exec')
                self.assertIn(b'exit /b %RC%',header)

if __name__=='__main__': unittest.main(verbosity=2)
