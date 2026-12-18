# Third-Party Notices

This installer/launcher packages the following third-party components:

## Index-Translate (IndexTeam)
- Source: https://huggingface.co/collections/IndexTeam/index-translate
- License: Apache License 2.0 (see `app/LICENSE` for the full licence text)
- Usage: the `app/` directory contains the upstream project (including
  `inference/llm/call_api.py`), unmodified except for the local launcher
  wrapper `app/proxy_nogui.py` and the data-directory/port enhancements.

## Python 3.14.4 embeddable runtime
- Source: https://www.python.org/ftp/python/3.14.4/python-3.14.4-embed-amd64.zip
- License: Python Software Foundation License (see `runtime/python/LICENSE.txt`)
- Tcl/Tk 8.6 runtime files (`_tkinter.pyd`, `tcl86t.dll`, `tk86t.dll`, `zlib1.dll`, `tcl/`, `tkinter/`)
  are included from the CPython Windows distribution for the optional GUI connector
  and remain under their respective BSD-style licences.

## Inno Setup
- Used only at build time to produce the Windows installer.
- Inno Setup is © Jordan Russell / Martijn Laan; its licence permits free use,
  including commercial distribution of installers produced with it.

## Index-Translate API service
- The local proxy forwards translation requests to the public endpoint
  `https://index-translate.bilibili.com/v1`. Availability and usage policies are
  governed by the upstream operator.
