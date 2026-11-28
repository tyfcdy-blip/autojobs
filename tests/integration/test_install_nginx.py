"""安装器 Nginx 候选文本测试；只用合成文本，不读写任何真实站点。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "tested_install_nginx", ROOT / "config/deploy/install_nginx.py"
)
assert SPEC and SPEC.loader
nginx = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = nginx
SPEC.loader.exec_module(nginx)

ROOT_PATH = "/etc/nginx/nginx.conf"
SITE_PATH = "/etc/nginx/conf.d/muyaju.conf"
INCLUDE = "/etc/nginx/conf.d/autojobs.locations.inc"
HTTPS = "server {\n    listen 443 ssl;\n    server_name ai.muyaju.net;\n}\n"


def dumped(site: str = HTTPS, root: str | None = None, **extra: str) -> str:
    sources = {
        ROOT_PATH: root or "events {}\nhttp { include /etc/nginx/conf.d/*.conf; }\n",
        SITE_PATH: site,
        **extra,
    }
    return "".join(f"# configuration file {path}:\n{text}\n" for path, text in sources.items())


def test_selects_only_https_preserving_original_text() -> None:
    original = (
        "# 非目标站点不改\nserver { listen 443 ssl; server_name other.example; }\n"
        "server { listen 80; server_name ai.muyaju.net; return 301 https://$host$request_uri; }\n"
        + HTTPS
    )
    result = nginx.plan_nginx_change(dumped(original))
    assert result.source_path == SITE_PATH
    assert not result.already_present
    assert result.updated_text.replace(f"    include {INCLUDE};\n", "", 1) == result.original_text
    assert result.updated_text.count(f"include {INCLUDE};") == 1
    actual = nginx.patch_site(original, source_path=SITE_PATH)
    assert actual.original_text == original
    assert actual.updated_text == original[:-2] + f"    include {INCLUDE};\n}}\n"


def test_quotes_comments_escaped_quotes_and_variables_do_not_change_block_boundaries() -> None:
    original = """# server { listen 443 ssl; server_name ai.muyaju.net; }
server {
    listen [::]:443 ssl;
    server_name "ai.muyaju.net" another.example;
    set $message "quoted # { } ; \\" value";
    set $literal 'single # } {';
    set $path ${request_uri};
    location /other/ { return 200 "{ not a block }"; }
}
"""
    change = nginx.plan_nginx_change(dumped(original))
    assert change.updated_text.replace(f"    include {INCLUDE};\n", "", 1) == change.original_text


def test_mime_types_and_quoted_absolute_includes_are_supported() -> None:
    root = 'events {} http { include "/etc/nginx/mime.types"; include /etc/nginx/conf.d/*.conf; }'
    change = nginx.plan_nginx_change(
        dumped(
            root=root,
            **{"/etc/nginx/mime.types": "types { text/html html; application/json json; }"},
        )
    )
    assert change.source_path == SITE_PATH


@pytest.mark.parametrize(
    "site",
    [
        "server { listen 80; server_name ai.muyaju.net; }",
        "server { listen 443 ssl; server_name other.example; }",
        HTTPS + HTTPS,
        HTTPS.replace("ai.muyaju.net", "*.muyaju.net"),
    ],
)
def test_missing_or_ambiguous_https_is_rejected(site: str) -> None:
    with pytest.raises(nginx.NginxConfigError, match="唯一定位"):
        nginx.plan_nginx_change(dumped(site))


@pytest.mark.parametrize(
    "location",
    [
        "location /autojobs/ { return 200 ok; }",
        "location = /autojobs { return 200 ok; }",
        "location ^~ /autojobs/api/ { return 200 ok; }",
        'location ~ "^/(autojobs|other)/" { return 200 ok; }',
        'location ~ "^/auto[j]obs" { return 200 ok; }',
        'location ~ "^/.*" { return 200 ok; }',
        'location ~ "(?|abc|def)" { return 200 ok; }',
    ],
)
def test_existing_namespace_or_unsupported_regex_rejected(location: str) -> None:
    original = HTTPS.replace("\n}", "\n" + location + "\n}")
    with pytest.raises(nginx.NginxConfigError):
        nginx.plan_nginx_change(dumped(original))


def test_other_projects_and_common_static_regex_are_preserved() -> None:
    original = HTTPS.replace(
        "\n}",
        """
    location /another/ { return 200 ok; }
    location = /autojobs-other { return 200 ok; }
    location ~* \\.(js|css)$ { expires 1d; }
}""",
    )
    change = nginx.plan_nginx_change(dumped(original))
    assert change.updated_text.replace(f"    include {INCLUDE};\n", "", 1) == change.original_text


@pytest.mark.parametrize(
    "pattern",
    [
        "/etc/nginx/conf.d/*",
        "/etc/nginx/conf.d/*.inc",
        "/etc/nginx/conf.d/autojobs.*",
        "/etc/nginx/conf.d/autojob?.locations.inc",
    ],
)
def test_future_fragment_cannot_match_automatic_include(pattern: str) -> None:
    root = f"events {{}} http {{ include {SITE_PATH}; include {pattern}; }}"
    with pytest.raises(nginx.NginxConfigError):
        nginx.plan_nginx_change(dumped(root=root))


def test_existing_exact_fragment_is_idempotent() -> None:
    site = HTTPS.replace("\n}", f"\n    include {INCLUDE};\n}}")
    fragment = "location /autojobs/ { return 200 ok; }"
    change = nginx.plan_nginx_change(dumped(site, **{INCLUDE: fragment}))
    assert change.already_present
    assert change.original_text == change.updated_text
    actual = nginx.patch_site(site)
    assert actual.already_present and actual.updated_text == site


@pytest.mark.parametrize(
    "extra_use",
    [
        f"server {{ listen 443 ssl; server_name other.example; include {INCLUDE}; }}",
        f"include {INCLUDE};",
    ],
)
def test_existing_fragment_is_not_loaded_by_another_context(extra_use: str) -> None:
    site = HTTPS + extra_use
    with pytest.raises(nginx.NginxConfigError, match="其他上下文"):
        nginx.plan_nginx_change(dumped(site, **{INCLUDE: "location /autojobs/ {}"}))


def test_repeated_fragment_include_rejected() -> None:
    site = HTTPS.replace("\n}", f"\ninclude {INCLUDE}; include {INCLUDE};\n}}")
    with pytest.raises(nginx.NginxConfigError, match="重复"):
        nginx.plan_nginx_change(dumped(site, **{INCLUDE: "location /autojobs/ {}"}))


def test_nested_fragment_include_rejected() -> None:
    site = HTTPS.replace("\n}", f"\nlocation / {{ include {INCLUDE}; }}\n}}")
    with pytest.raises(nginx.NginxConfigError, match="其他上下文"):
        nginx.plan_nginx_change(dumped(site, **{INCLUDE: "location /autojobs/ {}"}))


@pytest.mark.parametrize(
    "root",
    [
        "http { include conf.d/*.conf; }",
        "http { include /etc/nginx/$dynamic; }",
        "http { include /etc/nginx/../nginx/conf.d/*.conf; }",
        "http { include /etc/nginx/missing.conf; }",
        "http { include /etc/nginx/nginx.conf; }",
    ],
)
def test_unresolved_relative_variable_or_cyclic_include_rejected(root: str) -> None:
    with pytest.raises(nginx.NginxConfigError):
        nginx.plan_nginx_change(dumped(root=root))


def test_nested_absolute_include_can_supply_server() -> None:
    root = "http { include /etc/nginx/servers.conf; }"
    change = nginx.plan_nginx_change(
        dumped(root=root, **{"/etc/nginx/servers.conf": f"include {SITE_PATH};"})
    )
    assert change.source_path == SITE_PATH


def test_target_split_over_snippet_is_discovered_but_disk_patch_safely_refuses() -> None:
    site = "server { include /etc/nginx/ssl-site.inc; }"
    change = nginx.plan_nginx_change(
        dumped(site, **{"/etc/nginx/ssl-site.inc": "listen 443 ssl; server_name ai.muyaju.net;"})
    )
    assert change.source_path == SITE_PATH
    with pytest.raises(nginx.NginxConfigError, match="人工接入"):
        nginx.patch_site(site)


def test_stream_server_is_not_http_target() -> None:
    root = "stream { server { listen 443 ssl; server_name ai.muyaju.net; } }"
    with pytest.raises(nginx.NginxConfigError, match="唯一定位"):
        nginx.plan_nginx_change(dumped(root=root))


@pytest.mark.parametrize(
    "text",
    [
        'server { listen 443 ssl; server_name "unfinished; }',
        "server { listen 443 ssl; server_name ai.muyaju.net;",
        "server { listen 443 ssl; server_name ai.muyaju.net }",
        "server { listen 443 ssl; server_name ai.muyaju.net; }}",
        "server { set $x ${unfinished; }",
        "server { set $x unfinished\\",
        HTTPS + "\x00",
    ],
)
def test_unreliable_syntax_fails_closed(text: str) -> None:
    with pytest.raises(nginx.NginxConfigError):
        nginx.patch_site(text)


def test_crlf_and_no_final_newline_preserved() -> None:
    site = HTTPS.replace("\n", "\r\n").rstrip("\r\n")
    change = nginx.patch_site(site)
    assert change.updated_text.replace(f"    include {INCLUDE};\r\n", "", 1) == site


def test_one_line_server_keeps_existing_content() -> None:
    site = "server { listen 443 ssl; server_name ai.muyaju.net; }"
    change = nginx.patch_site(site)
    assert change.updated_text == site[:-1] + f"\n    include {INCLUDE};\n}}"


@pytest.mark.parametrize("rule", ["return 301 https://elsewhere/;", "rewrite ^ /other permanent;"])
def test_server_level_redirect_requires_manual_review(rule: str) -> None:
    with pytest.raises(nginx.NginxConfigError, match="直接跳转"):
        nginx.plan_nginx_change(dumped(HTTPS.replace("\n}", "\n" + rule + "\n}")))


def test_dump_requires_markers_and_disallows_duplicate_files() -> None:
    with pytest.raises(nginx.NginxConfigError, match="分段"):
        nginx.plan_nginx_change(HTTPS)
    with pytest.raises(nginx.NginxConfigError, match="重复"):
        nginx.plan_nginx_change(dumped() + f"# configuration file {SITE_PATH}:\n{HTTPS}")
