"""下载示例的 CLI 契约；仅隔离 HTTP 边界，不替换 CLI/编码/安全判断。"""

import importlib.util
import io
import json
import os
import ssl
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.client import BadStatusLine, IncompleteRead
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler

SOURCE = Path(__file__).resolve().parents[2] / "docs/user/api-client.py"
SPEC = importlib.util.spec_from_file_location("api_document_client", SOURCE)
client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(client)
TASK = "11111111-1111-4111-8111-111111111111"
REQUEST = "22222222-2222-4222-8222-222222222222"
RUN = "33333333-3333-4333-8333-333333333333"
ROOT = "https://example.invalid/prefix/api/open/v1/"
TOKEN = "private-test-token"


class Response:
    def __init__(self, status=202, value=None, raw=None):
        self.status = status
        self.raw = raw if raw is not None else json.dumps(value or {}).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, size):
        return self.raw[:size]


class Boundary:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def open(self, request, *, timeout):
        self.calls.append((request, timeout))
        value = next(self.responses)
        if isinstance(value, Exception):
            raise value
        return value


def snapshot(state="queued", result=None, **extra):
    return {"run_id": RUN, "request_id": REQUEST, "state": state,
            "finished": state in client.TERMINAL, "result": result, **extra}


class ApiDocumentClientTests(unittest.TestCase):
    def invoke(self, argv, responses=(), environment=None):
        boundary = Boundary(responses)
        output, errors = io.StringIO(), io.StringIO()
        env = {"AUTOJOBS_API_ROOT": ROOT, "AUTOJOBS_API_TOKEN": TOKEN}
        env.update(environment or {})
        with patch.dict(os.environ, env), patch.object(client, "build_opener", return_value=boundary) as build:
            with redirect_stdout(output), redirect_stderr(errors):
                try:
                    code = client.main(argv)
                except SystemExit as error:
                    code = error.code
        return code, output.getvalue(), errors.getvalue(), boundary.calls, build

    def submit(self, extra=(), responses=None, environment=None):
        return self.invoke(["submit", "--task-id", TASK, "--request-id", REQUEST, *extra],
                           responses if responses is not None else [Response(value=snapshot())], environment)

    def test_submit_accepted_is_not_success_and_omits_default_parameters(self):
        code, output, errors, calls, _ = self.submit()
        self.assertEqual((code, errors, len(calls)), (2, "", 1))
        request, timeout = calls[0]
        self.assertEqual(request.full_url, ROOT + f"tasks/{TASK}/runs")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(json.loads(request.data), {"request_id": REQUEST})
        self.assertEqual(request.get_header("Authorization"), "Bearer " + TOKEN)
        self.assertEqual(timeout, 15)
        self.assertIn(RUN, output)

    def test_parameter_file_keeps_complete_array_and_explicit_empty(self):
        values = [{"name": "input", "kind": "input_file", "value": "D:\\业务\\输入.xlsx"},
                  {"name": "count", "kind": "number", "value": 2},
                  {"name": "enabled", "kind": "boolean", "value": True}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "parameters.json"
            for parameters in (values, []):
                with self.subTest(parameters=parameters):
                    path.write_text(json.dumps(parameters), encoding="utf-8")
                    code, _, _, calls, _ = self.submit(["--parameters-file", str(path)])
                    self.assertEqual(code, 2)
                    self.assertEqual(json.loads(calls[0][0].data), {"request_id": REQUEST, "parameters": parameters})

    def test_invalid_parameters_rejected_before_network(self):
        invalid = ["null", "{}", "[1]", '[{"name":"x"}]',
                   '[{"name":"x","kind":"boolean","value":"true"}]',
                   '[{"name":"x","kind":"number","value":NaN}]',
                   '[{"name":"x","kind":"string","value":3}]',
                   '[{"name":"x","kind":"unknown","value":"v"}]',
                   json.dumps([{"name": "x", "kind": "string", "value": "v"}] * 2),
                   "[" * 2000, "x" * 32769]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "parameters.json"
            for raw in invalid:
                with self.subTest(raw=raw[:80]):
                    path.write_text(raw, encoding="utf-8")
                    code, _, _, calls, build = self.submit(["--parameters-file", str(path)], [])
                    self.assertEqual((code, calls), (2, []))
                    build.assert_not_called()

    def test_missing_parameter_file_is_safe(self):
        code, _, errors, calls, _ = self.submit(["--parameters-file", "missing-secret-path.json"], [])
        self.assertEqual((code, calls), (2, []))
        self.assertNotIn("missing-secret-path", errors)

    def test_misleading_roots_rejected_without_network_or_token_output(self):
        roots = ["http://example.invalid/api/open/v1/", "https://user:pass@example.invalid/api/open/v1/",
                 "https://example.invalid/api/open/v1/?", "https://example.invalid/api/open/v1/#",
                 "https://example.invalid/api/open/v1/?token=" + TOKEN,
                 "https://example.invalid\n/api/open/v1/", "https://example.invalid\\evil/api/open/v1/",
                 "https://example.invalid/%2e%2e/api/open/v1/", "https://example.invalid/../api/open/v1/",
                 "https://example.invalid//api/open/v1/", "https://example.invalid:bad/api/open/v1/",
                 "https://example.invalid:0/api/open/v1/", "https://example.invalid/api/open/v1", ""]
        for root in roots:
            with self.subTest(root=root):
                code, output, errors, calls, build = self.submit(environment={"AUTOJOBS_API_ROOT": root})
                self.assertEqual((code, calls), (2, []))
                self.assertNotIn(TOKEN, output + errors)
                build.assert_not_called()

    def test_invalid_token_rejected(self):
        for token in ("", "abc\r\nHeader: x", " a", "密钥"):
            with self.subTest(token=token):
                code, _, _, calls, _ = self.submit(environment={"AUTOJOBS_API_TOKEN": token})
                self.assertEqual((code, calls), (2, []))

    def test_uuid_and_wait_limit_rejected_before_network(self):
        for argv in (["submit", "--task-id", "bad", "--request-id", REQUEST],
                     ["result", "--run-id", RUN, "--wait-seconds", "301"],
                     ["result", "--run-id", RUN, "--wait-seconds", "-1"]):
            with self.subTest(argv=argv):
                code, _, _, calls, _ = self.invoke(argv)
                self.assertEqual((code, calls), (2, []))

    def test_https_context_verifies_certificates_and_disables_redirects(self):
        _, _, _, _, build = self.submit()
        redirect, https = build.call_args.args
        self.assertIsInstance(redirect, client.NoRedirect)
        self.assertIsInstance(https, HTTPSHandler)
        self.assertTrue(https._context.check_hostname)
        self.assertEqual(https._context.verify_mode, ssl.CERT_REQUIRED)
        opener = client.build_opener(redirect, https)
        self.assertEqual([type(handler) for handler in opener.handlers if isinstance(handler, HTTPRedirectHandler)],
                         [client.NoRedirect])

    def test_redirect_hook_refuses_all_redirects(self):
        from urllib.request import Request
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status=status), self.assertRaises(client.ClientError):
                client.NoRedirect().redirect_request(Request(ROOT), None, status, "", {}, "https://evil.invalid/" + TOKEN)

    def test_http_errors_do_not_leak_response_or_headers(self):
        for status in (301, 302, 401, 403, 404, 409, 413, 415, 422, 429, 500, 503):
            with self.subTest(status=status):
                error = HTTPError(ROOT + TOKEN, status, TOKEN, {"Authorization": TOKEN}, io.BytesIO(TOKEN.encode()))
                code, output, errors, calls, _ = self.submit(responses=[error])
                self.assertEqual((code, len(calls)), (2, 1))
                self.assertIn(str(status), errors)
                self.assertNotIn(TOKEN, output + errors)
                self.assertTrue(error.fp.closed)

    def test_network_timeout_tls_errors_are_unknown_and_not_retried(self):
        for error in (URLError(TOKEN), TimeoutError(TOKEN), ssl.SSLError(TOKEN), OSError(TOKEN),
                      BadStatusLine(TOKEN), IncompleteRead(TOKEN.encode())):
            with self.subTest(error=type(error)):
                code, output, errors, calls, _ = self.submit(responses=[error])
                self.assertEqual((code, len(calls)), (2, 1))
                self.assertNotIn(TOKEN, output + errors)

    def test_response_rejections(self):
        for response in (Response(raw=b"[]"), Response(raw=b"NaN"), Response(raw=b"not json"),
                         Response(raw=b"\xff"), Response(raw=b"x" * (client.MAX_RESPONSE_BYTES + 1)),
                         Response(status=204), Response(raw=b"{" + b'"nested":' + b"[" * 2000)):
            with self.subTest(response=response.raw[:20]):
                code, _, _, calls, _ = self.submit(responses=[response])
                self.assertEqual((code, len(calls)), (2, 1))

    def test_result_success_requires_both_success_conditions(self):
        cases = [("succeeded", {"status": "success"}, 200, True, 0),
                 ("succeeded", {"status": "failed"}, 200, True, 1),
                 ("succeeded", None, 200, True, 1),
                 ("failed", {"status": "success"}, 200, True, 1),
                 ("succeeded", {"status": "success"}, 202, True, 2),
                 ("succeeded", {"status": "success"}, 200, False, 2),
                 ("reconciling", None, 202, False, 2)]
        for state, envelope, status, finished, expected in cases:
            with self.subTest(state=state, envelope=envelope, status=status, finished=finished):
                code, _, _, calls, _ = self.invoke(["result", "--run-id", RUN], [
                    Response(status, snapshot(state, envelope, finished=finished))])
                self.assertEqual(code, expected)
                self.assertEqual(calls[0][0].full_url, ROOT + f"runs/{RUN}/result")
                self.assertEqual(calls[0][0].get_method(), "GET")
                self.assertIsNone(calls[0][0].data)

    def test_all_failure_terminals(self):
        for state in client.TERMINAL - {"succeeded"}:
            with self.subTest(state=state):
                code, *_ = self.invoke(["result", "--run-id", RUN], [Response(200, snapshot(state))])
                self.assertEqual(code, 1)

    def test_submission_never_calls_202_business_success(self):
        code, *_ = self.submit(responses=[Response(202, snapshot("succeeded", {"status": "success"}))])
        self.assertEqual(code, 2)

    def test_wait_queries_constructed_url_and_returns_business_success(self):
        responses = [Response(202, snapshot(result_url="https://evil.invalid/" + TOKEN)),
                     Response(200, snapshot("succeeded", {"status": "success", "result": {"count": 3}}))]
        code, output, _, calls, _ = self.submit(["--wait-seconds", "10"], responses)
        self.assertEqual(code, 0)
        self.assertEqual([request.get_method() for request, _ in calls], ["POST", "GET"])
        self.assertEqual(calls[1][0].full_url, ROOT + f"runs/{RUN}/result")
        self.assertNotIn("evil.invalid", output)

    def test_wait_deadline_is_bounded_and_can_resume(self):
        with patch.object(client.time, "monotonic", side_effect=[0, 0, 0, 1, 1]), patch.object(client.time, "sleep") as sleep:
            code, _, _, calls, _ = self.invoke(["result", "--run-id", RUN, "--wait-seconds", "1"],
                                              [Response(value=snapshot()), Response(value=snapshot())])
        self.assertEqual((code, len(calls)), (2, 2))
        self.assertEqual(calls[1][1], 1)
        sleep.assert_called_once_with(0)
        code, *_ = self.invoke(["result", "--run-id", RUN], [Response(200, snapshot("failed"))])
        self.assertEqual(code, 1)

    def test_wait_missing_run_id_does_not_issue_get(self):
        code, _, _, calls, _ = self.submit(["--wait-seconds", "10"], [Response(value={"run_id": None})])
        self.assertEqual((code, len(calls)), (2, 1))

    def test_failed_wait_does_not_submit_again(self):
        code, _, _, calls, _ = self.submit(["--wait-seconds", "10"], [
            Response(value=snapshot()), Response(200, snapshot("timed_out"))])
        self.assertEqual(code, 1)
        self.assertEqual([request.get_method() for request, _ in calls], ["POST", "GET"])

    def test_unknown_state_shape_cannot_crash_or_report_success(self):
        code, *_ = self.invoke(["result", "--run-id", RUN], [Response(200, {
            "run_id": RUN, "state": [], "finished": True, "result": {"status": "success"}})])
        self.assertEqual(code, 2)

    def test_output_redacts_nested_secrets_and_preserves_counts(self):
        envelope = {"status": "success", "result": {"count": 3, "token": "OTHER_SECRET",
                    "nested": [{"password": "PASSWORD", "value": TOKEN, "text": "Bearer SECRET_STRING"}]}}
        code, output, errors, _, _ = self.invoke(["result", "--run-id", RUN],
                                                [Response(200, snapshot("succeeded", envelope))])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["result"]["result"]["count"], 3)
        for secret in (TOKEN, "OTHER_SECRET", "PASSWORD", "SECRET_STRING"):
            self.assertNotIn(secret, output + errors)

    def test_one_mib_script_result_with_outer_metadata_is_accepted(self):
        envelope = {"status": "success", "result": "x" * (1024 * 1024 - 40)}
        data = snapshot("succeeded", envelope, message="outer metadata" * 100)
        self.assertGreater(len(json.dumps(data).encode()), 1024 * 1024)
        code, output, errors, _, _ = self.invoke(["result", "--run-id", RUN], [Response(200, data)])
        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output)["result"], envelope)

    def test_response_over_two_mib_is_rejected(self):
        self.assertEqual(client.MAX_RESPONSE_BYTES, 2 * 1024 * 1024)
        code, output, errors, _, _ = self.invoke(["result", "--run-id", RUN], [
            Response(200, raw=b"x" * (2 * 1024 * 1024 + 1))])
        self.assertEqual((code, output), (2, ""))
        self.assertIn("大小", errors)

    def test_timeout_diagnostics_survive_null_result_and_redact_secrets(self):
        code, output, errors, _, _ = self.invoke(["result", "--run-id", RUN], [Response(200, snapshot(
            "timed_out", error_code="RUN_TIMED_OUT", message="limit reached; token=" + TOKEN + " password=hidden-value"))])
        self.assertEqual((code, errors), (1, ""))
        result = json.loads(output)
        self.assertIsNone(result["result"])
        self.assertEqual(result["error_code"], "RUN_TIMED_OUT")
        self.assertIn("limit reached", result["message"])
        self.assertNotIn(TOKEN, output)
        self.assertNotIn("hidden-value", output)


if __name__ == "__main__":
    unittest.main()
