# COMFAR Lite

Independent, educational feasibility-analysis tool in the style of UNIDO's COMFAR III
(not affiliated with UNIDO; no COMFAR code or data used). English UI with a full Persian
(RTL) mode and a side-by-side English | Persian report.

Run:      pip install -r requirements.txt && python main.py
Test:     QT_QPA_PLATFORM=offscreen python -m pytest
Persian:  install the Vazirmatn font for best rendering (falls back to Tahoma / system fonts).

Inputs  (left sidebar): project definition (time schedule, currencies, inflation, participation,
discount rates), products and sales (domestic/export), fixed investment items, production cost
items, working capital, financing (subsidy, equity, long/short-term loans), tax and subsidy.
Outputs: Results (indicators + schedules), Financial Studies (fixed investment, working capital,
annual production cost, depreciation, total capital requirement, cost price by item, sources of
finance and financial costs, revenue and cost analysis), Sensitivity, bilingual HTML report.

Layout: comfar_lite/core (no Qt: model, calc, finance, studies, sensitivity, i18n, report),
comfar_lite/ui (kit + views). Modelling simplifications are listed at the top of core/calc.py.
License note: PyQt6 is GPLv3 or commercial; license this project GPL-3.0 if you distribute it,
or port to PySide6 (LGPL).
