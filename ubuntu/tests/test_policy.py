import importlib.util
from pathlib import Path
import unittest
import uuid


p = Path(__file__).resolve().parents[1] / "deploy.py"
spec = importlib.util.spec_from_file_location("noble_deploy",p)
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class Policy(unittest.TestCase):
    def test_exact_transfer(self):
        for addr in ("10.45.90.2", "172.16.31.3", "192.168.36.4"):
            for mode in ("key","password"):
                line=f"{uuid.uuid4()} {addr}"
                self.assertEqual(deploy.convert_policy(line+"\n", mode),f"{line} {mode}\n".encode())

    def test_reject_foreign_policy(self):
        ident=str(uuid.uuid4())
        for peer in ("127.0.0.1", "0.0.0.0", "::1", "192.0.2.1", "172.15.255.254", "192.168.22.0/24",
                     "192.168.22.*","192.168.22.8 password","192.168.22.8\nMatch all",""):
            with self.assertRaises(SystemExit):
                deploy.convert_policy(f"{ident} {peer}","password")
        for ident in ("bad", str(uuid.UUID(int=0)), uuid.uuid4().hex):
            with self.assertRaises(SystemExit):
                deploy.convert_policy(f"{ident} 10.0.0.1","key")
        for mode in ("all","off","none","yes",""):
            with self.assertRaises(SystemExit):
                deploy.convert_policy(f"{uuid.uuid4()} 10.0.0.1",mode)


if __name__ == "__main__":
    unittest.main()
