import json

import claude_history as ch

SECRET = "my-password-is-hunter2"


def line(kind, content, stamp):
    message = {"role": kind, "content": content}
    return json.dumps({"parentUuid": None, "isSidechain": False, "type": kind, "message": message,
                       "uuid": "u", "timestamp": stamp, "sessionId": "s"}, separators=(",", ":"))


def write(tmp_path, folder, name, lines):
    d = tmp_path / folder
    d.mkdir(exist_ok=True)
    (d / name).write_text("\n".join(lines) + "\n", encoding="utf8")


def test_counts_prompts_replies_days_and_ignores_tool_results(tmp_path, capsys):
    write(tmp_path, "proj-a", "s1.jsonl", [
        line("user", SECRET, "2026-12-01T12:00:00.000Z"),
        line("assistant", [{"type": "text", "text": SECRET}], "2026-12-01T12:00:05.000Z"),
        line("user", [{"type": "tool_result", "content": SECRET}], "2026-12-01T12:00:06.000Z"),
        line("user", [{"type": "text", "text": "again"}], "2026-12-03T12:00:00.000Z"),
    ])
    write(tmp_path, "proj-a", "s2.jsonl", [line("user", "hello", "2026-12-03T13:00:00.000Z")])
    write(tmp_path, "proj-empty", "s3.jsonl", [line("assistant", "x", "2026-12-04T12:00:00.000Z")])
    result = ch.summarise(tmp_path)
    assert list(result["projects"]) == ["proj-a"]  # a folder with no human prompt is not counted
    assert result["totals"] == {"sessions": 2, "projects": 1, "prompts": 3, "active_days": 2,
                                "first_day": "2026-12-01", "last_day": "2026-12-03"}
    assert result["projects"]["proj-a"]["replies"] == 1


def test_output_never_contains_message_text(tmp_path, capsys):
    write(tmp_path, "proj-a", "s1.jsonl", [line("user", SECRET, "2026-12-01T12:00:00.000Z")])
    ch.main(["--logs", str(tmp_path), "--detail"])
    assert SECRET not in capsys.readouterr().out
