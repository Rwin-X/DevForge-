# COMFAR Lite

Independent, educational feasibility-analysis tool in the style of UNIDO's COMFAR III
(not affiliated with UNIDO; no COMFAR code or data used). English UI with a full Persian
(RTL) mode and a side-by-side English | Persian report.

Run:      pip install -r requirements.txt && python main.py
Test:     QT_QPA_PLATFORM=offscreen python -m pytest   (220 tests incl. 150 randomized projects; 2 optional kit tests skip)
Persian:  install the Vazirmatn font for best rendering (falls back to Tahoma / system fonts).

Inputs  (left sidebar): project definition (time schedule, currencies, inflation, participation,
discount rates), products and sales (domestic/export), fixed investment items, production cost
items, working capital, financing (subsidy, equity, long/short-term loans), tax and subsidy.
Outputs: Results (indicators + schedules), Financial Studies (fixed investment, working capital,
annual production cost, depreciation, total capital requirement, cost price by item, sources of
finance and financial costs, revenue and cost analysis), Sensitivity, bilingual HTML report.

Examples: six illustrative projects in comfar_lite/examples (also under the Examples button):
dairy plant, ceramic tiles (export, tax holiday, subsidy, manual exchange rate), export greenhouse,
5 MW solar plant (25 years), a marginal textile mill that is NOT viable, and an industrial hydraulic jack factory. Numbers are invented
for demonstration, not real market data; replace them with your own before drawing conclusions.
Project files are JSON (format version 2); files from the first version cannot be opened.

Layout: comfar_lite/core (no Qt: model, calc, finance, studies, sensitivity, i18n, report),
comfar_lite/ui (kit + views). Modelling simplifications are listed at the top of core/calc.py.
License note: PyQt6 is GPLv3 or commercial; license this project GPL-3.0 if you distribute it,
or port to PySide6 (LGPL).
