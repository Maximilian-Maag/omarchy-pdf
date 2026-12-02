# omarchy-pdf

A **native, keyboard-driven PDF application** for [Omarchy](https://omarchy.org/) —
a qutebrowser-shaped viewer with a **vim workflow**, plus a straight path to
signing, filling, redacting and OCR-ing documents.

Reading and rendering are done by **QtPdf (PDFium)**, the same spec-complete engine
Chromium ships: every stream filter, the standard and embedded fonts, colour spaces,
transparency and blend groups, optional-content groups, and encryption revisions. The
*vim interaction* — hint mode, the `:` command bar, `/search`, marks — is ours, exactly
the way qutebrowser owns its interaction over QtWebEngine.

## The viewer

| Keys | Action |
|------|--------|
| `j` `k` `h` `l` | scroll |
| `<Ctrl-d>` `<Ctrl-u>` | half-page down / up |
| `<Ctrl-f>` `<Ctrl-b>`, `J` `K`, `<Space>` | next / previous page |
| `gg` `G` | first / last page |
| `H` `M` `L` | top / middle / bottom of the page |
| `+` `-` `=` | zoom in / out / reset |
| `zw` `zp` | fit width / fit page |
| `r` `R` | rotate 90° cw / ccw |
| `<Ctrl-n>` | page colour: `off` → `invert` → yellow-on-black `contrast` (the same switch as `Super+Ctrl+N`) |
| `/` `?` | search forward / backward (then `n` `N`) |
| `f` `F` | **hint mode** — `f` labels every link in view and does nothing else; `F` only the external ones. With no links in view it says `no links in view` |
| `<Ctrl-t>` `T` | the document structure as a panel in the centre of the window, chapters nested with their sections |
| `Up` `Down` `Right` `Left` | in that panel: walk it, open/close a chapter |
| `Return` | in that panel: jump to the entry under the cursor |
| *click* on a link | follow it (internal destination → jump, external URI → browser) |
| `<Ctrl-o>` `<Ctrl-i>` | history back / forward |
| `o` | open a document |
| `t` `b` | outline sidebar: reveal it with the keyboard in it, `Enter` jumps, `Esc` goes back to the page |
| `y` `Y` | yank the selection / the page text |
| `m` `'` | set / jump to a mark |
| `i` `s` `p` `a` `<Ctrl-l>` | info, save-as, print, attachments, layers |
| `e` `A` `x` `C` `S` | forms, annotate, redact, OCR, sign/verify |
| `:` | command line (with tab-completion) |
| `q` | quit |

Run `:` and type a command, or drive it from the shell. `opf` is the same program under
a name short enough to type:

```bash
opf Vertrag.pdf
opf Vertrag.pdf --command "goto 3; zoom-fit-width; info" --exit
```

## Command line

```
info              document metadata (Info dict, page count, encryption, version)
save-as <path>    linearised, decrypted copy (qpdf)
print             send to the default CUPS printer
attachments       list embedded files (pdfdetach)
layers            list optional-content groups (/OCG)
forms k=v ...     fill AcroForm text fields (k=on for a checkbox) and save
annotate Text 2 72 600 132 660 Note   add an annotation to a page
redact 2 72 600 132 660               rasterise + stamp an opaque box (text removed)
ocr               add a searchable text layer (pdftoppm + tesseract)
sign              verify embedded signatures (pdfsig);  sign --qes -> sign-me
search <text> / goto <page|label> / zoom-set <pct> / rotate-cw ...
```

## The rest of the plugin

| Command | What it does |
|---------|--------------|
| `omarchy-toggle-pdf-night [on\|off\|toggle\|--status]` | Papers' dark/light render toggle (`Super+Ctrl+N`) |
| `omarchy-pdf-sign [pdf]` | open the D-Trust **sign-me** portal to sign with a QES (eIDAS) |
| `omarchy-webapp-qutebrowser --app=<url>` | Chromium-free web-app fallback |
| `omarchy-pdf-qtpdf-compat preload <python>` | print the QtPdf compat library to preload, or nothing (used by the launcher) |

## Install

```bash
git clone https://github.com/Maximilian-Maag/omarchy-pdf
cd omarchy-pdf && ./install.sh
```

The installer puts the binaries on `PATH`, installs the `pdf` package under
`/usr/local/share/omarchy-pdf`, adds the desktop entry, and makes `omarchy-pdf` the
default `application/pdf` handler.

**Requirements:** `python-pyqt6` (system python — the viewer is Qt), `qpdf`,
`poppler` (`pdfinfo`/`pdfsig`/`pdfdetach`/`pdftoppm`/`pdftocairo`/`pdfunite`),
`ghostscript`, `tesseract`, `cups`. Papers is optional.

**QtPdf ABI note.** A PyQt6 whose QtPdf bindings were built against a *newer* Qt than the
`libQt6Pdf` a system still ships cannot import `PyQt6.QtPdf` at all (`undefined symbol:
QPdfDocument::render…`), which kills the viewer while `pacman` sees a consistent system —
its `python-pyqt6` declares no dependency on the Qt package whose library it needs.
`install.sh` therefore builds `shim/qtpdf-compat.cpp` (a C++ compiler and the QtPdf headers
are needed) and `bin/omarchy-pdf-qtpdf-compat` preloads it *only* while that exact gap
exists: on a coherent system nothing is preloaded. If the launcher reports no interpreter
with `PyQt6.QtPdf`, run `tools/build-qtpdf-compat.sh` and re-run `./install.sh`.

## Architecture

See [`docs/architecture.md`](docs/architecture.md) — the engine/authoring split, the
view protocol, the keymap rules, and what PDFium covers versus the CLI tools.

## Tests

```bash
bash tools/run_tests.sh          # every kind; SKIP_MUTATION=1 skips the slow pass
```

Policy as code, then unit → regression → integration (offscreen Qt, driving the real
window) → shell → e2e (boots the real app through the launcher and renders pixels) →
mutation (`tools/mutator.py`, floor 0.85 over the pure modules and the shell CLIs).
Every shipped source is either a mutation target or exempted with a stated reason.

## Uninstall

```bash
bash install.sh --uninstall
```

Takes the binaries off `PATH`, removes `/usr/local/share/omarchy-pdf` and the desktop
entries, restores the PDF handler that was default before this install, takes the
keybinding block back out by exact content, and drops the recorded state directory.
A file, entry or handler that is not ours is left alone.

## License

MIT — see [LICENSE](LICENSE).
