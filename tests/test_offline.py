"""Offline tests: a local mock of the AZcaptcha API, no network, no API key.

Run with:  python -m unittest discover -s tests -v
"""

import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "azcaptcha.py"

STATE = {
    "tasks": {},
    "calls": [],
    "next_id": 1000,
    "fail_with": None,
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # silence the mock
        pass

    def _json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode()
        path = self.path.strip("/")

        if self.headers.get("Content-Type", "").startswith("application/x-www-form-urlencoded"):
            payload = dict(pair.split("=", 1) for pair in raw.split("&") if "=" in pair)
        else:
            payload = json.loads(raw or "{}")
        STATE["calls"].append({"path": path, "payload": payload})

        if STATE["fail_with"]:
            error_id, code = STATE["fail_with"]
            return self._json({"errorId": error_id, "errorCode": code}, status=200)

        if path == "createTask":
            task = payload.get("task") or {}
            if not task.get("type"):
                return self._json({"errorId": 14, "errorCode": "ERROR_BAD_PARAMETERS"})
            STATE["next_id"] += 1
            task_id = STATE["next_id"]
            STATE["tasks"][task_id] = task
            return self._json({"errorId": 0, "taskId": task_id})

        if path == "getTaskResult":
            task_id = int(payload.get("taskId"))
            task = STATE["tasks"].get(task_id)
            if task is None:
                return self._json({"errorId": 55, "errorCode": "ERROR_TASK_ABSENT"})
            return self._json({
                "errorId": 0,
                "status": "ready",
                "solution": {"gRecaptchaResponse": "P0_token_for_%s" % task["type"]},
                "cost": "0.0015",
            })

        if path == "getBalance":
            return self._json({"errorId": 0, "balance": 4.2})

        if path == "in.php":
            action = payload.get("action")
            if action == "get":
                return self._json({"status": 0, "request": "ERROR_IMAGE_NOT_FOUND"})
            if action == "reportbad":
                return self._json({"status": 1, "request": "OK_REPORT_RECORDED"})
            return self._json({"status": 1, "request": "123456789"})

        if path == "res.php":
            action = payload.get("action")
            if action == "get":
                return self._json({"status": 1, "request": "P1_classic_token"})
            return self._json({"status": 1, "request": "OK_REPORT_RECORDED"})

        if path == "getQueueStats":
            return self._json({"errorId": 0, "queueId": payload.get("queueId"), "waiting": 3, "load": 12.5})

        return self._json({"errorId": 14, "errorCode": "ERROR_BAD_PARAMETERS"}, status=404)


class CliTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        STATE["tasks"].clear()
        STATE["calls"].clear()
        STATE["fail_with"] = None

    def run_cli(self, *args, env_extra=None):
        env = dict(os.environ)
        env.update({
            "AZCAPTCHA_API_KEY": "test-key",
            "AZCAPTCHA_BASE_URL": self.base,
            "AZCAPTCHA_ENV_FILE": str(ROOT / "tests" / ".env.none"),
            "PYTHONIOENCODING": "utf-8",
        })
        env.update(env_extra or {})
        proc = subprocess.run(
            [sys.executable, str(CLI)] + list(args),
            capture_output=True, text=True, env=env, timeout=60,
        )
        return proc

    # -- account -----------------------------------------------------------------

    def test_balance(self):
        proc = self.run_cli("balance")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["balance"], 4.2)
        self.assertEqual(STATE["calls"][0]["payload"]["clientKey"], "test-key")

    def test_queue_and_queues(self):
        proc = self.run_cli("queue", "--id", "18", "--jq", "waiting")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "3")
        proc = self.run_cli("queues", "--compact")
        self.assertIn("HCaptchaTaskProxyless", proc.stdout)

    # -- hCaptcha (the headline task) --------------------------------------------

    def test_hcaptcha_proxyless_task_shape(self):
        proc = self.run_cli(
            "hcaptcha", "--website-url", "https://example.com", "--website-key", "abc-123", "--wait",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = list(STATE["tasks"].values())[0]
        self.assertEqual(task["type"], "HCaptchaTaskProxyless")
        self.assertEqual(task["websiteURL"], "https://example.com")
        self.assertEqual(task["websiteKey"], "abc-123")
        self.assertNotIn("proxyType", task)
        self.assertEqual(json.loads(proc.stdout)["solution"]["gRecaptchaResponse"], "P0_token_for_HCaptchaTaskProxyless")

    def test_hcaptcha_enterprise_rqdata(self):
        proc = self.run_cli(
            "hcaptcha", "--website-url", "https://example.com", "--website-key", "k",
            "--enterprise", "--rqdata", "blob123", "--wait",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = list(STATE["tasks"].values())[0]
        self.assertIs(task["isEnterprise"], True)
        self.assertEqual(task["enterprisePayload"], {"rqdata": "blob123"})

    def test_hcaptcha_with_proxy_switches_type(self):
        proc = self.run_cli(
            "hcaptcha", "--website-url", "https://example.com", "--website-key", "k",
            "--proxy", "http://user:pa%24s@1.2.3.4:8080", "--wait",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = list(STATE["tasks"].values())[0]
        self.assertEqual(task["type"], "HCaptchaTask")
        self.assertEqual(task["proxyType"], "http")
        self.assertEqual(task["proxyAddress"], "1.2.3.4")
        self.assertEqual(task["proxyPort"], 8080)
        self.assertEqual(task["proxyLogin"], "user")
        self.assertEqual(task["proxyPassword"], "pa$s")

    def test_hcaptcha_separate_proxy_flags(self):
        proc = self.run_cli(
            "hcaptcha", "--website-url", "https://e.com", "--website-key", "k",
            "--proxy-type", "socks5", "--proxy-address", "5.6.7.8", "--proxy-port", "1080",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = list(STATE["tasks"].values())[0]
        self.assertEqual(task["proxyType"], "socks5")
        self.assertEqual(task["proxyPort"], 1080)

    def test_hcaptcha_default_proxy_env(self):
        proc = self.run_cli(
            "hcaptcha", "--website-url", "https://e.com", "--website-key", "k",
            env_extra={"AZCAPTCHA_PROXY": "socks5://9.9.9.9:1080"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = list(STATE["tasks"].values())[0]
        self.assertEqual(task["type"], "HCaptchaTask")
        self.assertEqual(task["proxyAddress"], "9.9.9.9")

    # -- other task types --------------------------------------------------------

    def test_image_from_file(self):
        img = ROOT / "tests" / "pixel.png"
        img.write_bytes(
            bytes.fromhex(
                "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                "0000000a49444154789c6360000002000154a24f610000000049454e44ae426082"
            )
        )
        try:
            proc = self.run_cli("image", "--file", str(img), "--wait")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            task = list(STATE["tasks"].values())[0]
            self.assertEqual(task["type"], "ImageToTextTask")
            self.assertTrue(task["body"].startswith("iVBOR"))
            self.assertNotIn("data:", task["body"])
        finally:
            img.unlink()

    def test_image_requires_source(self):
        proc = self.run_cli("image")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--file", proc.stderr)

    def test_grid(self):
        proc = self.run_cli("grid", "--body-base64", "AAAA", "--textinstructions", "buses", "--rows", "3", "--columns", "3")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = list(STATE["tasks"].values())[0]
        self.assertEqual(task["type"], "RecaptchaV2GridTask")
        self.assertEqual(task["textinstructions"], "buses")

    def test_turnstile_and_cloudflare(self):
        self.assertEqual(self.run_cli("turnstile", "--website-url", "https://e.com", "--website-key", "0x4").returncode, 0)
        self.assertEqual(self.run_cli("cloudflare", "--website-url", "https://e.com").returncode, 0)
        types = [t["type"] for t in STATE["tasks"].values()]
        self.assertIn("TurnstileTaskProxyless", types)
        self.assertIn("CloudflareChallengeTaskProxyless", types)

    def test_recaptcha_v3_defaults(self):
        proc = self.run_cli("recaptcha-v3", "--website-url", "https://e.com", "--website-key", "k")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = list(STATE["tasks"].values())[0]
        self.assertEqual(task["type"], "RecaptchaV3TaskProxyless")
        self.assertEqual(task["minScore"], 0.3)
        self.assertEqual(task["pageAction"], "verify")

    def test_create_generic(self):
        proc = self.run_cli(
            "create", "--type", "FunCaptchaTaskProxyless",
            "--param", "websiteURL=https://e.com", "--param", "websiteKey=PK",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = list(STATE["tasks"].values())[0]
        self.assertEqual(task["type"], "FunCaptchaTaskProxyless")
        self.assertEqual(task["websiteKey"], "PK")

    def test_create_requires_type(self):
        proc = self.run_cli("create", "--param", "a=b")
        self.assertEqual(proc.returncode, 2)

    # -- results and errors ------------------------------------------------------

    def test_result_unknown_task(self):
        proc = self.run_cli("result", "999999")
        self.assertEqual(proc.returncode, 5)
        self.assertIn("ERROR_TASK_ABSENT", proc.stderr)

    def test_zero_balance_exit_code(self):
        # AZcaptcha really answers zero balance with errorId 1 + ERROR_ZERO_BALANCE.
        STATE["fail_with"] = (1, "ERROR_ZERO_BALANCE")
        proc = self.run_cli("balance")
        self.assertEqual(proc.returncode, 4)

    def test_legacy_error_id_wins_when_code_unknown(self):
        STATE["fail_with"] = (10, "ERROR_ZERO_BALANCE_LEGACY")
        proc = self.run_cli("balance")
        self.assertEqual(proc.returncode, 4)

    def test_bad_parameters_exit_code(self):
        STATE["fail_with"] = (1, "ERROR_BAD_PARAMETERS")
        proc = self.run_cli("hcaptcha", "--website-url", "https://e.com", "--website-key", "k")
        self.assertEqual(proc.returncode, 6)

    def test_unsolvable_exit_code(self):
        STATE["fail_with"] = (1, "ERROR_CAPTCHA_UNSOLVABLE")
        proc = self.run_cli("hcaptcha", "--website-url", "https://e.com", "--website-key", "k", "--wait")
        self.assertEqual(proc.returncode, 9)

    def test_missing_key(self):
        proc = self.run_cli("balance", env_extra={"AZCAPTCHA_API_KEY": ""})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("No API key", proc.stderr)

    def test_callback_url_passthrough(self):
        proc = self.run_cli(
            "hcaptcha", "--website-url", "https://e.com", "--website-key", "k",
            "--callback-url", "https://cb.example/x",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        create_call = [c for c in STATE["calls"] if c["path"] == "createTask"][0]
        self.assertEqual(create_call["payload"]["callbackUrl"], "https://cb.example/x")

    # -- offline reference and config --------------------------------------------

    def test_classic_routes_get_to_res_php(self):
        proc = self.run_cli("classic", "--param", "action=get", "--param", "id=123")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("P1_classic_token", proc.stdout)
        self.assertEqual(STATE["calls"][-1]["path"], "res.php")

    def test_classic_routes_reportbad_to_res_php(self):
        proc = self.run_cli("classic", "--param", "action=reportbad", "--param", "id=123")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(STATE["calls"][-1]["path"], "res.php")

    def test_classic_submit_still_posts_to_in_php(self):
        proc = self.run_cli("classic", "--param", "method=hcaptcha", "--param", "sitekey=abc",
                            "--param", "pageurl=https://example.test")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(STATE["calls"][-1]["path"], "in.php")
        self.assertIn("123456789", proc.stdout)

    def test_offline_reference(self):
        proc = self.run_cli("task-types", "--search", "hcaptcha", "--compact")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        names = [t["type"] for t in payload["taskTypes"]]
        self.assertIn("HCaptchaTask", names)
        self.assertIn("HCaptchaTaskProxyless", names)

        proc = self.run_cli("errors", "--search", "PROXY", "--compact")
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["errors"][0]["errorId"], 22)

    def test_config_path_and_show(self):
        proc = self.run_cli("config", "path")
        self.assertEqual(proc.returncode, 0)
        proc = self.run_cli("config", "show", "--compact", env_extra={"AZCAPTCHA_API_KEY": ""})
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["apiKey"], "<not set>")


if __name__ == "__main__":
    unittest.main()
