# Building Letterpress

Use an Apple Silicon Mac with the Xcode Command Line Tools and the universal2 installer for Python 3.13.17 from python.org. The bundled interpreter and native libraries determine the oldest macOS version the executable can run on.

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./build.sh
.venv/bin/python tests/edges.py
.venv/bin/python tests/errors.py
.venv/bin/python tests/forms.py
.venv/bin/python tests/halftone.py
./release.sh
```

The executable and ZIP are written to `dist/`. The build and release scripts verify the ad hoc signature and check the minimum macOS version of every bundled native binary. The deployment target is macOS 13. Runtime testing so far has been on macOS 27.

For local development, run `./compile.sh` after changing the C++ code and launch `.venv/bin/python src/letterpress.py`.
