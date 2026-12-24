"""The temperature of the NVIDIA GPU."""

from typing import Any

from libqtile.widget.nvidia_sensors import NvidiaSensors

# While nvidia-smi gives no temperature.
NO_ANSWER = "–"


def _whole(value: str) -> str:
    """A number without its decimals; anything else as it is."""
    try:
        return str(round(float(value)))
    except ValueError:
        return value


class GpuTemperature(NvidiaSensors):
    """Qtile's NvidiaSensors for drivers that answer with decimals.

    Qtile 0.37.1 reads the temperature as a whole number. Driver 620 answers
    "44.85", so the first poll failed, and Qtile does not poll again after that.
    """

    def _get_sensors_data(self, command: str) -> list[list[str]]:
        rows = super()._get_sensors_data(command)
        return [[_whole(value) for value in row] for row in rows]

    def poll(self) -> Any:
        return super().poll() or NO_ANSWER
