import datetime

from itsumono.config import load_settings


def test_defaults_without_keys(tmp_path, monkeypatch):
    for k in ["NEBIUS_API_KEY", "NEO4J_URI", "ITSUMONO_GRAPH", "ITSUMONO_LLM"]:
        monkeypatch.delenv(k, raising=False)
    s = load_settings(env_file=tmp_path / "missing.env")
    assert s.graph == "memory" and s.llm == "fake"
    assert s.reader_a == "Qwen/Qwen3.8-27B"
    assert s.cutoff == datetime.time(10, 0)


def test_env_file_does_not_override_real_env(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("CUTOFF=11:30\n")
    monkeypatch.setenv("CUTOFF", "09:00")
    assert load_settings(env_file=tmp_path / ".env").cutoff == datetime.time(9, 0)


def test_no_dotenv_flag_blocks_env_file(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("NEBIUS_API_KEY=x\n")
    monkeypatch.setenv("ITSUMONO_NO_DOTENV", "1")
    for k in ["NEBIUS_API_KEY", "ITSUMONO_LLM"]:
        monkeypatch.delenv(k, raising=False)
    s = load_settings(env_file=tmp_path / ".env")
    assert s.llm == "fake" and s.nebius_api_key == ""
