"""复用真实1.1→2.0迁移验收，验证现场尚未到2.0时可直接升级2.0.1。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import httpx
from verify_server_installer import verify
from verify_v2_upgrade import V2UpgradeFixture


class DirectPatchFixture(V2UpgradeFixture):
    def application_compatibility(
        self, client: httpx.Client, seeded: dict[str, Any]
    ) -> None:
        # 新响应只增加默认策略，原渠道全部字段仍交给原验收逐项严格核对。
        seeded["channel"]["offline_delay_seconds"] = 300
        super().application_compatibility(client, seeded)

    def verify_mcp(self, client: httpx.Client) -> None:
        super().verify_mcp(client)
        evidence = json.loads((self.evidence / "mcp-https.json").read_text("utf-8"))
        assert evidence["tool_count"] == 26
        self.report["direct_v11_to_v201_mcp26_and_legacy_channel_default"] = True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old-bundle-dir", "v11-bundle-dir", "bundle-dir", "evidence-dir"):
        parser.add_argument("--" + name, required=True, type=Path)
    options = parser.parse_args()
    evidence = options.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    (evidence / "invocation.json").write_text(
        json.dumps(
            {
                "arguments": [sys.executable, *sys.argv],
                "harness_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "manifest_sha256": {
                    name: hashlib.sha256(
                        (path / "manifest.json").read_bytes()
                    ).hexdigest()
                    for name, path in (
                        ("old", options.old_bundle_dir),
                        ("v11", options.v11_bundle_dir),
                        ("patch", options.bundle_dir),
                    )
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    result = verify(
        options.old_bundle_dir.resolve(),
        evidence,
        container_bootstrap=True,
        after_install=lambda context: DirectPatchFixture(
            context,
            options.v11_bundle_dir.resolve(),
            options.bundle_dir.resolve(),
            migration_failure=False,
            migration_target_change=False,
        ).run(),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
