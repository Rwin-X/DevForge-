# Matrix Lab

A minimal, dark desktop workbench for matrices and linear algebra, built with PyQt6.

Edit matrices A and B in a grid, pick an operation, and the result updates live.
Exact operations use rational arithmetic (fractions, no rounding); spectral and
orthogonal decompositions use numpy and can be shown with a chosen number of digits.

![Multiply](docs/screenshots/01-multiply.png)

## Run

```
pip install -e .[dev]
python -m matrixlab
```

Python 3.10 or newer. Tests: `QT_QPA_PLATFORM=offscreen python -m pytest`.

## Operations

| Category | Operations |
|---|---|
| Arithmetic | add, subtract, multiply, scalar multiple, integer power (negative uses the inverse), transpose |
| Properties | overview (shape, rank, trace, determinant, symmetric, orthogonal, positive definite, triangular, diagonal), determinant, rank and nullity, trace, norms, condition number |
| Systems | solve Ax = b (unique, infinite with direction vectors, or inconsistent, with the row operations), inverse, pseudo-inverse, null space, column space, row space |
| Decompositions | RREF with every elementary row operation, PA = LU, QR, Cholesky, SVD |
| Spectral | eigenvalues and eigenvectors (real and complex), characteristic polynomial, diagonalization with residual check, definiteness |

## Use

- Entries accept integers, decimals and fractions such as `3/4`. Invalid cells turn red.
- Matrices up to 8 x 8. Quick fills: Identity, Zero, Random, Paste (from a spreadsheet or text).
- Enter moves to the next cell, Up and Down move between rows, `Ctrl+Return` computes now.
- "Use as A" feeds the first result matrix back into A to chain operations.
- "Decimal output" switches fractions to decimals with 1 to 12 significant digits.
- Matrices, selected operations and display options are remembered between sessions.

## Layout

```
matrixlab/core/    pure Python, no Qt: linalg.py (exact), numeric.py (numpy), operations.py, format.py
matrixlab/ui/      kit from pyqt6-desktop-scaffold-v2 (tier M) plus matrix_editor, matrix_view, result_panel, main_window
tests/             core tests and offscreen UI tests
tools/screenshots.py   renders docs/screenshots
```

Every computation runs through `run_task` so the window never blocks.

## Notes

- PyQt6 is GPLv3 or commercial. If you distribute this project, license it GPL-3.0 or port it to PySide6 (LGPL).
- Screenshots are rendered offscreen; fonts and window chrome differ slightly on a real desktop.
