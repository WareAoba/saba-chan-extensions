"""XNA 익스텐션 테스트 (네트워크 없이)."""
import os

import pytest

from extensions.xna import xna as xna_mod


@pytest.mark.parametrize("lang, expected", [
    ("ko", "XNA 내려받기 실패: Connection refused"),
    (None, "XNA download failed: Connection refused"),
])
def test_install_failure_is_in_the_app_language(tmp_path, monkeypatch, lang, expected):
    from i18n import I18n
    if lang:
        monkeypatch.setenv("SABA_LANG", lang)
    else:
        monkeypatch.delenv("SABA_LANG", raising=False)
    monkeypatch.setattr(xna_mod, "i18n", I18n(os.path.dirname(xna_mod.__file__)))
    monkeypatch.setenv("SABA_EXTENSION_DATA_ROOT", str(tmp_path / "data"))

    def refused(*args, **kwargs):
        raise ConnectionRefusedError(111, "Connection refused")

    monkeypatch.setattr(xna_mod, "download", refused)
    server = tmp_path / "server"
    server.mkdir()
    with pytest.raises(xna_mod.XnaError) as failure:
        xna_mod.install(server)
    assert failure.value.code == "download_failed"
    assert str(failure.value) == expected
    assert list(server.iterdir()) == []


def test_legacy_server_recovers_directx_once_without_replacing_xna(tmp_path, monkeypatch):
    monkeypatch.setenv("SABA_EXTENSION_DATA_ROOT", str(tmp_path / "data"))
    server = tmp_path / "server"
    server.mkdir()
    files = {name: name.encode() for _, name, _ in xna_mod.FILES}
    assert "d3dx9_41.dll" in files
    monkeypatch.setattr(xna_mod, "FILES", tuple(
        (key, name, xna_mod._sha256(files[name])) for key, name, _ in xna_mod.FILES))
    monkeypatch.setattr(xna_mod, "FRAMEWORK_FILES", xna_mod.FILES[:len(xna_mod.FRAMEWORK_FILES)])
    for _, name, _ in xna_mod.FRAMEWORK_FILES:
        (server / name).write_bytes(files[name])
    assert xna_mod.present(server)  # 시작 전 점검은 기존 설치도 허용한다
    writes = []
    write = xna_mod.atomic_write

    def record(path, data):
        if path.parent == server:
            writes.append(path.name)
        write(path, data)

    monkeypatch.setattr(xna_mod, "atomic_write", record)
    monkeypatch.setattr(xna_mod, "_fetch", lambda _: files)
    xna_mod.install(server)
    assert (server / "d3dx9_41.dll").read_bytes() == files["d3dx9_41.dll"]
    monkeypatch.setattr(xna_mod, "_fetch", lambda _: pytest.fail("이미 설치한 파일을 다시 내려받음"))
    (xna_mod._cache_dir() / "d3dx9_41.dll").unlink()
    xna_mod.install(server)
    assert writes == [name for _, name, _ in xna_mod.DIRECTX_FILES]


@pytest.mark.skipif(os.name != "nt", reason="Windows cabinet reader")
def test_directx_cabinets_need_no_child_process(tmp_path, monkeypatch):
    import subprocess
    from pathlib import Path

    makecab = Path(os.environ["SystemRoot"]) / "System32" / "makecab.exe"
    files, expected = {}, {}
    for key, name, _ in xna_mod.DIRECTX_FILES:
        expected[name] = name.encode() * 64
        (tmp_path / name).write_bytes(expected[name])
        subprocess.run([makecab, "/D", "CompressionType=LZX", name, name + ".cab"],
                       cwd=tmp_path, check=True, capture_output=True, timeout=10)
        files[key] = (tmp_path / (name + ".cab")).read_bytes()
    server = tmp_path / "서버 파일"
    server.mkdir()
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("격리된 서버에서 외부 프로그램 실행"))
    assert xna_mod._directx_files(files, server) == expected
    assert not list(server.iterdir())


@pytest.mark.skipif(os.name != "nt", reason="Windows cabinet reader")
def test_broken_directx_cabinet_leaves_no_partial_files(tmp_path, monkeypatch):
    monkeypatch.setattr(xna_mod, "_msi_cabinet", lambda data: b"")
    monkeypatch.setattr(xna_mod, "_cab_files", lambda cab: {key: b"broken" for key, _, _ in xna_mod.FILES})
    with pytest.raises(xna_mod.XnaError) as failure:
        xna_mod.files_from_msi(b"", tmp_path)
    assert failure.value.code == "bad_installer"
    assert str(tmp_path) not in str(failure.value)
    assert not list(tmp_path.iterdir())
