from pathlib import Path

from navigator import demo, safety

PERSONA = str(Path(__file__).parent.parent / "navigator" / "personas" / "sunita_mr.json")


def test_demo_end_to_end_approved(capsys):
    assert demo.main(["chat", "--persona", PERSONA, "--volunteer", "Shubhra", "--decision", "y"]) == 0
    out = capsys.readouterr().out
    assert "SENT to Sunita" in out
    assert "PM-SYM" in out


def test_demo_rejected_sends_nothing(capsys):
    demo.main(["chat", "--persona", PERSONA, "--volunteer", "Shubhra", "--decision", "n"])
    assert "SENT" not in capsys.readouterr().out


def test_demo_refuses_to_run_when_paused(capsys):
    demo.main(["pause"])
    assert demo.main(["chat", "--persona", PERSONA, "--volunteer", "S", "--decision", "y"]) == 1
    assert "SENT" not in capsys.readouterr().out
    assert safety.is_paused()
