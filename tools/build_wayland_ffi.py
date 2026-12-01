"""Compile Qtile's Wayland backend (``libqtile.backend.wayland._ffi``) in place.

The PyPI wheel ships the backend's C sources but not the compiled ffi, so the
venv cannot run ``qtile start -b wayland`` until this has run. It runs the first
three steps of Qtile's own cffi build script. The fourth one,
``build_test_clients()``, compiles Qtile's test clients from
``test/wayland_clients``, which the wheel does not ship, so it would fail here.

Run it with the venv interpreter after every ``uv sync`` that reinstalls Qtile
(``install.sh`` does). It needs ``setuptools`` in the venv, a C compiler, the
wlroots 0.20 headers (``QTILE_WLROOTS_PATH``) and the packages listed in
``packages/apt.txt``. Any failing step raises and exits non-zero.
"""


def main() -> None:
    # Imported here: the module runs pkg-config as soon as it is imported.
    from libqtile.backend.wayland.cffi import build

    config = build.BuildConfig.from_environment()
    build.generate_protocols()
    build.build_c_objects(config)
    build.compile_ffi(config)


if __name__ == "__main__":
    main()
