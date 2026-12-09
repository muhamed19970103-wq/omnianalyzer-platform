"""The welcome wizard: four steps, two choices, one announcement."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omni.samples import payloads as sample_payloads
from omni.templates import PERSONAS
from omni.ui.app import create_app
from omni.ui.shell.onboarding import STEPS, OnboardingWizard


@pytest.fixture(scope="module", autouse=True)
def app():
    """One application for the module."""
    return create_app([])


def wizard() -> OnboardingWizard:
    """A wizard over the real personas and sample projects."""
    return OnboardingWizard(list(PERSONAS), sample_payloads())


def test_the_wizard_starts_at_the_welcome_step() -> None:
    screen = wizard()
    assert screen.step_index == 0
    assert screen.step_name == STEPS[0]
    assert screen.back_button.isEnabled() is False


def test_it_walks_forward_and_back() -> None:
    screen = wizard()
    screen.persona_list.setCurrentRow(0)
    screen._on_persona_clicked(screen.persona_list.item(0))
    assert screen.next_step() == 1
    assert screen.next_step() == 2
    assert screen.back() == 1


def test_it_will_not_pass_the_persona_step_unanswered() -> None:
    screen = wizard()
    assert screen.next_step() == 1
    assert screen.next_step() == 1
    assert screen.persona is None


def test_it_offers_the_sample_projects() -> None:
    screen = wizard()
    assert screen.project_box.count() == len(sample_payloads())
    assert screen.project_box.currentData() == sample_payloads()[0]["id"]


def test_it_announces_the_persona_and_the_project() -> None:
    screen = wizard()
    seen: list[tuple[str, str]] = []
    screen.finished.connect(lambda persona, project: seen.append((persona, project)))
    screen.persona_list.setCurrentRow(0)
    screen._on_persona_clicked(screen.persona_list.item(0))
    screen.next_step()
    screen.project_box.setCurrentIndex(1)
    screen.next_step()
    screen.next_step()
    assert screen.step_name == STEPS[3]
    screen.next_step()
    assert seen == [(PERSONAS[0], sample_payloads()[1]["id"])]


def test_the_last_button_says_what_it_does() -> None:
    screen = wizard()
    screen.persona_list.setCurrentRow(0)
    screen._on_persona_clicked(screen.persona_list.item(0))
    screen.next_step()
    screen.next_step()
    screen.next_step()
    assert screen.next_button.text() == "افتح المشروع"
    assert sample_payloads()[0]["name"] in screen.summary.text()
