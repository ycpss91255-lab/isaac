import sys

import pytest

pytestmark = pytest.mark.core


def test_check_detects_line_ending_drift_in_generated_table(tmp_path, monkeypatch, load_ci_script, capsys):
    commands = load_ci_script("commands_table.py")
    table = tmp_path / "COMMANDS.md"
    monkeypatch.setattr(commands, "TABLE", table)
    monkeypatch.setattr(sys, "argv", ["commands_table.py", "--write"])
    assert commands.main() == 0
    generated = table.read_bytes()
    assert b"| `just test hosted` |" in generated
    assert b"\r\n" not in generated

    monkeypatch.setattr(sys, "argv", ["commands_table.py", "--check"])
    assert commands.main() == 0
    crlf = generated.replace(b"\n", b"\r\n")
    table.write_bytes(crlf)
    assert commands.main() == 1
    assert "--write" in capsys.readouterr().err
    assert table.read_bytes() == crlf
