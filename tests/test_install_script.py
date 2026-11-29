import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestShellScriptsSyntax(unittest.TestCase):
    def test_all_shell_scripts_pass_bash_n(self):
        rel_scripts = [
            "install.sh",
            "deploy/install-service.sh",
            "site/deploy.sh",
            "site/make_download.sh",
            "tests/run_all.sh",
        ]
        for rel in rel_scripts:
            path = ROOT / rel
            self.assertTrue(path.is_file(), f"missing script: {rel}")
            r = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{rel}: {r.stderr}")


if __name__ == "__main__":
    unittest.main()
