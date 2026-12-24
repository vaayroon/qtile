"""The NVIDIA GPU temperature: what nvidia-smi answers and what the bar shows."""

import subprocess

import pytest

pytest.importorskip("libqtile.widget")

from src.widgets.gpu_temperature import GpuTemperature


class Layout:
    colour = None


@pytest.fixture
def gpu(monkeypatch):
    widget = GpuTemperature(
        format="{temp}°", threshold=90, foreground="text", foreground_alert="alert"
    )
    widget.layout = Layout()

    def answers(output):
        def call(_command, **_kwargs):
            if isinstance(output, Exception):
                raise output
            return output

        monkeypatch.setattr(widget, "call_process", call)
        return widget

    return answers


@pytest.mark.parametrize(
    ("output", "text"),
    [
        ("46\n", "46°"),
        # Driver 620 answers with decimals, which Qtile's widget cannot read.
        ("44.85\n", "45°"),
        ("44.85\n61.2\n", "45° - 61°"),
    ],
)
def test_the_temperature_is_a_whole_number(gpu, output, text):
    assert gpu(output).poll() == text


@pytest.mark.parametrize(("output", "colour"), [("90.4\n", "text"), ("91\n", "alert")])
def test_a_temperature_over_the_limit_takes_the_alert_colour(gpu, output, colour):
    widget = gpu(output)

    widget.poll()

    assert widget.layout.colour == colour


@pytest.mark.parametrize(
    "output", ["[N/A]\n", "", subprocess.CalledProcessError(9, "nvidia-smi")]
)
def test_without_an_answer_it_shows_a_dash_and_asks_again(gpu, output):
    # Qtile stops asking for good after a poll that returns None.
    assert gpu(output).poll() == "–"
