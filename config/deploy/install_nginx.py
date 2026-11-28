"""只解析和生成 Nginx 候选配置；写文件、nginx -t 与失败恢复由安装主程序负责。"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass

DOMAIN = "ai.muyaju.net"
INCLUDE_PATH = "/etc/nginx/conf.d/autojobs.locations.inc"


class NginxConfigError(ValueError):
    """无法可靠定位或证明新增片段不会接管其他配置。"""


@dataclass(frozen=True)
class NginxChange:
    source_path: str
    original_text: str
    updated_text: str
    already_present: bool


@dataclass(frozen=True)
class Token:
    value: str
    start: int
    end: int
    punctuation: bool = False


@dataclass(frozen=True)
class Directive:
    words: tuple[str, ...]
    start: int
    close: int | None
    children: tuple[Directive, ...] | None


@dataclass(frozen=True)
class Expanded:
    source: str
    directive: Directive
    children: tuple[Expanded, ...]


def _tokens(text: str) -> list[Token]:
    if len(text) > 16 * 1024 * 1024 or any(
        ord(char) < 32 and char not in "\t\r\n" for char in text
    ):
        raise NginxConfigError("Nginx 配置过大或含异常控制字符")
    tokens: list[Token] = []
    position = 0
    while position < len(text):
        char = text[position]
        if char.isspace():
            position += 1
            continue
        if char == "#":
            end = text.find("\n", position)
            position = len(text) if end < 0 else end + 1
            continue
        if char in "{};":
            tokens.append(Token(char, position, position + 1, True))
            position += 1
            continue
        start = position
        value: list[str] = []
        quote: str | None = None
        while position < len(text):
            char = text[position]
            if char == "\\":
                if position + 1 == len(text):
                    raise NginxConfigError("Nginx 配置以未完成转义结尾")
                escaped = text[position + 1]
                if escaped in "\\\"' \t\r\n{};#":
                    value.append(escaped)
                elif escaped in "trn":
                    value.append({"t": "\t", "r": "\r", "n": "\n"}[escaped])
                else:
                    # Nginx 正则中的 \d、\. 等不能被当作普通字符吞掉。
                    value.extend(("\\", escaped))
                position += 2
                continue
            if quote is not None:
                if char == quote:
                    quote = None
                else:
                    value.append(char)
                position += 1
                continue
            if char in "\"'":
                quote = char
                position += 1
                continue
            if text.startswith("${", position):
                end = text.find("}", position + 2)
                if end < 0 or not re.fullmatch(r"[A-Za-z0-9_]+", text[position + 2 : end]):
                    raise NginxConfigError("不能可靠解析 Nginx 变量")
                value.append(text[position : end + 1])
                position = end + 1
                continue
            if char.isspace() or char in "{};#":
                break
            value.append(char)
            position += 1
        if quote is not None:
            raise NginxConfigError("Nginx 配置存在未闭合引号")
        tokens.append(Token("".join(value), start, position))
    return tokens


def _parse(text: str) -> tuple[Directive, ...]:
    tokens = _tokens(text)
    position = 0

    def block(depth: int) -> tuple[tuple[Directive, ...], int | None]:
        nonlocal position
        if depth > 64:
            raise NginxConfigError("Nginx 配置嵌套过深")
        result: list[Directive] = []
        while position < len(tokens):
            first = tokens[position]
            if first.punctuation and first.value == "}":
                if depth == 0:
                    raise NginxConfigError("Nginx 配置存在多余右花括号")
                position += 1
                return tuple(result), first.start
            words: list[str] = []
            while position < len(tokens) and not tokens[position].punctuation:
                words.append(tokens[position].value)
                position += 1
            if not words or position == len(tokens):
                raise NginxConfigError("Nginx 指令缺少名称或终止符")
            terminal = tokens[position].value
            position += 1
            if terminal == ";":
                result.append(Directive(tuple(words), first.start, None, None))
            elif terminal == "{":
                children, close = block(depth + 1)
                result.append(Directive(tuple(words), first.start, close, children))
            else:
                raise NginxConfigError("Nginx 指令未结束就遇到右花括号")
        if depth:
            raise NginxConfigError("Nginx 配置存在未闭合块")
        return tuple(result), None

    return block(0)[0]


def _include_pattern(words: tuple[str, ...]) -> str:
    if (
        len(words) != 2
        or not re.fullmatch(r"/[A-Za-z0-9_./*?\[\]!-]+", words[1])
        or any(part in ("", ".", "..") for part in words[1].split("/")[1:])
        or "**" in words[1]
    ):
        raise NginxConfigError("自动接入只支持无变量、无穿越的绝对 include 路径")
    return words[1]


def _path_matches(pattern: str, filename: str) -> bool:
    # Nginx glob 的 * 不跨目录，不能直接对整个路径使用 fnmatch。
    segments, names = pattern.split("/"), filename.split("/")
    return len(segments) == len(names) and all(
        fnmatch.fnmatchcase(names[index], segment) for index, segment in enumerate(segments)
    )


def _settings(domain: str, include_path: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9.-]+", domain):
        raise NginxConfigError("站点域名格式不支持")
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", include_path):
        raise NginxConfigError("新增片段路径格式不支持")
    _include_pattern(("include", include_path))


def _dump_files(dump: str) -> dict[str, str]:
    markers = list(re.finditer(r"(?m)^# configuration file (/[^\r\n]+):\r?$", dump))
    if not markers:
        raise NginxConfigError("未找到 nginx -T 的配置文件分段")
    sources: dict[str, str] = {}
    for index, marker in enumerate(markers):
        path = marker.group(1)
        if path in sources or not re.fullmatch(r"/[A-Za-z0-9_./-]+", path):
            raise NginxConfigError("nginx -T 文件路径重复或不适合自动接入")
        end = markers[index + 1].start() if index + 1 < len(markers) else len(dump)
        start = marker.end()
        if dump[start : start + 1] == "\n":
            start += 1
        sources[path] = dump[start:end]
    return sources


def _direct_children(node: Expanded) -> list[Expanded]:
    children: list[Expanded] = []
    for child in node.children:
        if child.directive.words[0] == "include":
            children.extend(_direct_children(child))
        else:
            children.append(child)
    return children


def _is_target(node: Expanded, domain: str) -> bool:
    children = _direct_children(node)
    names = [
        word.lower()
        for child in children
        if child.directive.words[0] == "server_name"
        for word in child.directive.words[1:]
    ]
    ssl = any(
        child.directive.words[0] == "listen" and "ssl" in child.directive.words[1:]
        for child in children
    )
    return domain.lower() in names and ssl


def _check_locations(server: Expanded, include_path: str) -> None:
    def visit(node: Expanded) -> None:
        words = node.directive.words
        if words == ("include", include_path):
            # 已有自有片段是否与部署模板一致，由主程序核对磁盘文件和安装状态。
            return
        if words[0] == "location":
            if len(words) < 2:
                raise NginxConfigError("无法可靠判断已有 location")
            if words[1] in ("~", "~*"):
                if len(words) != 3:
                    raise NginxConfigError("无法可靠判断正则 location")
                try:
                    regex = re.compile(words[2], re.I if words[1] == "~*" else 0)
                except re.error as error:
                    raise NginxConfigError("正则 location 需要人工核对兼容性") from error
                conflict = "autojobs" in words[2].lower() or any(
                    regex.search(path) for path in ("/autojobs", "/autojobs/", "/autojobs/api/")
                )
            else:
                location = words[-1]
                conflict = location == "/autojobs" or location.startswith("/autojobs/")
            if conflict:
                raise NginxConfigError("目标 HTTPS 站点已存在可能占用 /autojobs 的 location")
        for child in node.children:
            visit(child)

    for child in server.children:
        visit(child)
    if any(child.directive.words[0] in ("return", "rewrite") for child in _direct_children(server)):
        raise NginxConfigError("目标 server 存在直接跳转指令，需人工核对接入路径")


def _change(
    source: str, text: str, server: Expanded, include_path: str, already: bool
) -> NginxChange:
    if already:
        return NginxChange(source, text, text, True)
    close = server.directive.close
    if close is None:
        raise NginxConfigError("目标 server 缺少结束位置")
    newline = "\r\n" if "\r\n" in text else "\n"
    line_start = text.rfind("\n", 0, close) + 1
    closing_indent = text[line_start:close]
    if closing_indent.strip():
        prefix = text[text.rfind("\n", 0, server.directive.start) + 1 : server.directive.start]
        indent = prefix if not prefix.strip() else ""
        offset = close
        insert = newline + indent + "    include " + include_path + ";" + newline + indent
    else:
        offset = line_start
        insert = closing_indent + "    include " + include_path + ";" + newline
    return NginxChange(source, text, text[:offset] + insert + text[offset:], False)


def plan_nginx_change(
    dump: str, domain: str = DOMAIN, include_path: str = INCLUDE_PATH
) -> NginxChange:
    """分析 nginx -T 的 include 图，仅选择唯一 HTTP 上下文中的目标 HTTPS server。

    返回文本源于 -T，可能含其附加换行；写入前应对磁盘原文调用 patch_site。
    对相对路径、循环、缺失精确引用、异常加载上下文等情况安全拒绝。
    """
    _settings(domain, include_path)
    sources = _dump_files(dump)
    parsed = {path: _parse(text) for path, text in sources.items()}
    include_uses: list[tuple[str, tuple[tuple[str, int], ...]]] = []
    targets: list[Expanded] = []
    expansions = 0

    def expand(
        source: str,
        directives: tuple[Directive, ...],
        ancestors: tuple[tuple[str, int], ...],
        names: tuple[str, ...],
        files: tuple[str, ...],
    ) -> tuple[Expanded, ...]:
        nonlocal expansions
        result: list[Expanded] = []
        for directive in directives:
            expansions += 1
            if expansions > 100000 or len(files) > 64:
                raise NginxConfigError("Nginx include 展开过多或过深")
            children: tuple[Expanded, ...] = ()
            name = directive.words[0]
            if name == "include":
                pattern = _include_pattern(directive.words)
                if _path_matches(pattern, include_path):
                    include_uses.append((pattern, ancestors))
                matches = [path for path in sources if _path_matches(pattern, path)]
                if not matches and not any(char in pattern for char in "*?["):
                    raise NginxConfigError("nginx -T 未提供精确 include 的文件内容")
                for path in matches:
                    if path in files:
                        raise NginxConfigError("Nginx include 存在循环")
                    children += expand(path, parsed[path], ancestors, names, files + (path,))
            elif directive.children is not None:
                children = expand(
                    source,
                    directive.children,
                    ancestors + ((source, directive.start),),
                    names + (name,),
                    files,
                )
            node = Expanded(source, directive, children)
            result.append(node)
            if name == "server" and names == ("http",) and _is_target(node, domain):
                targets.append(node)
        return tuple(result)

    first = next(iter(sources))
    expand(first, parsed[first], (), (), (first,))
    if len(targets) != 1:
        raise NginxConfigError("必须能唯一定位该域名的 HTTPS server；未找到或存在多个匹配")
    target = targets[0]
    expected = (target.source, target.directive.start)
    for pattern, ancestors in include_uses:
        if pattern != include_path or not ancestors or ancestors[-1] != expected:
            raise NginxConfigError("新增片段会被通配符或其他上下文加载，不能自动接入")
    if len(include_uses) > 1:
        raise NginxConfigError("AutoJobs 片段被重复 include")
    _check_locations(target, include_path)
    return _change(target.source, sources[target.source], target, include_path, bool(include_uses))


def patch_site(
    text: str,
    domain: str = DOMAIN,
    include_path: str = INCLUDE_PATH,
    source_path: str = "site.conf",
) -> NginxChange:
    """基于磁盘原文定位插入位置；调用方须先完成 plan_nginx_change 全图检查。"""
    _settings(domain, include_path)

    def convert(directive: Directive) -> Expanded:
        return Expanded(
            source_path, directive, tuple(convert(child) for child in directive.children or ())
        )

    candidates: list[Expanded] = []

    def visit(node: Expanded, names: tuple[str, ...]) -> None:
        if (
            node.directive.words[0] == "server"
            and names in ((), ("http",))
            and _is_target(node, domain)
        ):
            candidates.append(node)
        for child in node.children:
            visit(child, names + (node.directive.words[0],))

    for directive in _parse(text):
        visit(convert(directive), ())
    if len(candidates) != 1:
        raise NginxConfigError("磁盘文件中无法唯一定位目标 HTTPS server；需人工接入")
    target = candidates[0]
    uses = [
        child for child in target.children if child.directive.words == ("include", include_path)
    ]
    if len(uses) > 1:
        raise NginxConfigError("AutoJobs 片段被重复 include")
    _check_locations(target, include_path)
    return _change(source_path, text, target, include_path, bool(uses))
