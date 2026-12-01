"""真实旧版→1.1原地升级验收，复用安装夹具，不访问生产或本地验收库。

UP-01：旧账号/设备token、脚本包、每日计划/参数/环境、加签机器人保留。
UP-02：现场Compose扩展和有效环境保留；Nginx与其他项目数据库不变。
UP-03：活动轮次阻断；冻结窗口外部命令失败后恢复旧程序；重复升级幂等。
UP-04：真实pg_dump恢复到隔离新库后逐表及sequence对照；宿主Python3.6。
UP-05：--normal-upgrade覆盖首次apply连续成功路径，复用全部兼容与恢复断言。
所有素材为UUID夹具合成数据。机器人禁用，不调用测试发送或真实外部接口。
"""

from __future__ import annotations

import argparse
import io
import json
import secrets
import ssl
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import ZIP_STORED, ZipFile

import httpx
from verify_server_installer import command, verify

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ("autojobs-api", "autojobs-control")


class UpgradeFixture:
    def __init__(
        self, context: dict[str, Any], candidate: Path, *, normal_upgrade: bool = False
    ) -> None:
        self.context, self.candidate = context, candidate
        self.runner, self.mount = context["runner"], context["mount"]
        self.old = self.mount + "/release"
        self.new = self.mount + "/upgrade"
        self.compose = context["compose"]
        self.evidence = context["evidence"]
        self.report: dict[str, object] = {}
        self.number = 0
        self.diagnostics_enabled = False
        self.normal_upgrade = normal_upgrade

    def host(
        self, arguments: list[str], *, stdin: str | None = None, timeout: int = 180
    ) -> str:
        return command(
            ["docker", "exec", "-i", self.runner, *arguments],
            stdin=stdin,
            timeout=timeout,
        )

    def python(self, source: str) -> str:
        return self.host(["python", "-"], stdin=source)

    def compose_run(
        self, source: str, *, extra: list[str] | None = None
    ) -> dict[str, Any]:
        output = self.host(
            [
                *self.compose,
                *(extra or []),
                "run",
                "--rm",
                "-T",
                "--no-deps",
                "autojobs-api",
                "python",
                "-",
            ],
            stdin=source,
        )
        return json.loads(output)

    def invoke(self, action: str, *, expected_success: bool) -> dict[str, Any]:
        self.number += 1
        if self.diagnostics_enabled:
            self.python(
                "from pathlib import Path\n"
                f"p=Path({self.mount + '/upgrade-exceptions.jsonl'!r})\n"
                "if p.exists(): p.unlink()\n"
            )
        result = subprocess.run(
            [
                "docker",
                "exec",
                self.runner,
                "bash",
                self.new + "/upgrade.sh",
                action,
                "--installed-dir",
                self.old,
                "--bundle-dir",
                self.new,
            ],
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=600,
            check=False,
        )
        self.record(result, action)
        if self.diagnostics_enabled and result.returncode:
            self.failure_diagnostic(action)
        if action == "check" and result.returncode:
            self.check_diagnostic()
        assert (result.returncode == 0) == expected_success, (
            f"upgrade {action}退出码不符合预期；见第{self.number}次脱敏记录"
        )
        return {
            "code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }

    def failure_diagnostic(self, action: str) -> None:
        report = json.loads(
            self.python(
                "import json\nfrom pathlib import Path\n"
                f"root=Path({self.mount!r})\n"
                f"p=Path({self.old + '/.autojobs-upgrade/current.json'!r})\n"
                "state=json.loads(p.read_text()) if p.exists() else {}\n"
                "trace=root/'upgrade-exceptions.jsonl'\n"
                "print(json.dumps({'phase':state.get('phase'),'has_frozen':bool(state.get('frozen')),"
                "'has_guards':bool(state.get('guards')),"
                "'candidate_fault_consumed':not (root/'upgrade-fault-once').exists(),"
                "'heartbeat_fault_consumed':not (root/'upgrade-heartbeat-fault.json').exists(),"
                "'exceptions':[json.loads(line) for line in trace.read_text().splitlines()] if trace.exists() else []}))\n"
            )
        )
        (
            self.evidence / f"upgrade-{self.number:02d}-{action}-diagnostic.json"
        ).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    def check_diagnostic(self) -> None:
        # 只重跑只读check；异常仅留类型与位置，不输出异常文本、源码行或locals。
        source = (
            "import contextlib,io,json,sys,traceback\nfrom pathlib import Path\n"
            f"sys.path.insert(0,{self.new!r})\n"
            "import upgrade_server\n"
            f"sys.argv=['upgrade_server.py','check','--installed-dir',{self.old!r},'--bundle-dir',{self.new!r}]\n"
            "try:\n"
            " with contextlib.redirect_stdout(io.StringIO()): upgrade_server.main()\n"
            " record={'exception':None,'frames':[]}\n"
            "except Exception as failure:\n"
            " record={'exception':type(failure).__name__,'frames':["
            "{'file':Path(frame.filename).name,'function':frame.name,'line':frame.lineno} "
            "for frame in traceback.extract_tb(failure.__traceback__)]}\n"
            "print(json.dumps(record))\n"
        )
        record = json.loads(self.python(source))
        (self.evidence / f"upgrade-{self.number:02d}-check-diagnostic.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def record(self, result: subprocess.CompletedProcess, action: str) -> bool:
        # 升级器应自行脱敏；再屏蔽夹具密码，避免未来异常边界回归泄露。
        payload = {
            "exit_code": result.returncode,
            "stdout": result.stdout.replace(self.context["password"], "[redacted]"),
            "stderr": result.stderr.replace(self.context["password"], "[redacted]"),
        }
        (self.evidence / f"upgrade-{self.number:02d}-{action}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return True

    def container(self, service: str) -> str:
        return command(
            [
                "docker",
                "ps",
                "-q",
                "--filter",
                "label=com.docker.compose.project=" + self.context["project"],
                "--filter",
                "label=com.docker.compose.service=" + service,
            ]
        )

    def inspect_services(self) -> dict[str, dict[str, Any]]:
        records = {}
        for service in SERVICES:
            identifier = self.container(service)
            assert identifier, service + "未运行"
            record = json.loads(command(["docker", "inspect", identifier]))[0]
            environment = record["Config"]["Env"]
            assert len({entry.partition("=")[0] for entry in environment}) == len(
                environment
            ), "环境变量名重复，不能把顺序变化视为等价"
            records[service] = {
                "image": record["Image"],
                # Docker可能重新排列唯一变量；逐项保留完整名字和值，只统一枚举顺序。
                "environment": sorted(environment),
                "memory": record["HostConfig"]["Memory"],
                "fixture_label": record["Config"]["Labels"].get("fixture.preserve"),
            }
        return records

    def original_hashes(self) -> dict[str, str]:
        return json.loads(
            self.python(
                "import hashlib,json\nfrom pathlib import Path\n"
                f"r=Path({self.old!r});s=json.loads((r/'.autojobs-install/state.json').read_text())\n"
                "paths=[r/'.env.shared',r/'compose.shared.yml',r/'manifest.json',r/'.autojobs-install/state.json',"
                "Path(s['nginx']['site']),Path(s['nginx']['snippet'])]\n"
                "print(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}))\n"
            )
        )

    def frontend_index_hash(self) -> str:
        return self.python(
            "import json,hashlib\nfrom pathlib import Path\n"
            f"r=Path({self.old!r});s=json.loads((r/'.autojobs-install/state.json').read_text())\n"
            f"p=Path({self.mount!r})/'html/autojobs/releases'/s['installation_id']/'index.html'\n"
            "print(hashlib.sha256(p.read_bytes()).hexdigest())\n"
        ).strip()

    def application_acl(self) -> str:
        return command(
            [*self.context["sql"][:-1], "autojobs"],
            stdin=(
                "SELECT json_build_object('owner',pg_get_userbyid(relowner),"
                "'acl',relacl) FROM pg_class WHERE oid='public.tasks'::regclass;"
            ),
        )

    def seed_application_acl(self) -> None:
        reader = "upgrade_reader_" + self.context["marker"]
        command(
            [*self.context["sql"][:-1], "autojobs"],
            stdin=f'CREATE ROLE "{reader}" NOLOGIN; GRANT SELECT ON public.tasks TO "{reader}";',
        )
        assert reader in self.application_acl()

    @staticmethod
    def wait_http(client: httpx.Client, expected: int) -> None:
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            try:
                if client.get("/autojobs/api/auth/session").status_code == expected:
                    return
            except httpx.HTTPError:
                # 容器重建后等待Docker DNS缓存更新；有界等待不忽略最终失败。
                pass
            time.sleep(0.25)
        raise AssertionError("本夹具API入口未恢复")

    def customize_compose(self) -> None:
        self.host([*self.compose, "stop", *SERVICES])
        self.python(
            "from pathlib import Path\n"
            f"p=Path({self.old + '/compose.shared.yml'!r});s=p.read_text()\n"
            "needle='  init: true\\n'\nassert s.count(needle)==1\n"
            "s=s.replace(needle, '  mem_limit: 192m\\n  labels:\\n    fixture.preserve: kept\\n'+needle)\n"
            "needle='  init: true\\n'\n"
            "lines=s.splitlines(True)\n"
            "for i,line in enumerate(lines):\n"
            "    if '    AUTOJOBS_NOTIFICATION_KEY:' in line:\n"
            "        lines[i+1:i+1]=['    AUTOJOBS_HEARTBEAT_INTERVAL_SECONDS: \"17\"\\n',"
            "'    AUTOJOBS_SESSION_SECONDS: \"12345\"\\n',"
            "'    AUTOJOBS_FIXTURE_EXTENSION: keep-unknown\\n',"
            "'    FIXTURE_EXTERNAL_SETTING: keep-external\\n']\n"
            "        break\n"
            "else: raise RuntimeError('fixture compose changed')\n"
            "p.write_text(''.join(lines))\n"
        )
        self.host([*self.compose, "up", "-d", "--no-deps", *SERVICES])
        self.host([*self.compose, "stop", "autojobs-control"])

    def application_seed(self, client: httpx.Client) -> dict[str, Any]:
        def api(method: str, path: str, **kwargs: Any) -> Any:
            response = client.request(method, "/autojobs/api" + path, **kwargs)
            assert response.is_success, f"夹具API {path} HTTP{response.status_code}"
            return response.json()

        session = api(
            "POST",
            "/auth/login",
            json={"username": "admin_one", "password": self.context["password"]},
        )
        client.headers["X-CSRF-Token"] = session["csrf_token"]
        pair = api("POST", "/devices/pairing-codes", json={"name": "升级前已配对电脑"})
        machine = {
            "hostname": "UPGRADE-FIXTURE",
            "os_version": "Windows 10 fixture",
            "python_version": "3.12.5",
            "agent_version": "0.4.0",
        }
        registered = api(
            "POST",
            "/agent/register",
            json={"pairing_code": pair["code"], "machine": machine},
        )
        tasks = []
        for index in range(2):
            times = [
                (datetime.now(UTC) + timedelta(hours=14 + offset + index)).strftime(
                    "%H:%M"
                )
                for offset in (0, 2)
            ]
            configuration = {
                "name": f"升级保留任务{index}",
                "device_id": registered["device_id"],
                "python": "C:\\Python312\\python.exe",
                "queue_timeout_seconds": 1234,
                "timeout_seconds": 6789,
                "stop_grace_seconds": 7,
                "notify_success": bool(index),
                "schedule_times": times,
                "schedule_enabled": False,
                "parameters": [
                    {
                        "name": "input",
                        "kind": "input_file",
                        "value": "D:\\业务文件\\原表.csv",
                    },
                    {"name": "count", "kind": "number", "value": 17},
                    {"name": "switch", "kind": "boolean", "value": True},
                ],
            }
            task = api("POST", "/tasks", json=configuration)
            api(
                "POST",
                f"/tasks/{task['id']}/versions?filename=fixture-{index}.py",
                content=f'print("synthetic package {index}, never executed")\n'.encode(),
                headers={"Content-Type": "application/octet-stream"},
            )
            configuration["schedule_enabled"] = True
            tasks.append(api("PUT", f"/tasks/{task['id']}", json=configuration))
        package_bytes = 0
        for number in range(6):
            with io.BytesIO() as stream:
                with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
                    archive.writestr(
                        "autojobs.json",
                        json.dumps(
                            {
                                "protocol_version": "0.1",
                                "entrypoint": "main.py",
                                "requirements": [],
                                "required_files": ["payload.bin"],
                            }
                        ),
                    )
                    archive.writestr(
                        "main.py",
                        f'print("synthetic history {number}, never executed")\n',
                    )
                    archive.writestr(
                        "payload.bin", secrets.token_bytes(6 * 1024 * 1024)
                    )
                payload = stream.getvalue()
            version = api(
                "POST",
                f"/tasks/{tasks[0]['id']}/versions?filename=large-{number}.zip",
                content=payload,
                headers={"Content-Type": "application/zip"},
            )
            assert version["size_bytes"] == len(payload)
            package_bytes += len(payload)
        self.report["large_history_package_count"] = 6
        self.report["large_history_package_bytes"] = package_bytes
        self.report["service_memory_limit_bytes"] = 192 * 1024 * 1024
        channel = api(
            "POST",
            "/notifications/channels",
            json={
                "name": "禁用的合成加签机器人",
                "webhook": "https://oapi.dingtalk.com/robot/send?access_token="
                + "fixture" * 8,
                "secret": "SEC" + "a" * 64,
                "enabled": False,
            },
        )
        self.compose_run("""
import json
from sqlalchemy import select
from autojobs.settings import Settings
from autojobs.persistence.database import Database
from autojobs.persistence.operations import Task
db=Database(Settings())
with db.sessions() as session:
    for task in session.scalars(select(Task)):
        task.configuration={**task.configuration,'fixture_unknown_metadata':{'keep':[1,True,'中文']}}
        task.environment={'prepared_python':r'C:\\TaskEnvironments\\existing\\Scripts\\python.exe','state':'succeeded','fixture_custom':'preserve'}
    session.commit()
db.close()
print(json.dumps({'seeded':True}))
""")
        tasks = [api("GET", f"/tasks/{task['id']}") for task in tasks]
        return {
            "device": registered,
            "machine": machine,
            "tasks": tasks,
            "channel": channel,
        }

    def install_fault_shim(self) -> None:
        candidate_tag = json.loads(
            (self.candidate / "manifest.json").read_text(encoding="utf-8")
        )["image"]["tag"]
        heartbeat = (
            "import json,sys,time,urllib.request,urllib.error\nfixture=json.load(sys.stdin)\n"
            "for attempt in range(80):\n"
            " try:\n"
            "  request=urllib.request.Request('http://127.0.0.1:8000/api/agent/heartbeat',"
            "data=json.dumps(fixture['body']).encode(),headers={'Content-Type':'application/json',"
            "'Authorization':'Bearer '+fixture['token']},method='POST')\n"
            "  with urllib.request.urlopen(request,timeout=2) as response: result=json.load(response)\n"
            "  assert result['accepted_sequence']==fixture['body']['sequence']\n"
            "  break\n"
            " except (OSError,urllib.error.URLError): time.sleep(0.25)\n"
            "else: raise SystemExit(78)\n"
        )
        source = (
            "#!/usr/local/bin/python3\nimport os,sys,subprocess\nfrom pathlib import Path\n"
            f"armed=Path({self.mount + '/upgrade-fault-once'!r})\n"
            f"late=Path({self.mount + '/upgrade-heartbeat-fault.json'!r})\n"
            "if '--validate' in sys.argv and armed.exists():\n"
            "    armed.unlink()\n    print('candidate validation transport failure')\n    sys.exit(87)\n"
            "if 'start' in sys.argv and 'autojobs-api' in sys.argv and late.exists():\n"
            "    executable='/usr/local/bin/docker-upgrade-real'\n"
            "    completed=subprocess.run([executable]+sys.argv[1:],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)\n"
            "    if completed.returncode: sys.exit(completed.returncode)\n"
            "    prefix=sys.argv[1:sys.argv.index('start')]\n"
            "    found=subprocess.run([executable]+prefix+['ps','-q','autojobs-api'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)\n"
            "    if found.returncode: sys.exit(found.returncode)\n"
            "    identifier=found.stdout.decode().strip()\n"
            "    actual=subprocess.run([executable,'inspect',identifier,'--format','{{.Image}}'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)\n"
            f"    candidate=subprocess.run([executable,'image','inspect',{candidate_tag!r},'--format','{{{{.Id}}}}'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)\n"
            "    if actual.returncode or candidate.returncode: sys.exit(79)\n"
            "    if actual.stdout.strip()!=candidate.stdout.strip(): sys.exit(0)\n"
            "    request_payload=late.read_bytes();late.unlink()\n"
            f"    sent=subprocess.run([executable,'exec','-i',identifier,'python','-c',{heartbeat!r}],"
            "input=request_payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90)\n"
            "    if sent.returncode: sys.exit(sent.returncode)\n"
            "    print('fixture heartbeat accepted before command failure')\n    sys.exit(77)\n"
            "os.execv('/usr/local/bin/docker-upgrade-real',['docker']+sys.argv[1:])\n"
        )
        self.host(
            [
                "python",
                "-c",
                (
                    "import sys;from pathlib import Path;p=Path('/usr/local/bin/docker');"
                    "p.rename('/usr/local/bin/docker-upgrade-real');"
                    "p.write_text(sys.stdin.read().replace('\\r\\n','\\n'));p.chmod(0o755)"
                ),
            ],
            stdin=source,
        )
        # Windows文本管道会转换换行；先真实执行包装器，避免故障用例停在shebang。
        self.host(["docker", "--version"])
        self.install_failure_diagnostics()

    def install_failure_diagnostics(self) -> None:
        # 只观察升级器异常位置；不改变产品函数，不记录异常消息、配置值或locals。
        source = (
            "import json,sys\nfrom pathlib import Path\n"
            f"destination=Path({self.mount + '/upgrade-exceptions.jsonl'!r})\n"
            "count=0\n"
            "def differences(before,after,path=''):\n"
            " if isinstance(before,dict) and isinstance(after,dict):\n"
            "  found=[]\n"
            "  for key in sorted(set(before)|set(after)):\n"
            "   found.extend(differences(before.get(key),after.get(key),path+'.'+key))\n"
            "  return found\n"
            " return [] if before==after else [path]\n"
            "def trace(frame,event,value):\n"
            " global count\n"
            " name=Path(frame.f_code.co_filename).name\n"
            " if name not in ('upgrade_server.py','upgrade_support.py'): return None\n"
            " if event=='exception' and count<60:\n"
            "  failure=value[0].__name__\n"
            "  if failure not in ('StopIteration','GeneratorExit'):\n"
            "   record={'file':name,'function':frame.f_code.co_name,'line':frame.f_lineno,'exception':failure}\n"
            "   if frame.f_code.co_name=='ensure_runtime_preserved':\n"
            "    stable=frame.f_globals['stable_container']\n"
            "    record['runtime_diff_paths']=differences(stable(frame.f_locals['before']),stable(frame.f_locals['after']))\n"
            "   with destination.open('a') as stream: stream.write(json.dumps(record)+'\\n')\n"
            "   count+=1\n"
            " return trace\n"
            "sys.settrace(trace)\n"
        )
        self.host(
            [
                "python",
                "-c",
                (
                    "import site,sys;from pathlib import Path;"
                    "p=Path(site.getsitepackages()[0])/'sitecustomize.py';"
                    "assert not p.exists();p.write_text(sys.stdin.read().replace('\\r\\n','\\n'))"
                ),
            ],
            stdin=source,
        )
        self.diagnostics_enabled = True

    def arm_heartbeat_failure(self, seeded: dict[str, Any]) -> None:
        payload = {
            "token": seeded["device"]["device_token"],
            "body": {
                "protocol_version": "0.1",
                "sequence": 1,
                "worker_online": True,
                "active_run": None,
                "machine": seeded["machine"],
            },
        }
        self.host(
            [
                "python",
                "-c",
                (
                    "import os,sys;from pathlib import Path;os.umask(0o077);"
                    f"Path({self.mount + '/upgrade-heartbeat-fault.json'!r}).write_text(sys.stdin.read())"
                ),
            ],
            stdin=json.dumps(payload),
        )

    def verify_restored_backup(self, record: dict[str, Any]) -> None:
        """备份只恢复到本次夹具新增数据库，原库不执行restore。"""
        dump = self.python(
            "from pathlib import Path\n"
            f"files=list(Path({self.old + '/.autojobs-upgrade'!r}).rglob('*.dump'))\n"
            "assert files\nprint(str(max(files,key=lambda p:p.stat().st_mtime)))\n"
        ).strip()
        toc_command = [
            "docker",
            "exec",
            "-i",
            self.context["postgres"],
            "sh",
            "-c",
            # list需带create才展示数据库元数据；仅列目录，实际恢复绝不带create。
            # TOC读取提前关闭stdin，排空余下归档并保留真实退出码。
            'pg_restore --list --create; status=$?; cat >/dev/null; exit "$status"',
        ]
        toc = json.loads(
            self.python(
                "import json,re,subprocess\n"
                f"with open({dump!r},'rb') as stream:\n"
                f" result=subprocess.run({toc_command!r},stdin=stream,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)\n"
                "assert result.returncode==0,'TOC failed'\n"
                "lines=result.stdout.decode().splitlines()\n"
                "print(json.dumps({'acl':any(' ACL ' in x and 'TABLE tasks ' in x for x in lines),"
                "'database':any(' DATABASE ' in x and 'autojobs' in x for x in lines),"
                "'database_comment':any(' COMMENT ' in x and 'DATABASE autojobs ' in x for x in lines)}))\n"
            )
        )
        (self.evidence / "backup-metadata.json").write_text(
            json.dumps(toc, indent=2), encoding="utf-8"
        )
        assert all(toc.values()), "备份缺少ACL或DATABASE元数据"
        self.report["dump_keeps_acl_and_database_metadata"] = True
        restored = "autojobs_restore_" + self.context["marker"]
        sql = self.context["sql"]
        command(sql, stdin=f'CREATE DATABASE "{restored}" OWNER autojobs;')
        restore_command = [
            "docker",
            "exec",
            "-i",
            self.context["postgres"],
            "sh",
            "-c",
            'pg_restore "$@"; status=$?; cat >/dev/null; exit "$status"',
            "autojobs-isolated-restore",
            "-U",
            "fixture_admin",
            "--role=autojobs",
            "--no-owner",
            "--no-acl",
            "--exit-on-error",
            "-d",
            restored,
        ]
        self.python(
            "import subprocess\n"
            f"with open({dump!r},'rb') as stream:\n"
            f"    result=subprocess.run({restore_command!r},stdin=stream,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)\n"
            "assert result.returncode==0,'restore failed'\n"
        )
        probe = (self.candidate / "upgrade_probe.py").read_text(encoding="utf-8")
        wrapper = (
            "import os,sys\nfrom sqlalchemy.engine import make_url\n"
            f"os.environ['AUTOJOBS_DATABASE_URL']=make_url(os.environ['AUTOJOBS_DATABASE_URL']).set(database={restored!r}).render_as_string(hide_password=False)\n"
            "exec(compile(sys.stdin.read(),'upgrade_probe.py','exec'))"
        )
        actual = json.loads(
            self.host(
                [
                    *self.compose,
                    "run",
                    "--rm",
                    "-T",
                    "--no-deps",
                    "autojobs-api",
                    "python",
                    "-c",
                    wrapper,
                ],
                stdin=probe,
            )
        )
        assert actual["tables"] == record["tables"], "备份恢复表摘要不一致"
        assert actual["sequences"] == record["sequences"], "备份恢复sequence不一致"
        self.report["dump_restored_to_isolated_database"] = True

    def run(self) -> dict[str, object]:
        command(["docker", "cp", str(self.candidate), self.runner + ":" + self.new])
        assert self.host(["python3", "--version"]).startswith("Python 3.6."), (
            "未使用真实3.6宿主"
        )
        self.customize_compose()
        with httpx.Client(
            base_url=f"https://127.0.0.1:{self.context['port']}",
            verify=ssl.create_default_context(cafile=str(self.context["ca"])),
            trust_env=False,
            headers={
                "Host": "installer-fixture.invalid",
                "Origin": "https://installer-fixture.invalid",
            },
            timeout=20,
        ) as client:
            # API重建后代理DNS缓存最长10秒，使用既有内部就绪检查避免登录误判。
            self.host(
                [
                    *self.compose,
                    "exec",
                    "-T",
                    "autojobs-api",
                    "python",
                    "-c",
                    (
                        "import urllib.request,urllib.error,time\n"
                        "for i in range(20):\n"
                        " try: urllib.request.urlopen('http://127.0.0.1:8000/api/auth/session',timeout=2)\n"
                        " except urllib.error.HTTPError as e:\n"
                        "  if e.code==401: break\n"
                        " except OSError: time.sleep(1)\n"
                        "else: raise SystemExit(1)"
                    ),
                ]
            )
            # 让Nginx重新解析本夹具的新API地址；不修改其配置内容。
            command(["docker", "exec", self.context["nginx"], "nginx", "-s", "reload"])
            self.wait_http(client, 401)
            seeded = self.application_seed(client)
            self.seed_application_acl()
            before_acl = self.application_acl()
            self.host([*self.compose, "up", "-d", "--no-deps", "autojobs-control"])
            before_files, before_containers = (
                self.original_hashes(),
                self.inspect_services(),
            )
            before_index = self.frontend_index_hash()
            self.invoke("check", expected_success=True)
            response = client.post(
                f"/autojobs/api/tasks/{seeded['tasks'][0]['id']}/runs",
                json={"request_id": str(uuid4())},
            )
            assert response.status_code == 201
            queued = response.json()
            assert queued["state"] == "queued"
            self.invoke("apply", expected_success=False)
            assert self.original_hashes() == before_files
            assert self.inspect_services() == before_containers
            assert self.frontend_index_hash() == before_index
            self.wait_http(client, 200)
            cancelled = client.post(
                f"/autojobs/api/runs/{queued['id']}/cancel", json={}
            )
            assert (
                cancelled.status_code == 200
                and cancelled.json()["state"] == "cancelled"
            )
            self.report["active_run_refusal_preserves_settings"] = True
            if self.normal_upgrade:
                self.invoke("apply", expected_success=True)
                completion = json.loads(
                    self.python(
                        "import json\nfrom pathlib import Path\n"
                        f"record=json.loads(Path({self.old + '/.autojobs-upgrade/current.json'!r}).read_text())\n"
                        "print(json.dumps({'phase':record['phase'],'resumed':'resumed_snapshot' in record}))\n"
                    )
                )
                assert completion == {"phase": "complete", "resumed": False}
                (self.evidence / "normal-apply-completion.json").write_text(
                    json.dumps(completion, indent=2), encoding="utf-8"
                )
                self.report["normal_apply_completes_without_recovery"] = True
            else:
                self.install_fault_shim()
                self.python(
                    f"from pathlib import Path\nPath({self.mount + '/upgrade-fault-once'!r}).touch()\n"
                )
                self.invoke("apply", expected_success=False)
                recovery = json.loads(
                    self.python(
                        "import json\nfrom pathlib import Path\n"
                        f"record=json.loads(Path({self.old + '/.autojobs-upgrade/current.json'!r}).read_text())\n"
                        f"armed=Path({self.mount + '/upgrade-fault-once'!r})\n"
                        "print(json.dumps({'phase':record['phase'],'fault_consumed':not armed.exists()}))\n"
                    )
                )
                assert recovery == {"phase": "recovered", "fault_consumed": True}, (
                    "未实际命中候选故障并完成恢复"
                )
                (self.evidence / "candidate-failure-recovery.json").write_text(
                    json.dumps(recovery, indent=2), encoding="utf-8"
                )
                assert self.original_hashes() == before_files
                assert self.inspect_services() == before_containers
                assert self.frontend_index_hash() == before_index
                self.wait_http(client, 200)
                self.report["candidate_failure_restores_old_services"] = True
                self.arm_heartbeat_failure(seeded)
                self.invoke("apply", expected_success=False)
                phase = self.python(
                    "import json\nfrom pathlib import Path\n"
                    f"print(json.loads(Path({self.old + '/.autojobs-upgrade/current.json'!r}).read_text())['phase'])\n"
                ).strip()
                assert phase == "recovery_blocked", "新版写入后没有阻止旧版接管"
                assert all(not self.container(service) for service in SERVICES)
                self.invoke("resume", expected_success=True)
                self.report[
                    "new_heartbeat_blocks_downgrade_and_resume_keeps_new_data"
                ] = True
            assert self.original_hashes() == before_files
            assert self.application_acl() == before_acl
            self.report["original_database_table_acl_preserved"] = True
            assert (
                self.frontend_index_hash()
                == json.loads(
                    (self.candidate / "manifest.json").read_text(encoding="utf-8")
                )["files"]["frontend/index.html"]["sha256"]
            )
            after_containers = self.inspect_services()
            expected_image = json.loads(
                command(
                    [
                        "docker",
                        "image",
                        "inspect",
                        json.loads(
                            (self.candidate / "manifest.json").read_text(
                                encoding="utf-8"
                            )
                        )["image"]["tag"],
                    ]
                )
            )[0]["Id"]
            for service in SERVICES:
                assert after_containers[service]["image"] == expected_image
                for field in ("environment", "memory", "fixture_label"):
                    assert (
                        after_containers[service][field]
                        == before_containers[service][field]
                    ), field
            environment_evidence = {
                service: {
                    "old_entry_count": len(before_containers[service]["environment"]),
                    "new_entry_count": len(after_containers[service]["environment"]),
                    "sorted_complete_entries_equal": (
                        before_containers[service]["environment"]
                        == after_containers[service]["environment"]
                    ),
                }
                for service in SERVICES
            }
            (self.evidence / "deployment-environment-compatibility.json").write_text(
                json.dumps(environment_evidence, indent=2), encoding="utf-8"
            )
            self.report["all_original_deployment_configuration_unchanged"] = True
            frozen = json.loads(
                self.python(
                    "import json\nfrom pathlib import Path\n"
                    f"record=json.loads(Path({self.old + '/.autojobs-upgrade/current.json'!r}).read_text())\n"
                    "print(json.dumps(record['frozen']))\n"
                )
            )
            self.verify_restored_backup(frozen)
            assert client.get("/autojobs/api/auth/session").status_code == 200, (
                "旧会话失效"
            )
            for task in seeded["tasks"]:
                current = client.get(f"/autojobs/api/tasks/{task['id']}").json()
                assert all(current[key] == value for key, value in task.items()), (
                    "原任务配置被改写"
                )
            assert client.get("/autojobs/api/notifications/channels").json()[
                "items"
            ] == [seeded["channel"]]
            credentials = {
                "Authorization": "Bearer " + seeded["device"]["device_token"]
            }
            identity = client.get("/autojobs/api/agent/self", headers=credentials)
            assert (
                identity.status_code == 200
                and identity.json()["device_id"] == seeded["device"]["device_id"]
            )
            expected_sequence = 0 if self.normal_upgrade else 1
            assert identity.json()["last_sequence"] == expected_sequence, (
                "升级后的设备心跳序号与本场景已确认序号不一致"
            )
            heartbeat = client.post(
                "/autojobs/api/agent/heartbeat",
                headers=credentials,
                json={
                    "protocol_version": "0.1",
                    "sequence": identity.json()["last_sequence"] + 1,
                    "worker_online": True,
                    "active_run": None,
                    "machine": seeded["machine"],
                },
            )
            assert (
                heartbeat.status_code == 200
                and heartbeat.json()["heartbeat_interval_seconds"] == 17
            )
            login = client.post(
                "/autojobs/api/auth/login",
                json={"username": "admin_two", "password": self.context["password"]},
            )
            assert login.status_code == 200, "旧密码不能登录"
            self.report["old_password_session_and_device_token_compatible"] = True
            self.report[
                "task_parameters_environment_schedules_and_channel_preserved"
            ] = True
            self.invoke("apply", expected_success=True)
            self.invoke("status", expected_success=True)
            self.report["repeat_upgrade_is_idempotent"] = True
            assert client.get("/existing/").text == "existing-site"
            assert client.get("/api/original").text == "existing-api"
            assert (
                command(self.context["sql"], stdin="SELECT marker FROM sentinel;")
                == self.context["marker"]
            )
            self.report["other_projects_unchanged"] = True
        return self.report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-bundle-dir", required=True, type=Path)
    parser.add_argument("--bundle-dir", required=True, type=Path)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument(
        "--normal-upgrade",
        action="store_true",
        help="验证无故障的首次apply连续成功路径",
    )
    options = parser.parse_args()
    evidence = options.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    candidate = options.bundle_dir.resolve(strict=True)
    old = options.old_bundle_dir.resolve(strict=True)
    assert (
        json.loads((old / "manifest.json").read_text(encoding="utf-8"))["image"]["tag"]
        == "autojobs-server:20261123-shared"
    )
    report = verify(
        old,
        evidence,
        container_bootstrap=True,
        after_install=lambda context: UpgradeFixture(
            context, candidate, normal_upgrade=options.normal_upgrade
        ).run(),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
