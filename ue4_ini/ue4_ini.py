"""
saba-chan UE4 INI Extension
============================
Parse and write Unreal Engine 4 INI files with OptionSettings format.

Used by game modules that run on UE4 (Palworld, ARK, etc.).

Usage:
    from extensions.ue4_ini import parse_option_settings, write_option_settings

    section = "[/Script/Pal.PalGameWorldSettings]"  # 게임마다 다른 섹션을 호출하는 모듈이 정한다
    props = parse_option_settings(ini_path, section)
    write_option_settings(ini_path, {**props, "Difficulty": "2"}, section)

라이브러리 전용 익스텐션이다 — 데몬 훅이 없고 모듈이 in-process로 import한다.
"""

import locale
import os
import re
import sys

from daemon_rcon import atomic_write


def _read_text(ini_path):
    """파일 내용과 그 인코딩. BOM으로 UTF-16·UTF-8을 가리고, 없으면 UTF-8 → cp949 → 시스템 로캘 순서로 읽는다
    (메모장 등으로 ANSI·UTF-16 저장한 파일). cp949가 로캘보다 먼저다: 영문 Windows의 cp1252는 거의 모든 바이트를
    받아 한글 파일을 깨진 글자로 읽는다. 어느 것도 아니면 latin-1로 바이트를 그대로 지킨다"""
    with open(ini_path, "rb") as f:
        raw = f.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "utf-16"
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    for encoding in ("utf-8", "cp949", locale.getpreferredencoding(False), "latin-1"):
        try:
            return raw.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue
    raise AssertionError("latin-1 decodes any bytes")


def parse_option_settings(ini_path, section=None):
    """Parse UE4 INI OptionSettings into a dict.

    Handles the UE4 format:
      [/Script/Some.Settings]
      OptionSettings=(Key1=Val1,Key2=Val2,...)

    *section* 섹션의 OptionSettings 줄만 읽는다(쓰기와 같은 섹션, 대괄호는 있어도 없어도 된다).
    ``None`` 이면 파일의 첫 OptionSettings 줄을 읽는다(섹션을 넘기지 않던 0.1.11까지의 호출).

    Supports:
    - Quoted string values with commas: Key="Value with, commas"
    - Backslash escapes inside quotes: Key="Say \\"hi\\""
    - Parenthesized values: CrossplayPlatforms=(Steam,Xbox)

    Args:
        ini_path: Path to the .ini file.
        section: INI section header, with or without brackets. None: the section of the first OptionSettings line.

    Returns:
        dict of key-value pairs, or empty dict if file missing/unparseable.
    """
    try:
        return read_option_settings(ini_path, section)
    except (OSError, ValueError):
        return {}


def read_option_settings(ini_path, section=None):
    """빈 파일·없는 설정은 빈 dict다. 읽기 실패는 OSError, 손상된 설정은 ValueError로 구분한다."""
    try:
        content, _ = _read_text(ini_path)
    except FileNotFoundError:
        return {}
    lines = content.splitlines(keepends=True)
    header = _header(section) if section is not None else _first_option_header(lines)
    _, found = _find_option_line(lines, header)
    if found is None:
        return {}
    return {key: value for key, (value, _) in _parse_line(lines[found]).items()}


_OPTION = re.compile(r"^\s*OptionSettings\s*=\s*")


def _parse_line(line):
    """한 줄 전체를 읽을 수 있어야 변경을 허용한다."""
    start = _OPTION.match(line).end()
    if not line.startswith("(", start):
        raise ValueError("Missing OptionSettings group")
    end = _group_end(line, start)
    if end > len(line) or line[end:].strip():
        raise ValueError("Invalid OptionSettings group")
    return _split_option_settings(line[start + 1:end - 1].strip())


def _split_option_settings(raw):
    """OptionSettings 괄호 안을 {키: (값, 원문 토큰)}으로 나눈다. 원문은 쓰기에서 손대지 않은 값을 그대로 두는 데 쓴다."""
    props = {}
    i = 0
    while i < len(raw):
        eq = raw.find("=", i)
        key = raw[i:eq].strip()
        if eq < 0 or not key or "," in key or key in props:
            raise ValueError("Invalid or repeated OptionSettings key")
        i = eq + 1
        while i < len(raw) and raw[i].isspace():
            i += 1
        if i < len(raw) and raw[i] == '"':
            # Quoted value — \" 와 \\ 만 이스케이프다. 그 밖의 \n·C:\Saves 등은 백슬래시를 남긴다
            start = i
            chars = []
            i += 1
            while i < len(raw) and raw[i] != '"':
                if raw[i] == "\\" and i + 1 < len(raw):
                    i += 1
                    if raw[i] not in ('"', "\\"):
                        chars.append("\\")
                chars.append(raw[i])
                i += 1
            value = "".join(chars)
            i += 1  # 닫는 따옴표
            token = raw[start:i]
        elif i < len(raw) and raw[i] == '(':
            # Parenthesized value like CrossplayPlatforms=(Steam,Xbox)
            start = i
            i = _group_end(raw, start)
            if i > len(raw):
                raise ValueError("Unclosed OptionSettings value")
            value = token = raw[start:i]
        else:
            comma = raw.find(",", i)
            end = len(raw) if comma < 0 else comma
            value = token = raw[i:end].strip()
            if "=" in value or '"' in value:
                raise ValueError("Missing OptionSettings separator")
            i = end
        while i < len(raw) and raw[i].isspace():
            i += 1
        if i < len(raw):
            if raw[i] != ",":
                raise ValueError("Missing OptionSettings separator")
            i += 1
        props[key] = (value, token)
    return props


def _is_group(value):
    """`(`로 열어 맨 끝의 `)`로 닫히는 값만 그룹이다 — "(KR) Friends"는 그룹이 아니다."""
    if not value.startswith("("):
        return False
    return _group_end(value, 0) == len(value)


def _group_end(raw, start):
    """raw[start]의 `(`와 짝인 `)` 바로 뒤 위치. 따옴표 안의 괄호와 이스케이프는 세지 않는다 (짝이 없으면 len(raw) + 1)."""
    depth = 0
    quoted = False
    i = start
    while i < len(raw):
        ch = raw[i]
        if quoted:
            if ch == "\\":
                i += 1
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return len(raw) + 1


_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _should_quote(value):
    """Determine if a value needs quoting in UE4 INI OptionSettings.

    Unquoted: True/False, numeric literals, parenthesized groups.
    Quoted:   everything else (strings, passwords, URLs, etc.).
    """
    if not isinstance(value, str):
        return False
    if _is_group(value):
        return False
    if value in ("True", "False"):
        return False
    # float()로 가리면 nan·inf·"1_0"·" 12 "도 숫자가 된다: 글자 모양만 숫자로 본다
    return not _NUMBER.fullmatch(value)


def _quote(value):
    """따옴표 값 안의 \\ 와 " 를 이스케이프한다 (UE4 FParse::QuotedString 규칙)."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _format_option_settings(props, quoted_keys=(), bare_keys=(), original=None):
    """original: 파일에 있던 {키: (값, 원문 토큰)}. 값이 그대로인 따옴표 값은 원문을 다시 쓴다 (사용자가 쓴 이스케이프를 지킨다)."""
    original = original or {}
    parts = []
    for key, value in props.items():
        # UE4 INI: string values must be quoted; booleans, numbers,
        # and parenthesized groups (e.g. CrossplayPlatforms=(Steam,Xbox))
        # stay unquoted. 호출한 모듈이 형식을 아는 키는 값 모양과 상관없이 따른다.
        if key in bare_keys:
            parts.append(f"{key}={value}")
        elif isinstance(value, str) and (key in quoted_keys or _should_quote(value)):
            old_value, old_token = original.get(key, (None, ""))
            token = old_token if old_value == value and old_token.startswith('"') else _quote(value)
            parts.append(f"{key}={token}")
        else:
            parts.append(f"{key}={value}")
    return f"OptionSettings=({','.join(parts)})"


def _header(section):
    return section if section.startswith("[") else f"[{section}]"


def _first_option_header(lines):
    """파일의 첫 OptionSettings 줄이 든 섹션의 헤더. 그런 줄이 없으면 None."""
    header = None
    for line in lines:
        if line.lstrip().startswith("["):
            header = line.strip()
        elif _OPTION.match(line):
            return header
    return None


def _find_option_line(lines, header):
    """(*header* 줄 위치, 그 섹션의 OptionSettings 줄 위치). 섹션이 없으면 (None, None), 줄이 없으면 (헤더, None)."""
    if header is None:
        return None, None
    start = found = None
    active = False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("["):
            active = line.strip() == header
            if active and start is None:
                start = i
        elif active and _OPTION.match(line):
            if found is not None:
                raise ValueError("Multiple OptionSettings lines in one section")
            found = i
    return start, found


def _merge_option_settings(lines, header, start, found, option_line):
    """지정한 한 줄만 교체한다. 섹션 또는 설정이 없을 때만 새 줄을 추가한다."""
    if found is not None:
        line = lines[found]
        indent = line[:len(line) - len(line.lstrip())]
        lines[found] = indent + option_line + line[len(line.rstrip("\r\n")):]
    else:
        newline = next((m.group() for line in lines if (m := re.search(r"\r\n?|\n", line))), "\n")
        if start is None:
            if lines and lines[-1].strip():
                lines.append(newline)
            lines.extend((header + newline, option_line + newline))
        else:
            if not lines[start].endswith(("\r", "\n")):
                lines[start] += newline
            lines.insert(start + 1, option_line + newline)
    return "".join(lines)


def write_option_settings(ini_path, props, section=None, quoted_keys=(), bare_keys=()):
    """Write dict back to UE4 INI OptionSettings format.

    기존 파일이 있으면 해당 섹션의 OptionSettings 줄만 바꾼다.
    다른 섹션, 주석, 키는 그대로 둔다.

    Args:
        ini_path: Path to the .ini file.
        props: dict of key-value pairs.
        section: INI section header, with or without brackets. None (0.1.11까지의 호출): 파일의 첫 OptionSettings 줄이
            든 섹션. 그런 줄이 없으면 섹션을 지어내지 않고 쓰지 않는다.
        quoted_keys: 값이 숫자·nan처럼 보여도 항상 따옴표로 쓸 문자열 키 (비밀번호, 서버 이름 등).
        bare_keys: 항상 따옴표 없이 쓸 키 (열거형 Difficulty=None, 빈 목록 등).

    Returns:
        True on success, False on OSError or a value with a line break (it would cut the OptionSettings line).
    """
    if any(isinstance(v, str) and ("\n" in v or "\r" in v) for v in props.values()):
        print("[ue4_ini] write refused: value with a line break", file=sys.stderr)
        return False
    header = _header(section) if section is not None else None
    # 링크면 가리키는 파일을 고친다 (교체가 링크를 일반 파일로 바꾸지 않게)
    ini_path = os.path.realpath(ini_path)
    try:
        backup = f"{ini_path}.saba-bak"
        if not os.path.exists(ini_path) and os.path.isfile(backup):
            # 예전 판(0.1.9까지)의 교체가 원래 파일을 이 백업 이름으로 옮긴 채 끝났다: 원래 파일(원래 ACL)부터 되돌린다
            os.replace(backup, ini_path)
        lines = []
        encoding = "utf-8"
        content = ""
        if os.path.isfile(ini_path):
            # 원래 인코딩(BOM 포함)과 줄바꿈을 따른다 (새 파일은 UTF-8, LF)
            content, encoding = _read_text(ini_path)
            lines = content.splitlines(keepends=True)
        if header is None:
            header = _first_option_header(lines)
            if header is None:
                print("[ue4_ini] write refused: no section given and no OptionSettings line in the file", file=sys.stderr)
                return False
        start, found = _find_option_line(lines, header)
        original = _parse_line(lines[found]) if found is not None else {}
        option_line = _format_option_settings(props, quoted_keys, bare_keys, original)
        text = _merge_option_settings(lines, header, start, found, option_line)
        if text == content:
            return True
        try:
            data = text.encode(encoding)
        except UnicodeEncodeError:
            # 원래 인코딩에 없는 글자(예: latin-1 파일에 한글): BOM 붙은 UTF-8로 바꿔 쓴다
            data = text.encode("utf-8-sig")
        # 같은 폴더 임시 파일에 쓰고 원래 권한을 지켜 바꾼다 (폴더가 없으면 만든다)
        atomic_write(ini_path, data)
        return True
    except ValueError:
        print("[ue4_ini] write refused: unreadable OptionSettings", file=sys.stderr)
        return False
    except OSError as e:
        # 경로 없이 까닭(오류 번호)만 남긴다: 호출한 모듈은 실패만 알린다
        print(f"[ue4_ini] write failed: errno={e.errno} winerror={getattr(e, 'winerror', None)}", file=sys.stderr)
        return False

