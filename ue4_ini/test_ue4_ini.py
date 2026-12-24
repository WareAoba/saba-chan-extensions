"""UE4 INI 익스텐션 테스트.

모듈(palworld 등)은 parse_option_settings / write_option_settings를 in-process로 import한다.
"""
import json
import os
import tempfile

import pytest

from extensions.ue4_ini import parse_option_settings, write_option_settings

PAL = "[/Script/Pal.PalGameWorldSettings]"


def test_package_reexports_inner_module():
    from extensions.ue4_ini import ue4_ini
    assert parse_option_settings is ue4_ini.parse_option_settings
    assert write_option_settings is ue4_ini.write_option_settings


def test_manifest_declares_no_hooks():
    """함수는 ini_path를 받는 라이브러리 API다. 데몬 훅으로 디스패치될 수 없으므로 훅을 선언하지 않는다."""
    manifest_path = os.path.join(os.path.dirname(__file__), "manifest.json")
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    assert manifest["id"] == "ue4-ini"
    assert manifest.get("dependencies") is not None
    assert not manifest.get("hooks")
    assert not manifest.get("python_modules")


# ── Original functional tests (via new import path) ──────────

def test_parse_simple_key_values():
    """Basic key=value parsing."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ini', delete=False) as f:
        f.write("[/Script/Pal.PalGameWorldSettings]\n")
        f.write("OptionSettings=(Difficulty=2,DayTimeSpeedRate=1.000000,NightTimeSpeedRate=1.000000)\n")
        path = f.name
    try:
        props = parse_option_settings(path, PAL)
        assert props["Difficulty"] == "2"
        assert props["DayTimeSpeedRate"] == "1.000000"
        assert props["NightTimeSpeedRate"] == "1.000000"
    finally:
        os.unlink(path)


def test_parse_quoted_values():
    """Values with commas inside quotes."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ini', delete=False) as f:
        f.write("[/Script/Pal.PalGameWorldSettings]\n")
        f.write('OptionSettings=(ServerName="My Server, The Best",Port=8211)\n')
        path = f.name
    try:
        props = parse_option_settings(path, PAL)
        assert props["ServerName"] == "My Server, The Best"
        assert props["Port"] == "8211"
    finally:
        os.unlink(path)


def test_parse_parenthesized_values():
    """Values with nested parentheses."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ini', delete=False) as f:
        f.write("[/Script/Pal.PalGameWorldSettings]\n")
        f.write("OptionSettings=(Platforms=(Steam,Xbox),Port=8211)\n")
        path = f.name
    try:
        props = parse_option_settings(path, PAL)
        assert props["Platforms"] == "(Steam,Xbox)"
        assert props["Port"] == "8211"
    finally:
        os.unlink(path)


def test_parse_missing_file():
    """Non-existent file returns empty dict."""
    props = parse_option_settings("/nonexistent/file.ini", PAL)
    assert props == {}


def test_parse_no_option_settings():
    """File without OptionSettings."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ini', delete=False) as f:
        f.write("[SomeSection]\nKey=Value\n")
        path = f.name
    try:
        props = parse_option_settings(path, PAL)
        assert props == {}
    finally:
        os.unlink(path)


def test_write_and_read_roundtrip():
    """Write then read preserves key-value pairs."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "sub", "PalWorldSettings.ini")
        original = {"Difficulty": "2", "ServerName": "Test", "Port": "8211"}

        ok = write_option_settings(path, original, PAL)
        assert ok is True
        assert os.path.isfile(path)

        result = parse_option_settings(path, PAL)
        assert result["Difficulty"] == "2"
        assert result["ServerName"] == "Test"
        assert result["Port"] == "8211"


def test_write_quoted_values():
    """Values with special chars get quoted on write."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "settings.ini")
        props = {"ServerName": "My Server, The Best", "Port": "8211"}

        write_option_settings(path, props, PAL)

        with open(path, 'r') as f:
            content = f.read()
        assert 'ServerName="My Server, The Best"' in content


def test_write_custom_section():
    """Custom section header is used."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "settings.ini")
        props = {"Key": "Value"}

        write_option_settings(path, props, section="[/Custom/Section]")

        with open(path, 'r') as f:
            content = f.read()
        assert "[/Custom/Section]" in content


def test_write_password_quoted():
    """String values like passwords are always quoted, even without spaces/commas."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "settings.ini")
        props = {
            "RESTAPIEnabled": "True",
            "AdminPassword": "PDfsZyRKFzS3R6qj",
            "ServerPassword": "",
            "Port": "8211",
        }

        write_option_settings(path, props, PAL)

        with open(path, 'r') as f:
            content = f.read()
        # String values must be quoted
        assert 'AdminPassword="PDfsZyRKFzS3R6qj"' in content
        assert 'ServerPassword=""' in content
        # Booleans and numbers must NOT be quoted
        assert 'RESTAPIEnabled=True' in content
        assert 'Port=8211' in content

        # Roundtrip: parsed values should match originals
        result = parse_option_settings(path, PAL)
        assert result["AdminPassword"] == "PDfsZyRKFzS3R6qj"
        assert result["ServerPassword"] == ""
        assert result["RESTAPIEnabled"] == "True"
        assert result["Port"] == "8211"


def test_parse_boolean_values():
    """Boolean-like values preserved as strings."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ini', delete=False) as f:
        f.write("[/Script/Pal.PalGameWorldSettings]\n")
        f.write("OptionSettings=(RESTAPIEnabled=True,RCONEnabled=False,bIsMultiplay=True)\n")
        path = f.name
    try:
        props = parse_option_settings(path, PAL)
        assert props["RESTAPIEnabled"] == "True"
        assert props["RCONEnabled"] == "False"
        assert props["bIsMultiplay"] == "True"
    finally:
        os.unlink(path)




def test_write_preserves_other_sections_and_comments(tmp_path):
    path = tmp_path / "PalWorldSettings.ini"
    path.write_text(
        "; header comment\n"
        "[/Script/Engine.Game]\n"
        "bUseFoo=True\n"
        "\n"
        "[/Script/Pal.PalGameWorldSettings]\n"
        "; keep me\n"
        "OptionSettings=(Difficulty=1,ServerName=\"Old\")\n"
        "Other=1\n",
        encoding="utf-8",
    )
    assert write_option_settings(str(path), {"Difficulty": "2", "ServerName": "New"}, PAL) is True
    content = path.read_text(encoding="utf-8")
    assert "; header comment" in content
    assert "[/Script/Engine.Game]\nbUseFoo=True" in content
    assert "; keep me" in content
    assert "Other=1" in content
    assert 'OptionSettings=(Difficulty=2,ServerName="New")' in content
    assert "Old" not in content
    assert content.count("OptionSettings=") == 1


def test_write_appends_missing_section_without_dropping_content(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_text("[Other]\nKey=Value\n", encoding="utf-8")
    write_option_settings(str(path), {"Port": "8211"}, section="/Script/Pal.PalGameWorldSettings")
    content = path.read_text(encoding="utf-8")
    assert content.startswith("[Other]\nKey=Value\n")
    assert "[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(Port=8211)\n" in content


def test_write_inserts_option_settings_into_existing_section(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_text("[/Script/Pal.PalGameWorldSettings]\n; comment\n[Next]\nA=1\n", encoding="utf-8")
    write_option_settings(str(path), {"Port": "8211"}, PAL)
    content = path.read_text(encoding="utf-8")
    assert content == "[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(Port=8211)\n; comment\n[Next]\nA=1\n"


def test_write_escapes_quotes_and_roundtrips(tmp_path):
    path = tmp_path / "settings.ini"
    props = {"ServerName": 'My "Best" Server, \\o/', "Port": "8211"}
    write_option_settings(str(path), props, PAL)
    content = path.read_text(encoding="utf-8")
    assert 'ServerName="My \\"Best\\" Server, \\\\o/"' in content
    assert parse_option_settings(str(path), PAL) == props


def test_backslashes_the_user_wrote_survive_a_write_of_other_keys(tmp_path):
    """\\" 와 \\\\ 만 이스케이프다: \\n·C:\\Saves의 백슬래시를 읽기에서 지우지 않고, 손대지 않은 값은 원문대로 다시 쓴다"""
    path = tmp_path / "settings.ini"
    original = 'ServerDescription="Line1\\nLine2 C:\\Saves",AdminPassword="a\\b\\\\c"'
    path.write_text(f"[/Script/Pal.PalGameWorldSettings]\nOptionSettings=({original},ServerName=\"A\")\n", encoding="utf-8")
    props = parse_option_settings(str(path), PAL)
    assert props["ServerDescription"] == "Line1\\nLine2 C:\\Saves"
    assert props["AdminPassword"] == "a\\b\\c"
    props["ServerName"] = "B"
    assert write_option_settings(str(path), props, PAL)
    assert f"OptionSettings=({original},ServerName=\"B\")" in path.read_text(encoding="utf-8")
    assert parse_option_settings(str(path), PAL) == props


def test_write_matches_section_after_bom_and_keeps_bom(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_bytes("[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(Port=1)\n".encode("utf-8-sig"))
    write_option_settings(str(path), {"Port": "8211"}, PAL)
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    content = raw.decode("utf-8-sig")
    assert content == "[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(Port=8211)\n"
    assert parse_option_settings(str(path), PAL) == {"Port": "8211"}


def test_write_keeps_crlf_line_endings(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_bytes(b"[Other]\r\nKey=Value\r\n")
    write_option_settings(str(path), {"Port": "8211"}, PAL)
    raw = path.read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")


def test_write_quotes_names_that_only_start_with_a_parenthesis(tmp_path):
    path = str(tmp_path / "Settings.ini")
    props = {"ServerName": "(KR) Friends", "ServerDescription": "hi", "CrossplayPlatforms": "(Steam,Xbox)",
             "Odd": "(a)(b)", "Open": "(unclosed", "Rule": '(Name="foo)",Value=1)'}
    write_option_settings(path, props, PAL)
    assert parse_option_settings(path, PAL) == props
    text = open(path, encoding="utf-8").read()
    assert 'ServerName="(KR) Friends"' in text and "CrossplayPlatforms=(Steam,Xbox)" in text
    assert 'Rule=(Name="foo)",Value=1)' in text


def test_files_saved_in_the_windows_locale_or_utf16_are_read_and_kept(tmp_path, monkeypatch):
    """메모장 등으로 ANSI(cp949)·UTF-16으로 저장한 INI도 읽고, 쓸 때 원래 인코딩을 지킨다
    (예전에는 UnicodeDecodeError로 서버 시작·설정 읽기가 실패했다)"""
    from extensions.ue4_ini import ue4_ini
    # 영문 Windows(cp1252)에서도 cp949 파일을 cp1252로 잘못 읽지 않는다 (cp1252는 거의 모든 바이트를 받는다)
    monkeypatch.setattr(ue4_ini.locale, "getpreferredencoding", lambda do_setlocale=True: "cp1252")
    body = '[/Script/Pal.PalGameWorldSettings]\r\nOptionSettings=(ServerName="한글서버",AdminPassword="x")\r\n'
    for encoding, raw in [("cp949", body.encode("cp949")), ("utf-16", body.encode("utf-16"))]:
        ini = tmp_path / f"{encoding}.ini"
        ini.write_bytes(raw)
        assert parse_option_settings(str(ini), PAL)["ServerName"] == "한글서버", encoding
        assert write_option_settings(str(ini), {"ServerName": "새 서버", "AdminPassword": "x"}, PAL)
        assert ini.read_bytes().decode(encoding).count("새 서버") == 1, encoding
        assert parse_option_settings(str(ini), PAL)["ServerName"] == "새 서버", encoding


def test_a_failed_write_leaves_the_old_file_whole(tmp_path, monkeypatch):
    """저장이 실패하면 False를 돌려주고 원래 파일은 그대로다 (교체·제자리 쓰기 규칙은 데몬 atomic_write 시험이 본다)"""
    ini = tmp_path / "PalWorldSettings.ini"
    ini.write_text('[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(ServerName="old")\n', encoding="utf-8")

    def broken(*args, **kwargs):
        raise OSError("disk full")

    from extensions.ue4_ini import ue4_ini
    monkeypatch.setattr(ue4_ini, "atomic_write", broken)
    assert write_option_settings(str(ini), {"ServerName": "new"}, PAL) is False
    assert parse_option_settings(str(ini), PAL)["ServerName"] == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["PalWorldSettings.ini"], "no temp file is left"


@pytest.mark.skipif(os.name == "nt", reason="POSIX 권한 비트")
def test_a_write_keeps_the_file_permissions(tmp_path):
    """비밀번호가 든 INI를 0600으로 둔 경우, 바꿔 쓴 뒤에도 다른 사용자가 읽을 수 없어야 한다"""
    ini = tmp_path / "PalWorldSettings.ini"
    ini.write_text('[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(AdminPassword="x")\n', encoding="utf-8")
    os.chmod(ini, 0o600)
    assert write_option_settings(str(ini), {"AdminPassword": "y"}, PAL)
    assert ini.stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL")
def test_a_write_keeps_a_restricted_windows_acl(tmp_path):
    """상속을 끊고 지금 사용자만 둔 INI는 바꿔 쓴 뒤에도 같은 ACL이어야 한다 (Users 읽기가 새로 생기지 않는다)"""
    import subprocess
    ini = tmp_path / "PalWorldSettings.ini"
    ini.write_text('[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(AdminPassword="x")\n', encoding="utf-8")
    sid = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True).stdout.strip().split(",")[-1].strip('"')
    subprocess.run(["icacls", str(ini), "/inheritance:r", "/grant:r", f"*{sid}:F"], capture_output=True, check=True)

    def acl():
        out = subprocess.run(["icacls", str(ini)], capture_output=True, text=True, check=True).stdout
        # ACE 줄만 비교한다(끝의 처리 결과 줄은 OS 언어로 나온다)
        return [line.replace(str(ini), "").strip() for line in out.splitlines() if ":(" in line]
    before = acl()
    assert write_option_settings(str(ini), {"AdminPassword": "y"}, PAL)
    assert acl() == before
    assert parse_option_settings(str(ini), PAL)["AdminPassword"] == "y"


def test_a_write_through_a_symlink_updates_the_real_file(tmp_path):
    """설정 경로가 링크면 링크를 일반 파일로 바꾸지 않고 링크가 가리키는 파일을 고친다"""
    real = tmp_path / "real.ini"
    real.write_text('[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(ServerName="old")\n', encoding="utf-8")
    link = tmp_path / "link.ini"
    try:
        os.symlink(real, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available")
    assert write_option_settings(str(link), {"ServerName": "new"}, PAL)
    assert link.is_symlink()
    assert parse_option_settings(str(real), PAL)["ServerName"] == "new"


def test_a_write_first_restores_a_backup_left_by_an_interrupted_replace(tmp_path):
    """교체가 원래 파일을 백업 이름으로 옮긴 직후 프로세스가 끝났으면, 다음 쓰기는 백업(원래 ACL·설정)을 먼저 되돌린다.
    새 파일을 만들면 다른 설정이 사라지고 폴더의 상속 권한으로 열린다 (PR #12 리뷰)"""
    ini = tmp_path / "PalWorldSettings.ini"
    backup = tmp_path / "PalWorldSettings.ini.saba-bak"
    backup.write_text('[Other]\nKept=1\n[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(AdminPassword="x")\n', encoding="utf-8")
    assert write_option_settings(str(ini), {"AdminPassword": "y"}, PAL)
    assert "[Other]\nKept=1" in ini.read_text(encoding="utf-8")
    assert parse_option_settings(str(ini), PAL)["AdminPassword"] == "y"
    assert [p.name for p in tmp_path.iterdir()] == ["PalWorldSettings.ini"]


def test_keys_declared_as_strings_stay_quoted_even_when_the_value_looks_like_a_number(tmp_path):
    """숫자·nan·inf처럼 보이는 비밀번호도 문자열 키면 따옴표로 쓴다 (값 모양으로만 가리면 틀린다)"""
    path = str(tmp_path / "Settings.ini")
    props = {"ServerPassword": "12345678", "AdminPassword": "nan", "ServerName": "inf", "Region": " 12 ", "ExpRate": "2.5"}
    assert write_option_settings(path, props, PAL, quoted_keys={"ServerPassword", "AdminPassword", "ServerName", "Region"})
    text = open(path, encoding="utf-8").read()
    assert 'ServerPassword="12345678"' in text and 'AdminPassword="nan"' in text and 'Region=" 12 "' in text
    assert "ExpRate=2.5" in text
    assert parse_option_settings(path, PAL) == props


def test_nan_inf_and_padded_numbers_are_not_written_as_bare_numbers(tmp_path):
    path = str(tmp_path / "Settings.ini")
    props = {"A": "nan", "B": "inf", "C": " 12 ", "D": "1_0", "E": "-3", "F": "0.500000"}
    assert write_option_settings(path, props, PAL)
    text = open(path, encoding="utf-8").read()
    assert 'A="nan"' in text and 'B="inf"' in text and 'C=" 12 "' in text and 'D="1_0"' in text
    assert "E=-3" in text and "F=0.500000" in text
    assert parse_option_settings(path, PAL) == props


def test_bare_keys_write_enum_names_without_quotes(tmp_path):
    """Difficulty=None, DeathPenalty=All 처럼 열거형은 공식 기본 파일과 같이 따옴표 없이 쓴다"""
    path = str(tmp_path / "Settings.ini")
    props = {"Difficulty": "None", "DeathPenalty": "All", "DenyTechnologyList": "", "ServerName": "x"}
    assert write_option_settings(path, props, PAL, bare_keys={"Difficulty", "DeathPenalty", "DenyTechnologyList"})
    text = open(path, encoding="utf-8").read()
    assert "Difficulty=None,DeathPenalty=All,DenyTechnologyList=,ServerName=\"x\"" in text
    assert parse_option_settings(path, PAL) == props


def test_a_value_with_a_line_break_is_refused_and_the_file_is_untouched(tmp_path):
    """줄바꿈이 든 값은 OptionSettings 줄을 잘라 다른 키·깨진 파일을 만든다"""
    path = tmp_path / "Settings.ini"
    path.write_text("[/Script/Pal.PalGameWorldSettings]\nOptionSettings=(ServerName=\"keep\")\n", encoding="utf-8")
    before = path.read_bytes()
    for bad in ("x\ny", "x\r\ny", "x\ry"):
        assert write_option_settings(str(path), {"ServerName": bad}, PAL) is False
    assert path.read_bytes() == before


@pytest.mark.parametrize("line", [
    "OptionSettings=(Difficulty=None,ServerName=\"x\"",              # 닫는 괄호 없음
    "OptionSettings=(A=1,B=(Steam,Xbox,C=3)",                         # 안쪽 괄호 짝 안 맞음
    "OptionSettings=(A=1,B=\"unclosed)",                              # 따옴표가 닫히지 않음
])
def test_parse_unclosed_option_line_is_unreadable(tmp_path, line):
    """닫는 괄호가 없거나 짝이 안 맞으면 일부만 읽지 않고 빈 dict (호출 모듈이 손상으로 본다)."""
    ini = tmp_path / "s.ini"
    ini.write_text("[/Script/X.Y]\n" + line + "\n", encoding="utf-8")
    assert parse_option_settings(str(ini), "[/Script/X.Y]") == {}


@pytest.mark.parametrize("value", [
    '(ServerName="old",',
    '(ServerName="old",Lost)',
    '(ServerName="old"Port=1)',
    '(Port=1 Name="old")',
    '(Port=1 MaxPlayers=10)',
    '(ServerName="old",ServerName="other")',
    '(ServerName="old")truncated',
    '(Port=1)\nOptionSettings=(Port=2)',
])
def test_damaged_or_ambiguous_settings_are_never_partially_rewritten(tmp_path, value):
    from extensions import ue4_ini
    ini = tmp_path / "Game.ini"
    original = f"{PAL}\nOptionSettings={value}\n".encode()
    ini.write_bytes(original)
    assert parse_option_settings(ini, PAL) == {}
    with pytest.raises(ValueError):
        ue4_ini.read_option_settings(ini, PAL)
    assert not write_option_settings(ini, {"Port": 42}, PAL)
    assert ini.read_bytes() == original


def test_settings_with_spaces_and_nested_values_keep_other_sections_intact(tmp_path):
    ini = tmp_path / "Game.ini"
    old = '[Other]\r\nOptionSettings=(Bad\n'
    tail = '\r\n[Last]\nName=Coin'
    ini.write_bytes((old + PAL + '\r\n  OptionSettings = (Name = "a,b" ,List = (A,B), Port = 1)' + tail).encode())
    props = parse_option_settings(ini, PAL)
    assert props == {"Name": "a,b", "List": "(A,B)", "Port": "1"}
    assert write_option_settings(ini, {**props, "Port": 2}, PAL)
    assert parse_option_settings(ini, PAL) == {**props, "Port": "2"}
    saved = ini.read_bytes().decode()
    assert saved.startswith(old + PAL) and saved.endswith(tail) and saved.count("OptionSettings") == 2


def test_a_truncated_unicode_file_is_not_treated_as_an_empty_section(tmp_path):
    ini = tmp_path / "Game.ini"
    original = (PAL + '\nOptionSettings=(Port=1)').encode("utf-16")[:-1]
    ini.write_bytes(original)
    assert not write_option_settings(ini, {"Port": 42}, PAL)
    assert ini.read_bytes() == original


def test_parse_closed_outer_paren_with_nested_and_quoted_parens(tmp_path):
    ini = tmp_path / "s.ini"
    ini.write_text('[/Script/X.Y]\nOptionSettings=(A=1,B=(Steam,Xbox),C="a)b")\n', encoding="utf-8")
    assert parse_option_settings(str(ini), "[/Script/X.Y]") == {"A": "1", "B": "(Steam,Xbox)", "C": "a)b"}


def test_read_and_write_use_the_section_the_caller_names(tmp_path):
    """범용 UE4 도구라 섹션 기본값(특정 게임)을 두지 않는다. 읽기도 쓰기와 같은 섹션의 OptionSettings만 본다"""
    ini = tmp_path / "Game.ini"
    ini.write_text("[/Script/A.Settings]\nOptionSettings=(Port=1)\n[/Script/B.Settings]\nOptionSettings=(Port=2)\n",
                   encoding="utf-8")
    assert parse_option_settings(str(ini), "[/Script/B.Settings]") == {"Port": "2"}
    assert write_option_settings(str(ini), {"Port": "3"}, "/Script/B.Settings")
    assert parse_option_settings(str(ini), "/Script/B.Settings") == {"Port": "3"}
    assert parse_option_settings(str(ini), "[/Script/A.Settings]") == {"Port": "1"}


def test_modules_that_pass_no_section_keep_working(tmp_path):
    """섹션을 넘기지 않던 예전 모듈(Palworld 0.1.15 등)은 파일의 첫 OptionSettings 줄을 읽고, 그 줄이 있던 섹션에 쓴다."""
    path = tmp_path / "Game.ini"
    path.write_text("[/Script/Engine.Game]\nA=1\n[/Script/Some.Settings]\nOptionSettings=(Difficulty=2,ServerName=\"x\")\n",
                    encoding="utf-8")

    props = parse_option_settings(str(path))
    assert props == {"Difficulty": "2", "ServerName": "x"}
    assert write_option_settings(str(path), {**props, "Difficulty": "3"}, quoted_keys={"ServerName"}) is True
    assert path.read_text(encoding="utf-8") == ("[/Script/Engine.Game]\nA=1\n[/Script/Some.Settings]\n"
                                                "OptionSettings=(Difficulty=3,ServerName=\"x\")\n")


def test_a_write_without_a_section_is_refused_when_the_file_names_none(tmp_path):
    """섹션을 모르면 지어내지 않는다: OptionSettings 줄이 없는 파일에 섹션 없이 쓰면 거절한다."""
    path = tmp_path / "Game.ini"
    path.write_text("[/Script/Engine.Game]\nA=1\n", encoding="utf-8")

    assert write_option_settings(str(path), {"Difficulty": "3"}) is False
    assert path.read_text(encoding="utf-8") == "[/Script/Engine.Game]\nA=1\n"
