"""模板自测：只操作临时目录；修改业务逻辑时同步替换这些预期。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path


class TaskTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="autojobs-template-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.output = self.folder / "output.txt"
        self.run_id = str(uuid.uuid4())

    def execute(self, parameters: dict[str, object]) -> tuple[int, dict[str, object]]:
        parameter_file, result_file = self.folder / "parameters.json", self.folder / "result.json"
        parameter_file.write_text(json.dumps(parameters, ensure_ascii=False), encoding="utf-8")
        # 每轮结果路径应为空，避免把上一轮成功误当成当前结果。
        result_file.unlink(missing_ok=True)
        # 自测只保留启动Python需要的本机变量，不将Codex令牌或宿主业务秘密交给脚本。
        # 这是最小测试环境；真实执行端的环境和进程树监督仍需远程试跑验证。
        allowed = {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "TEMP", "TMP",
                   "USERPROFILE", "APPDATA", "LOCALAPPDATA"}
        environment = {key: value for key, value in os.environ.items() if key.upper() in allowed}
        environment.update(
            PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONNOUSERSITE="1",
            AUTOJOBS_RUN_ID=self.run_id, AUTOJOBS_PARAMETERS_PATH=str(parameter_file),
            AUTOJOBS_RESULT_PATH=str(result_file), AUTOJOBS_CANCEL_PATH=str(self.folder / "cancel.flag"),
        )
        execution = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("main.py"))],
            cwd=Path(__file__).parent,
            env=environment,
            capture_output=True, timeout=10, check=False,
        )
        result = json.loads(result_file.read_text(encoding="utf-8"))
        self.assertEqual(result["run_id"], self.run_id)
        self.assertEqual(result["protocol_version"], "0.1")
        return execution.returncode, result

    def test_success_writes_actual_output(self) -> None:
        code, result = self.execute({"message": "本地测试", "output_file": str(self.output)})
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.output.read_text(encoding="utf-8"), "本地测试\n")

    def test_existing_output_is_preserved(self) -> None:
        self.output.write_text("原内容", encoding="utf-8")
        code, result = self.execute({"message": "新内容", "output_file": str(self.output)})
        self.assertNotEqual(code, 0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.output.read_text(encoding="utf-8"), "原内容")

    def test_missing_parameter_fails_without_output(self) -> None:
        code, result = self.execute({"output_file": str(self.output)})
        self.assertNotEqual(code, 0)
        self.assertEqual(result["status"], "failed")
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
