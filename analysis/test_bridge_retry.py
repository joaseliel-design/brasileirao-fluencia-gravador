"""Isolated tests for bridge retry; no network, audio or school data."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

SOURCE = Path(__file__).with_name("analyze.py")

class BridgeTests(unittest.TestCase):
    def run_bridge(self, responses):
        post = Mock(side_effect=responses)
        sleep = Mock()
        ns = dict(BRIDGE_URL="mock", BRIDGE_TOKEN="mock", BRIDGE_MAX_ATTEMPTS=5,
                  BRIDGE_BACKOFF_S=2, requests=SimpleNamespace(post=post, Timeout=TimeoutError,
                  ConnectionError=ConnectionError), time=SimpleNamespace(sleep=sleep))
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))
                 and n.name in ("bridge", "BridgeTransientError")]
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), ns)
        return ns["bridge"], post, sleep

    def response(self, data, status=200):
        return SimpleNamespace(status_code=status, raise_for_status=lambda: None, json=lambda: data)

    def test_lock_then_success(self):
        f,p,s = self.run_bridge([self.response({"ok":False,"error":"Lock timeout: another process was holding the lock for too long."}), self.response({"ok":True,"job":None})])
        self.assertEqual(f("next"), {"ok":True,"job":None})
        self.assertEqual(p.call_count, 2)
        s.assert_called_once_with(2)

    def test_persistent_lock(self):
        f,p,s = self.run_bridge([self.response({"ok":False,"error":"Lock timeout"})]*5)
        with self.assertRaisesRegex(RuntimeError, "after 5 attempts"): f("next")
        self.assertEqual(p.call_count, 5)
        self.assertEqual([a.args[0] for a in s.call_args_list], [2,4,8,16])

    def test_other_error(self):
        f,p,s = self.run_bridge([self.response({"ok":False,"error":"Não autorizado."})])
        with self.assertRaisesRegex(RuntimeError, "Não autorizado"): f("next")
        self.assertEqual(p.call_count, 1)
        s.assert_not_called()

    def test_no_new_retry_for_result(self):
        f,p,s = self.run_bridge([self.response({"ok":False,"error":"Lock timeout"})])
        with self.assertRaisesRegex(RuntimeError, "Lock timeout"): f("result", result={})
        self.assertEqual(p.call_count, 1)
        s.assert_not_called()

    def test_empty_queue(self):
        f,p,s = self.run_bridge([self.response({"ok":True,"job":None})])
        self.assertIsNone(f("next")["job"])
        self.assertEqual(p.call_count, 1)
        s.assert_not_called()

if __name__ == "__main__":
    unittest.main()
