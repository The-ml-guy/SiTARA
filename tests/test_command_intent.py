from unittest.mock import Mock, patch

import pytest

from sitara.core.command_intent import command_intent
from sitara.core.orchestrator_agent import OrchestratorAgent
from sitara.core.runtime import SiTaraRuntime
from sitara.tools.browser_tools import BrowserTools


@pytest.fixture
def runtime():
    rt = object.__new__(SiTaraRuntime)
    agent = rt.orchestrator = object.__new__(OrchestratorAgent)
    agent.short_term = Mock()
    agent.log = agent._reset_agent_states = Mock()
    agent._get_static_or_llm_reply = Mock(return_value="Explanation")
    rt.try_start_background_goal = Mock(return_value=None)
    with patch("sitara.core.runtime.remember_window", return_value=None):
        yield rt


@pytest.mark.parametrize("phrase, host", [
    ("So can can you open Amazon?", "www.amazon.com"),
    ("Can you open Amazon?", "www.amazon.com"),
    ("Okay, um, could you please open open Amazon India for me?", "www.amazon.in"),
    ("Hey Tara, can you, uh, visit Amazon dot in?", "www.amazon.in"),
    ("I'd like you to pull up Gmail.", "mail.google.com"),
    ("Please go to GitHub, please.", "github.com"),
    ("Can you can you open YouTube?", "www.youtube.com"),
])
def test_voice_opens_one_site(runtime, phrase, host):
    with patch.object(BrowserTools, "open_url", return_value={"status": "success", "message": "Opened"}) as nav:
        assert not runtime.orchestrator._is_conversational(phrase)[0]
        assert runtime.handle_voice_command(phrase) == "Opened"
        nav.assert_called_once_with("https://" + host)
    runtime.orchestrator.short_term.add_message.assert_any_call("user", phrase)
    runtime.orchestrator._get_static_or_llm_reply.assert_not_called()
    runtime.try_start_background_goal.assert_not_called()


@pytest.mark.parametrize("phrase", [
    "Don't open Amazon.", "Can you please not open Amazon?",
    "So, do not open Google.", "How do I open Amazon?",
    "Can you explain how to open YouTube?", "What is Amazon?",
])
def test_non_commands_never_open_sites(runtime, phrase):
    with patch.object(BrowserTools, "open_url") as nav:
        runtime.handle_voice_command(phrase)
        nav.assert_not_called()
        runtime.try_start_background_goal.assert_not_called()


def test_multi_step_goal_and_dictation(runtime):
    with patch.object(BrowserTools, "open_url") as nav:
        runtime.handle_voice_command("So could you open Amazon and search for headphones?")
        nav.assert_not_called()
    runtime.try_start_background_goal.assert_called_once_with(
        "open Amazon and search for headphones", voice=True)
    assert command_intent("Um, please search for So So Good?")[0] == "search for So So Good?"
    assert command_intent("Type can can you open Amazon?")[0] == "Type can can you open Amazon?"


def test_app_and_window_shortcuts(runtime):
    with patch("sitara.tools.windows_tools.WindowsTools.open_app", return_value={"status":"success"}) as app:
        runtime.handle_voice_command("Okay, can you please open Notepad?")
        app.assert_called_once_with("notepad.exe")
    assert command_intent("Uh, would you switch to Notepad?")[0] == "switch to Notepad"
