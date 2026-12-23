"""Changes of the default output's volume, from any program."""

import asyncio
from types import SimpleNamespace

import pytest
from src.widgets.island_volume import Volume, VolumeWatcher


def _sink(name="speakers", volume=0.5, mute=0):
    return SimpleNamespace(
        name=name, mute=mute, volume=SimpleNamespace(value_flat=volume)
    )


class FakePulse:
    def __init__(self, *sinks, default="speakers"):
        self.sinks = list(sinks)
        self.default = default
        self.events = asyncio.Queue()
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        self.closed = True

    async def server_info(self):
        return SimpleNamespace(default_sink_name=self.default)

    async def sink_list(self):
        return self.sinks

    async def subscribe_events(self, *_masks):
        while True:
            event = await self.events.get()
            if isinstance(event, Exception):
                raise event
            yield event


async def _settle():
    for _ in range(10):
        await asyncio.sleep(0)


async def _change(pulse, *sinks, default=None):
    pulse.sinks = list(sinks)
    pulse.default = default or pulse.default
    pulse.events.put_nowait("event")
    await _settle()


@pytest.fixture
async def watch():
    started = []

    async def start(*pulses, retry=0):
        seen = []
        left = list(pulses)

        def connect():
            pulse = left.pop(0)
            if isinstance(pulse, Exception):
                raise pulse
            return pulse

        watcher = VolumeWatcher(seen.append, connect, retry=retry)
        watcher.start()
        started.append(watcher)
        await _settle()
        return watcher, seen

    yield start
    for watcher in started:
        watcher.stop()
    await _settle()


async def test_the_volume_at_start_is_not_a_change(watch):
    pulse = FakePulse(_sink())
    _, seen = await watch(pulse)

    # An event that leaves the output as it was, such as a new app playing.
    await _change(pulse, _sink())

    assert seen == []


async def test_a_new_volume_and_a_mute_are_reported(watch):
    pulse = FakePulse(_sink())
    _, seen = await watch(pulse)

    await _change(pulse, _sink(volume=0.524))
    await _change(pulse, _sink(volume=0.524, mute=1))

    assert seen == [Volume(52, False), Volume(52, True)]


async def test_another_output_is_not_reported(watch):
    pulse = FakePulse(_sink(), _sink("headset", 0.3))
    _, seen = await watch(pulse)

    await _change(pulse, _sink(), _sink("headset", 0.9))

    assert seen == []


async def test_a_new_default_output_is_not_a_change_but_is_followed(watch):
    pulse = FakePulse(_sink(), _sink("headset", 0.3))
    _, seen = await watch(pulse)

    await _change(pulse, _sink(), _sink("headset", 0.3), default="headset")
    assert seen == []
    await _change(pulse, _sink(), _sink("headset", 0.4))
    assert seen == [Volume(40, False)]


async def test_no_output_at_all_is_fine(watch):
    pulse = FakePulse()
    _, seen = await watch(pulse)

    await _change(pulse, _sink())
    await _change(pulse, _sink(volume=0.6))

    assert seen == [Volume(60, False)]


async def test_it_connects_again_after_losing_the_server(watch, caplog):
    first, second = FakePulse(_sink()), FakePulse(_sink(volume=0.8))
    _, seen = await watch(ConnectionError("not yet"), first, second)

    first.events.put_nowait(ConnectionError("gone"))
    await _settle()
    assert first.closed
    # What changed meanwhile was not seen to change.
    assert seen == []

    await _change(second, _sink(volume=0.9))
    assert seen == [Volume(90, False)]
    # One line, not one for every try.
    assert len([r for r in caplog.records if r.levelname == "WARNING"]) <= 2


async def test_a_server_that_accepts_and_then_fails_is_logged_once(watch, caplog):
    def broken():
        pulse = FakePulse(_sink())

        async def fail():
            raise ConnectionError("no answer")

        pulse.server_info = fail
        return pulse

    with caplog.at_level("WARNING", logger="libqtile"):
        _, seen = await watch(broken(), broken(), broken(), FakePulse(_sink()))
        await _settle()

    assert seen == []
    assert caplog.text.count("lost the sound server") == 1


async def test_an_outage_after_a_steady_connection_is_logged_again(
    watch, caplog, monkeypatch
):
    monkeypatch.setattr("src.widgets.island_volume._STEADY", -1)
    first, second, third = (FakePulse(_sink()) for _ in range(3))
    with caplog.at_level("WARNING", logger="libqtile"):
        await watch(first, second, third)
        for pulse in (first, second):
            pulse.events.put_nowait(ConnectionError("gone"))
            await _settle()

    assert caplog.text.count("lost the sound server") == 2


async def test_without_the_library_the_island_only_loses_the_volume(watch, caplog):
    # The code was updated and `uv sync` was not run, or libpulse is missing.
    with caplog.at_level("WARNING", logger="libqtile"):
        watcher, seen = await watch(ImportError("No module named 'pulsectl_asyncio'"))

    assert seen == []
    assert watcher.task.done()
    assert "pulsectl_asyncio" in caplog.text


async def test_stop_closes_the_connection(watch):
    pulse = FakePulse(_sink())
    watcher, _ = await watch(pulse)

    watcher.stop()
    await _settle()

    assert pulse.closed
    assert watcher.task.cancelled()


async def test_stop_before_start_is_fine():
    VolumeWatcher(lambda _volume: None).stop()
