"""The importable Task Scheduler definition runs the daily Scrape Run via the wrapper."""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
_REPO_PLACEHOLDER = "C:\\path\\to\\job-scout"


def _task() -> ET.Element:
    return ET.parse(_ROOT / "scheduling" / "job-scout-daily.xml").getroot()


def test_task_runs_once_a_day() -> None:
    days_interval = _task().find("t:Triggers/t:CalendarTrigger/t:ScheduleByDay/t:DaysInterval", _NS)
    assert days_interval is not None
    assert days_interval.text == "1"


def test_task_runs_the_wrapper_from_the_repo_placeholder() -> None:
    task = _task()
    command = task.findtext("t:Actions/t:Exec/t:Command", namespaces=_NS)
    arguments = task.findtext("t:Actions/t:Exec/t:Arguments", namespaces=_NS) or ""
    working_directory = task.findtext("t:Actions/t:Exec/t:WorkingDirectory", namespaces=_NS)
    assert command == "powershell.exe"
    assert f'-File "{_REPO_PLACEHOLDER}\\scheduling\\run-daily.ps1"' in arguments
    assert working_directory == _REPO_PLACEHOLDER


def test_task_names_no_user() -> None:
    assert _task().find("t:Principals/t:Principal/t:UserId", _NS) is None


def test_wrapper_runs_the_scraper_and_returns_its_exit_code() -> None:
    script = (_ROOT / "scheduling" / "run-daily.ps1").read_text(encoding="utf-8")
    assert re.search(r"docker compose run --rm scraper --keyword developer", script)
    assert re.search(r"^exit \$LASTEXITCODE$|^exit \$exitCode$", script, re.MULTILINE)
