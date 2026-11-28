"""以真实Agent客户端验证带路径HTTPS配对、身份、心跳和领取；不执行业务脚本。"""

import json
import sys

from autojobs_agent.cloud.client import DeviceClient, machine_info
from autojobs_agent.cloud.execution_client import ExecutionClient
from autojobs_protocol.models import Heartbeat, RegisterRequest


def main() -> None:
    incoming = json.load(sys.stdin)
    machine = machine_info()
    client = DeviceClient(incoming["url"], ca_pem=incoming["ca"])
    try:
        registration = client.register(
            RegisterRequest(
                pairing_code=incoming["code"],
                machine=machine,
            )
        )
        identity = client.identity(registration.device_token)
        assert identity.device_id == registration.device_id
        receipt = client.heartbeat(
            registration.device_token,
            Heartbeat(
                protocol_version="0.1",
                sequence=1,
                worker_online=True,
                active_run=None,
                machine=machine,
            ),
        )
        assert receipt.accepted_sequence == 1
        execution = ExecutionClient(incoming["url"], ca_pem=incoming["ca"])
        try:
            assert execution.command(registration.device_token) is None
        finally:
            execution.close()
        print(
            json.dumps(
                {
                    "device_id": registration.device_id,
                    "agent_version": machine.agent_version,
                    "checks": ["register", "identity", "heartbeat", "command"],
                }
            )
        )
    finally:
        client.close()


if __name__ == "__main__":
    main()
