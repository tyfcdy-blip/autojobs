"""Skill 分发、显式任务包与远程 MCP 二进制传输边界；无生产请求。"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import uuid
import zipfile
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
from autojobs_protocol.artifacts import validate_package

ROOT = Path(__file__).resolve().parents[2]
HELPERS = ROOT / "skills/autojobs-automation/scripts"


def module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


build_task = module("build_task", HELPERS / "build_task.py")
sys.modules["build_task"] = build_task
upload_task = module("skill_upload_task", HELPERS / "upload_task.py")
init_task = module("skill_init_task", HELPERS / "init_task.py")
bundle = module("build_mcp_bundle", ROOT / "scripts/build_mcp_bundle.py")


def source(tmp_path: Path) -> Path:
    target = tmp_path / "source"
    shutil.copytree(ROOT / "skills/autojobs-automation/assets/task-template", target)
    return target


def test_task_package_uses_real_sdk_and_shared_validator(tmp_path: Path) -> None:
    folder = source(tmp_path)
    (folder / "business-secret.txt").write_text("must not be included")
    result = build_task.build(folder, ["main.py"], tmp_path / "task.zip")
    payload = Path(result["file"]).read_bytes()
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()
    assert validate_package(payload).entrypoint == "main.py"
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert sorted(archive.namelist()) == ["autojobs.json", "main.py", "script_sdk.py"]
        assert archive.read("script_sdk.py") == (
            ROOT / "apps/agent/src/autojobs_agent/script_sdk.py").read_bytes()
    second = build_task.build(folder, ["main.py"], tmp_path / "second.zip")
    assert second["sha256"] == result["sha256"]
    with pytest.raises(ValueError):
        build_task.build(folder, ["main.py"], tmp_path / "task.zip")
    assert Path(result["file"]).read_bytes() == payload


@pytest.mark.parametrize("name", ["../outside.py", "/outside.py", "C:/outside.py",
                                  "folder\\outside.py", "CON.py", ".env", "private.key",
                                  "credentials.json", "script_sdk.py", "autojobs.json"])
def test_task_package_refuses_untrusted_paths(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError):
        build_task.build(source(tmp_path), [name], tmp_path / "task.zip")
    assert not (tmp_path / "task.zip").exists()


def test_task_package_refuses_links_and_size(tmp_path: Path, monkeypatch: Any) -> None:
    folder = source(tmp_path)
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == folder / "main.py"
                        or original(path))
    with pytest.raises(ValueError):
        build_task.build(folder, ["main.py"], tmp_path / "task.zip")
    monkeypatch.setattr(Path, "is_symlink", original)
    huge = folder / "large.txt"
    with huge.open("wb") as stream:
        stream.truncate(build_task.MAX_BYTES + 1)
    with pytest.raises(ValueError):
        build_task.build(folder, ["main.py", "large.txt"], tmp_path / "task.zip")


def test_bundle_contains_only_public_allowlist_and_valid_hashes(tmp_path: Path) -> None:
    result = bundle.build(tmp_path / "delivery")
    archive_path = Path(result["archive"])
    assert result["sha256"] == hashlib.sha256(archive_path.read_bytes()).hexdigest()
    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        assert all(name.startswith("autojobs-automation/") for name in names)
        manifest = json.loads(archive.read("autojobs-automation/bundle-manifest.json"))
        assert len(manifest["files"]) + 1 == len(names)
        for name, expected in manifest["files"].items():
            payload = archive.read("autojobs-automation/" + name)
            assert hashlib.sha256(payload).hexdigest() == expected["sha256"]
            assert len(payload) == expected["size_bytes"]
        archive.extractall(tmp_path / "unpacked")
    copied_skill = tmp_path / "unpacked/autojobs-automation"
    command = [sys.executable, str(copied_skill / "scripts/build_task.py"),
               "--source", str(copied_skill / "assets/task-template"), "--file", "main.py",
               "--output", str(tmp_path / "distributed.zip")]
    completed = subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8",
                               timeout=15)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    validate_package((tmp_path / "distributed.zip").read_bytes())
    with pytest.raises(ValueError):
        bundle.build(tmp_path / "delivery")
    checksum = next((tmp_path / "delivery").glob("*.txt")).read_bytes()
    assert b"\r" not in checksum and not checksum.startswith(b"\xef\xbb\xbf")


def test_distributed_skill_initializes_and_tests_without_repository(tmp_path: Path) -> None:
    result = bundle.build(tmp_path / "delivery")
    project = tmp_path / "new-project"
    skill_parent = project / ".agents/skills"
    skill_parent.mkdir(parents=True)
    with zipfile.ZipFile(result["archive"]) as archive:
        archive.extractall(skill_parent)
    skill = skill_parent / "autojobs-automation"
    for document in skill.rglob("*.md"):
        for link in re.findall(r"\[[^\]\n]+\]\(([^)\n]+)\)", document.read_text(encoding="utf-8")):
            if link.startswith(("https://", "http://", "#")):
                continue
            linked = (document.parent / link.split("#", 1)[0]).resolve()
            assert linked.is_relative_to(skill.resolve()) and linked.is_file(), (document, link)
    job = project / "sample-job"
    initialized = subprocess.run(
        [sys.executable, str(skill / "scripts/init_task.py"), "--output", str(job)],
        cwd=project, capture_output=True, text=True, encoding="utf-8", timeout=15, check=False,
    )
    assert initialized.returncode == 0, initialized.stdout + initialized.stderr
    assert (job / "script_sdk.py").read_bytes() == (
        ROOT / "apps/agent/src/autojobs_agent/script_sdk.py").read_bytes()
    tested = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(job), "-p", "test_*.py", "-v"],
        cwd=project, capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
    )
    assert tested.returncode == 0, tested.stdout + tested.stderr
    assert "Ran 3 tests" in tested.stderr
    packed = subprocess.run(
        [sys.executable, str(skill / "scripts/build_task.py"), "--source", str(job),
         "--file", "main.py", "--output", str(project / "job.zip")],
        cwd=project, capture_output=True, text=True, encoding="utf-8", timeout=15, check=False,
    )
    assert packed.returncode == 0, packed.stdout + packed.stderr
    validate_package((project / "job.zip").read_bytes())
    with zipfile.ZipFile(project / "job.zip") as archive:
        assert set(archive.namelist()) == {"autojobs.json", "main.py", "script_sdk.py"}


def test_initializer_preserves_existing_directory(tmp_path: Path) -> None:
    destination = tmp_path / "existing"
    destination.mkdir()
    retained = destination / "main.py"
    retained.write_bytes(b"existing business script")
    with pytest.raises(ValueError):
        init_task.initialize(destination)
    assert list(destination.iterdir()) == [retained]
    assert retained.read_bytes() == b"existing business script"


def test_initializer_missing_sdk_fails_before_directory_creation(
    tmp_path: Path, monkeypatch: Any,
) -> None:
    monkeypatch.setattr(init_task, "sdk_path", lambda: tmp_path / "missing_sdk.py")
    destination = tmp_path / "job"
    with pytest.raises(ValueError):
        init_task.initialize(destination)
    assert not destination.exists()


def test_initializer_rejects_links_and_missing_parent(tmp_path: Path, monkeypatch: Any) -> None:
    with pytest.raises(ValueError):
        init_task.initialize(tmp_path / "absent-parent/job")
    destination = tmp_path / "linked"
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == destination or original(path))
    with pytest.raises(ValueError):
        init_task.initialize(destination)
    assert not destination.exists()


def test_template_test_environment_does_not_inherit_secrets_or_cancel_flag(
    tmp_path: Path, monkeypatch: Any,
) -> None:
    folder = tmp_path / "job"
    init_task.initialize(folder)
    (folder / "main.py").write_text(
        'import os\nfrom script_sdk import write_result, cancellation_requested\n'
        'write_result("success", "environment checked", {'
        '"secret_present": any(k in os.environ for k in '
        '("AUTOJOBS_MCP_TOKEN", "SYNTHETIC_API_KEY", "PYTHONPATH")),'
        '"cancelled": cancellation_requested(),'
        '"utf8": os.environ.get("PYTHONUTF8"),'
        '"no_usersite": os.environ.get("PYTHONNOUSERSITE")})\n', encoding="utf-8",
    )
    old_cancel = tmp_path / "old-cancel.flag"
    old_cancel.touch()
    for key in ("AUTOJOBS_MCP_TOKEN", "SYNTHETIC_API_KEY", "PYTHONPATH"):
        monkeypatch.setenv(key, "synthetic-value-must-not-inherit")
    monkeypatch.setenv("AUTOJOBS_CANCEL_PATH", str(old_cancel))
    suite = module("isolated_template_test", folder / "test_task.py")
    case = suite.TaskTests("test_success_writes_actual_output")
    case.setUp()
    try:
        code, result = case.execute({})
        assert code == 0
        assert result["result"] == {"secret_present": False, "cancelled": False,
                                    "utf8": "1", "no_usersite": "1"}
    finally:
        case.doCleanups()


def test_template_writes_parameters_and_real_outcome(tmp_path: Path) -> None:
    folder = source(tmp_path)
    shutil.copy2(ROOT / "apps/agent/src/autojobs_agent/script_sdk.py", folder / "script_sdk.py")
    result = tmp_path / "result.json"
    output = tmp_path / "output.txt"
    parameters = tmp_path / "parameters.json"
    parameters.write_text(json.dumps({"message": "example", "output_file": str(output)}))
    environment = {**os.environ, "AUTOJOBS_RUN_ID": str(uuid.uuid4()),
                   "AUTOJOBS_RESULT_PATH": str(result), "AUTOJOBS_PARAMETERS_PATH": str(parameters)}
    completed = subprocess.run([sys.executable, str(folder / "main.py")], check=False, env=environment,
                               capture_output=True, timeout=15)
    assert completed.returncode == 0
    assert output.read_text(encoding="utf-8") == "example\n"
    assert json.loads(result.read_text(encoding="utf-8"))["status"] == "success"
    repeated = subprocess.run([sys.executable, str(folder / "main.py")], check=False, env=environment,
                              capture_output=True, timeout=15)
    assert repeated.returncode == 1
    assert json.loads(result.read_text(encoding="utf-8"))["status"] == "failed"
    assert output.read_text(encoding="utf-8") == "example\n"


class Reply(io.BytesIO):
    def __init__(self, payload: bytes, status: int = 200, content_type: str = "application/json",
                 session: str | None = None) -> None:
        super().__init__(payload)
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        if session:
            self.headers["Mcp-Session-Id"] = session


class FakeMCP:
    def __init__(self, failure: str | None = None) -> None:
        self.calls: list[Any] = []
        self.failure = failure

    def open(self, request: Any, timeout: float) -> Reply:
        self.calls.append(request)
        message = json.loads(request.data)
        if message["method"] == "initialize":
            return Reply(json.dumps({"jsonrpc": "2.0", "id": 1,
                                     "result": {"protocolVersion": "2025-06-18"}}).encode(),
                         session="test-session")
        if message["method"] == "notifications/initialized":
            return Reply(b"", status=202)
        assert message["method"] == "tools/call"
        if self.failure == "timeout":
            raise TimeoutError("must-not-leak-secret")
        if self.failure == "forbidden":
            raise urllib.error.HTTPError(request.full_url, 403, "secret", Message(), io.BytesIO())
        arguments = message["params"]["arguments"]
        payload_bytes = base64.b64decode(arguments["content_base64"])
        result = {"isError": self.failure == "tool", "structuredContent": {
            "id": str(uuid.uuid4()), "task_id": arguments["task_id"],
            "filename": arguments["filename"], "secret": "hidden",
            "size_bytes": len(payload_bytes), "sha256": hashlib.sha256(payload_bytes).hexdigest()}}
        payload = json.dumps({"jsonrpc": "2.0", "id": 2, "result": result}).encode()
        if self.failure == "sse":
            return Reply(b"event: message\ndata: " + payload + b"\n\n",
                         content_type="text/event-stream")
        return Reply(payload)


@pytest.mark.parametrize("mode", [None, "sse"])
def test_upload_uses_real_mcp_framing_without_token_output(tmp_path: Path, mode: str | None) -> None:
    path = tmp_path / "main.py"
    path.write_bytes(b"print('safe')\n")
    fake = FakeMCP(mode)
    task_id = str(uuid.uuid4())
    result = upload_task.upload("https://automation.example/autojobs/api/mcp/", task_id,
                              path, "test-token", opener=fake)
    assert len(fake.calls) == 3
    assert all(call.full_url == "https://automation.example/autojobs/api/mcp/" for call in fake.calls)
    assert fake.calls[-1].get_header("Authorization") == "Bearer test-token"
    assert fake.calls[-1].get_header("Mcp-session-id") == "test-session"
    message = json.loads(fake.calls[-1].data)
    assert message["params"]["name"] == "autojobs_upload_version"
    arguments = message["params"]["arguments"]
    assert arguments["task_id"] == task_id
    assert base64.b64decode(arguments["content_base64"]) == path.read_bytes()
    assert "test-token" not in json.dumps(result) and "hidden" not in json.dumps(result)


@pytest.mark.parametrize("mode,code", [("timeout", "UNKNOWN_OUTCOME"),
                                      ("forbidden", "AUTH_REQUIRED"), ("tool", "TOOL_ERROR")])
def test_upload_does_not_retry_writes(tmp_path: Path, mode: str, code: str) -> None:
    path = tmp_path / "main.py"
    path.write_bytes(b"print('safe')")
    fake = FakeMCP(mode)
    with pytest.raises(upload_task.UploadError) as caught:
        upload_task.upload("https://automation.example/api/mcp/", str(uuid.uuid4()), path,
                           "test-token", opener=fake)
    assert caught.value.code == code
    assert len(fake.calls) == 3
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("url", ["http://example.test/api/mcp/", "https://user:secret@example.test/api/mcp/",
                                 "https://example.test/api/mcp/?token=secret", "https://example.test/a/../mcp/",
                                 "https://example.test/api/mcp", "https://example.test/api/mcp/#secret"])
def test_upload_refuses_unsafe_endpoint(url: str) -> None:
    with pytest.raises(ValueError):
        upload_task.validate_url(url)


def test_upload_rejects_bad_mcp_responses() -> None:
    with pytest.raises(upload_task.UploadError):
        upload_task.parse_response(b'{"jsonrpc":"2.0","id":9,"result":{}}', "application/json", 1)
    with pytest.raises(upload_task.UploadError):
        upload_task.parse_response(b"not-json-with-secret", "application/json", 1)
    assert upload_task.NoRedirect().redirect_request(None, None, 302, "", {}, "https://other/") is None


@pytest.mark.parametrize("reason", ["empty", "large", "token", "uuid"])
def test_upload_validation_precedes_network(tmp_path: Path, reason: str) -> None:
    path = tmp_path / "main.py"
    path.write_bytes(b"x" if reason != "empty" else b"")
    if reason == "large":
        with path.open("wb") as stream:
            stream.truncate(build_task.MAX_BYTES + 1)
    fake = FakeMCP()
    with pytest.raises(ValueError):
        upload_task.upload("https://automation.example/api/mcp/",
                           "invalid" if reason == "uuid" else str(uuid.uuid4()), path,
                           "" if reason == "token" else "test-token", opener=fake)
    assert fake.calls == []


def test_uploaded_zip_digest_is_verified(tmp_path: Path) -> None:
    task_zip = tmp_path / "task.zip"
    build_task.build(source(tmp_path), ["main.py"], task_zip)
    result = upload_task.upload("https://automation.example/api/mcp/", str(uuid.uuid4()),
                              task_zip, "test-token", opener=FakeMCP())
    assert result["version"]["sha256"] == result["local_sha256"]


def test_upload_rejects_filename_over_backend_limit_before_read(tmp_path: Path) -> None:
    fake = FakeMCP()
    with pytest.raises(ValueError):
        upload_task.upload("https://automation.example/api/mcp/", str(uuid.uuid4()),
                           tmp_path / ("a" * 198 + ".py"), "test-token", opener=fake)
    assert fake.calls == []
