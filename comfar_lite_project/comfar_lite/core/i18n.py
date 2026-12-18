"""English / Persian strings and number formatting. Pure Python, no Qt."""
from __future__ import annotations

from typing import Optional

LANGS = ("en", "fa")

TEXT: dict[str, tuple[str, str]] = {
    # navigation
    "nav.project": ("Project Definition", "تعریف پروژه"),
    "nav.products": ("Products & Sales", "محصولات و فروش"),
    "nav.investment": ("Fixed Investment", "سرمایه‌گذاری ثابت"),
    "nav.costs": ("Production Costs", "هزینه‌های تولید"),
    "nav.workcap": ("Working Capital", "سرمایه در گردش"),
    "nav.financing": ("Financing & Tax", "تأمین مالی و مالیات"),
    "nav.results": ("Results", "نتایج"),
    "nav.studies": ("Financial Studies", "بررسی‌های مالی"),
    "nav.sens": ("Sensitivity", "تحلیل حساسیت"),
    "nav.report": ("Report", "گزارش"),
    # toolbar and messages
    "tb.new": ("New", "جدید"),
    "tb.open": ("Open", "باز کردن"),
    "tb.save": ("Save", "ذخیره"),
    "tb.examples": ("Examples", "نمونه‌ها"),
    "msg.example_title": ("Open example", "باز کردن نمونه"),
    "msg.example_text": ("Replace the current project with this example? Unsaved changes will be lost.",
                         "پروژه فعلی با این نمونه جایگزین شود؟ تغییرات ذخیره‌نشده از بین می‌رود."),
    "msg.saved": ("Project saved", "پروژه ذخیره شد"),
    "msg.loaded": ("Project loaded", "پروژه بارگذاری شد"),
    "msg.load_failed": ("Could not open file", "باز کردن فایل ممکن نشد"),
    "msg.new_title": ("New project", "پروژه جدید"),
    "msg.new_text": ("Discard the current project and start a new one?",
                     "پروژه فعلی کنار گذاشته شود و پروژه جدید شروع شود؟"),
    "msg.ok": ("Discard", "کنار گذاشتن"),
    "msg.cancel": ("Cancel", "انصراف"),
    "msg.calc_error": ("Cannot calculate", "محاسبه ممکن نیست"),
    "msg.exported": ("File exported", "فایل ذخیره شد"),
    "na": ("n/a", "ندارد"),
    # validation
    "err.period": ("Construction and operation periods must be at least 1 year.",
                   "دوره ساخت و بهره‌برداری باید دست‌کم یک سال باشد."),
    "err.horizon": ("Total horizon (construction + operation) must not exceed 60 years.",
                    "افق کل (ساخت + بهره‌برداری) نباید از ۶۰ سال بیشتر باشد."),
    "err.equity": ("Participation, loan and subsidy shares must be between 0 and 100%.",
                   "سهم مشارکت، وام و یارانه باید بین ۰ و ۱۰۰ درصد باشد."),
    "err.funding": ("Subsidy and long-term loan together exceed 100% of fixed investment.",
                    "مجموع یارانه و وام بلندمدت از ۱۰۰ درصد سرمایه‌گذاری ثابت بیشتر است."),
    "err.fx": ("Exchange rate must be positive.", "نرخ ارز باید مثبت باشد."),
    "w.loan_not_repaid": ("Long-term loan is not fully repaid within the horizon.",
                          "وام بلندمدت تا پایان افق پروژه کاملاً بازپرداخت نمی‌شود."),
    "w.no_products": ("No products defined: revenue is zero.",
                      "هیچ محصولی تعریف نشده است: فروش صفر است."),
    # section titles
    "s.definition": ("Project definition", "تعریف پروژه"),
    "s.timing": ("Time schedule", "برنامه‌ریزی زمانی"),
    "s.currency": ("Currencies", "واحدهای پولی"),
    "s.inflation": ("Inflation", "تورم"),
    "s.participation": ("Participation", "مشارکت‌ها"),
    "s.discount": ("Discounting", "تنزیل"),
    "s.products": ("Products and sales program", "محصولات و برنامه فروش"),
    "s.util": ("Capacity utilization", "بهره‌برداری از ظرفیت"),
    "s.capex": ("Fixed investment items", "اقلام سرمایه‌گذاری ثابت"),
    "s.costs": ("Annual production cost items", "اقلام هزینه سالیانه تولید"),
    "s.phasing": ("Investment phasing and contingency", "زمان‌بندی سرمایه‌گذاری و هزینه پیش‌بینی‌نشده"),
    "s.workcap": ("Working capital", "سرمایه در گردش"),
    "s.funding": ("Sources of finance", "منابع تأمین مالی"),
    "s.ltloan": ("Long-term loan", "وام بلندمدت"),
    "s.stloan": ("Short-term loan", "وام کوتاه‌مدت"),
    "s.taxsub": ("Tax and subsidy", "مالیات و یارانه"),
    "s.sens_npv": ("NPV after change in variable", "ارزش فعلی خالص پس از تغییر متغیر"),
    "s.sens_irr": ("IRR after change in variable", "نرخ بازده داخلی پس از تغییر متغیر"),
    # hints
    "hint.items": ("Amounts are in domestic currency at base-year prices. The foreign share is the part paid in foreign currency.",
                   "مبالغ به واحد پول داخلی و به قیمت‌های سال پایه است. سهم ارزی بخشی است که به ارز خارجی پرداخت می‌شود."),
    "hint.costs": ("Variable items: annual cost at 100% capacity, scaled by utilization. Fixed items do not change with output. Product 0 = shared by all products (allocated by sales value).",
                   "اقلام متغیر: هزینه سالانه در ظرفیت ۱۰۰ درصد که با بهره‌برداری تغییر می‌کند. اقلام ثابت به تولید بستگی ندارند. محصول ۰ = مشترک بین همه محصولات (تسهیم بر اساس ارزش فروش)."),
    "hint.products": ("Capacity is per year at 100% utilization. Domestic price is in domestic currency, export price in foreign currency.",
                      "ظرفیت سالانه در بهره‌برداری ۱۰۰ درصد است. قیمت داخلی به واحد پول داخلی و قیمت صادراتی به ارز خارجی است."),
    "hint.fx": ("With parity, the exchange rate changes by the inflation differential.",
                "در حالت برابری قدرت خرید، نرخ ارز به اندازه اختلاف تورم تغییر می‌کند."),
    "hint.equity": ("Shareholders' equity is the remainder after subsidy and loans.",
                    "آورده سهام‌داران باقیمانده پس از یارانه و وام‌ها است."),
    # form fields
    "f.name": ("Project name", "نام پروژه"),
    "f.description": ("Description", "شرح پروژه"),
    "f.base_year": ("Base year", "سال پایه"),
    "f.constr": ("Construction phase (years)", "فاز ساخت (سال)"),
    "f.oper": ("Operation phase (years)", "فاز بهره‌برداری (سال)"),
    "f.dom_cur": ("Domestic currency", "واحد پول داخلی"),
    "f.for_cur": ("Foreign currency", "واحد پول خارجی"),
    "f.fx": ("Exchange rate (domestic per 1 foreign, base year)", "نرخ ارز (داخلی به ازای ۱ خارجی، سال پایه)"),
    "f.fx_parity": ("Exchange rate follows inflation differential", "نرخ ارز بر اساس اختلاف تورم تغییر کند"),
    "f.fx_growth": ("Annual exchange rate change", "تغییر سالانه نرخ ارز"),
    "f.current": ("Apply inflation (current prices)", "اعمال تورم (قیمت‌های جاری)"),
    "f.infl_dom": ("Domestic inflation per year", "تورم داخلی در سال"),
    "f.infl_for": ("Foreign inflation per year", "تورم خارجی در سال"),
    "f.part_dom": ("Domestic participation", "مشارکت داخلی"),
    "f.part_for": ("Foreign participation", "مشارکت خارجی"),
    "f.disc": ("Discount rate, total investment", "نرخ تنزیل کل سرمایه‌گذاری"),
    "f.disc_eq": ("Discount rate, shareholders", "نرخ تنزیل سهام‌داران"),
    "f.util_first": ("Utilization in first year", "بهره‌برداری در سال اول"),
    "f.util_ramp": ("Ramp-up period (years)", "دوره رشد (سال)"),
    "f.util_max": ("Utilization at full capacity", "بهره‌برداری در ظرفیت کامل"),
    "f.phasing": ("Percent per construction year, comma separated",
                  "درصد در هر سال ساخت، با کاما جدا شود"),
    "f.cont": ("Contingency (% of items)", "هزینه پیش‌بینی‌نشده (درصد اقلام)"),
    "f.rm_days": ("Raw materials and supplies inventory (days)", "موجودی مواد خام و ملزومات (روز)"),
    "f.fg_days": ("Finished goods inventory (days of production cost)", "موجودی کالای ساخته‌شده (روز هزینه تولید)"),
    "f.rec_days": ("Receivables (days of sales)", "مطالبات (روز فروش)"),
    "f.cash_days": ("Cash in hand (days of production cost)", "تنخواه (روز هزینه تولید)"),
    "f.pay_days": ("Payables (days of material and utility purchases)", "حساب‌های پرداختنی (روز خرید مواد و انرژی)"),
    "f.recover": ("Recover working capital at end", "بازیابی سرمایه در گردش در پایان"),
    "f.subsidy": ("Subsidy (% of fixed investment)", "یارانه (درصد سرمایه‌گذاری ثابت)"),
    "f.lt_pct": ("Long-term loan (% of fixed investment)", "وام بلندمدت (درصد سرمایه‌گذاری ثابت)"),
    "f.st_pct": ("Short-term loan (% of working capital)", "وام کوتاه‌مدت (درصد سرمایه در گردش)"),
    "f.lt_rate": ("Interest rate", "نرخ بهره"),
    "f.lt_grace": ("Grace period (operation years)", "دوره تنفس (سال بهره‌برداری)"),
    "f.lt_repay": ("Repayment period (years)", "دوره بازپرداخت (سال)"),
    "f.st_rate": ("Interest rate", "نرخ بهره"),
    "f.tax": ("Corporate income tax rate", "نرخ مالیات بر درآمد شرکت‌ها"),
    "f.holiday": ("Tax holiday (operation years)", "معافیت مالیاتی (سال‌های بهره‌برداری)"),
    "f.op_subsidy": ("Operating subsidy per year", "یارانه عملیاتی در سال"),
    "f.salv": ("Salvage value (% of investment)", "ارزش اسقاط (درصد سرمایه‌گذاری)"),
    # table columns and buttons
    "c.name": ("Name", "نام"),
    "c.unit": ("Unit", "واحد"),
    "c.capacity": ("Capacity per year", "ظرفیت سالانه"),
    "c.price_dom": ("Domestic price per unit", "قیمت داخلی هر واحد"),
    "c.price_exp": ("Export price per unit (foreign)", "قیمت صادراتی هر واحد (ارزی)"),
    "c.export_share": ("Export share", "سهم صادرات"),
    "c.category": ("Category", "دسته"),
    "c.amount": ("Amount", "مبلغ"),
    "c.foreign_pct": ("Foreign share", "سهم ارزی"),
    "c.life": ("Depreciation life (years)", "عمر استهلاک (سال)"),
    "c.behavior": ("Behavior", "رفتار هزینه"),
    "c.product": ("Product (0 = shared)", "محصول (۰ = مشترک)"),
    "c.domestic": ("Domestic", "داخلی"),
    "c.foreign": ("Foreign", "ارزی"),
    "c.total": ("Total", "جمع"),
    "c.share": ("Share", "سهم"),
    "c.variable": ("Variable", "متغیر"),
    "c.switch": ("Switching value", "مقدار بحرانی"),
    "b.add": ("Add row", "افزودن ردیف"),
    "b.remove": ("Remove row", "حذف ردیف"),
    "b.csv": ("Export CSV", "خروجی CSV"),
    "bh.var": ("Variable", "متغیر"),
    "bh.fix": ("Fixed", "ثابت"),
    # fixed investment categories
    "ci.land": ("Land purchase", "خرید زمین"),
    "ci.site": ("Site preparation and improvement", "محوطه‌سازی و بهبود زمین"),
    "ci.civil": ("Civil works and buildings", "کارهای عمرانی و ساختمان‌ها"),
    "ci.machinery": ("Plant machinery and equipment", "ماشین‌آلات و تجهیزات کارخانه"),
    "ci.auxiliary": ("Auxiliary and service equipment", "تجهیزات خدماتی و جانبی کارخانه"),
    "ci.environment": ("Environmental protection", "حفاظت‌های زیست‌محیطی"),
    "ci.overheads": ("Overhead costs", "هزینه‌های سربار"),
    "ci.preproduction": ("Pre-production costs", "هزینه‌های قبل از بهره‌برداری"),
    "ci.contingency": ("Contingencies", "هزینه‌های پیش‌بینی‌نشده"),
    # production cost categories
    "cc.raw": ("Raw materials", "مواد خام"),
    "cc.supplies": ("Factory supplies", "ملزومات کارخانه"),
    "cc.utilities": ("Utilities", "یوتیلیتی"),
    "cc.energy": ("Energy", "انرژی"),
    "cc.spares": ("Spare parts consumed", "قطعات یدکی مصرف‌شده"),
    "cc.maintenance": ("Repairs and maintenance", "تعمیرات و نگهداری"),
    "cc.royalties": ("Royalties", "حق امتیاز"),
    "cc.labor": ("Labor and wages", "دستمزد"),
    "cc.taxes": ("Taxes (operating)", "مالیات (هزینه‌ای)"),
    "cc.overhead": ("Factory overhead", "هزینه سربار کارخانه"),
    "cc.admin": ("Administrative costs", "هزینه‌های اداری"),
    "cc.rent": ("Long-term rent", "هزینه‌های اجاره بلندمدت"),
    "cc.marketing": ("Marketing costs", "هزینه‌های بازاریابی"),
    # metrics
    "m.npv": ("NPV (project)", "ارزش فعلی خالص (پروژه)"),
    "m.irr": ("IRR (project)", "نرخ بازده داخلی (پروژه)"),
    "m.mirr": ("MIRR", "نرخ بازده داخلی اصلاح‌شده"),
    "m.payback": ("Payback (years)", "دوره بازگشت سرمایه (سال)"),
    "m.payback_disc": ("Discounted payback (years)", "دوره بازگشت تنزیل‌شده (سال)"),
    "m.npv_eq": ("NPV (equity)", "ارزش فعلی خالص (سهام‌داران)"),
    "m.irr_eq": ("IRR (equity)", "نرخ بازده داخلی (سهام‌داران)"),
    "m.dscr_min": ("Minimum DSCR (repayment years)", "حداقل نسبت پوشش بدهی (سال‌های بازپرداخت)"),
    "m.dscr_avg": ("Average DSCR (repayment years)", "میانگین نسبت پوشش بدهی (سال‌های بازپرداخت)"),
    "m.be": ("Break-even utilization", "نقطه سربه‌سر (درصد ظرفیت)"),
    "m.pi": ("Profitability index", "شاخص سودآوری"),
    "m.total_capital": ("Total capital requirement", "کل سرمایه مورد نیاز"),
    "src.subsidy": ("Subsidy", "یارانه"),
    "src.equity": ("Shareholders' equity", "آورده سهام‌داران"),
    "src.eq_dom": ("Domestic equity", "آورده سهام‌دار داخلی"),
    "src.eq_for": ("Foreign equity", "آورده سهام‌دار خارجی"),
    "src.lt": ("Long-term loan (with interest during construction)", "وام بلندمدت (با بهره دوره ساخت)"),
    "src.st": ("Short-term loan", "وام کوتاه‌مدت"),
    "src.total": ("Total sources", "جمع منابع"),
    # schedules and rows
    "sch.sales": ("Production and sales", "تولید و فروش"),
    "sch.income": ("Income statement", "صورت سود و زیان"),
    "sch.debt": ("Debt service", "بازپرداخت بدهی"),
    "sch.cashflow": ("Cash flow", "جریان نقدی"),
    "r.util": ("Capacity utilization", "بهره‌برداری از ظرفیت"),
    "r.rev_dom": ("Domestic sales", "فروش داخلی"),
    "r.rev_exp": ("Export sales", "فروش صادراتی"),
    "r.rev_total": ("Total revenue", "فروش کل"),
    "r.op_subsidy": ("Operating subsidy", "یارانه عملیاتی"),
    "r.prod_cost": ("Production cost (excl. depreciation)", "هزینه تولید (بدون استهلاک)"),
    "r.var_cost": ("Variable costs", "هزینه‌های متغیر"),
    "r.fixed_cost": ("Fixed costs", "هزینه‌های ثابت"),
    "r.ebitda": ("EBITDA", "سود قبل از بهره، مالیات و استهلاک"),
    "r.depreciation": ("Depreciation", "استهلاک"),
    "r.ebit": ("EBIT", "سود عملیاتی"),
    "r.int_lt": ("Interest, long-term loan", "بهره وام بلندمدت"),
    "r.int_st": ("Interest, short-term loan", "بهره وام کوتاه‌مدت"),
    "r.fin_costs": ("Financial costs", "هزینه‌های مالی"),
    "r.total_cost": ("Total cost", "جمع کل هزینه‌ها"),
    "r.ebt": ("Profit before tax", "سود قبل از مالیات"),
    "r.tax": ("Income tax", "مالیات بر درآمد"),
    "r.net_profit": ("Net profit", "سود خالص"),
    "r.margin_net": ("Net profit margin", "حاشیه سود خالص"),
    "r.cost_ratio": ("Total cost / revenue", "نسبت هزینه کل به فروش"),
    "r.be_util": ("Break-even utilization", "نقطه سربه‌سر (درصد ظرفیت)"),
    "r.lt_open": ("Long-term loan, opening balance", "مانده ابتدای دوره وام بلندمدت"),
    "r.lt_draw": ("Long-term loan drawdown", "دریافت وام بلندمدت"),
    "r.lt_idc": ("Interest during construction (capitalized)", "بهره دوره ساخت (سرمایه‌ای‌شده)"),
    "r.lt_principal": ("Principal repayment", "بازپرداخت اصل وام"),
    "r.lt_close": ("Long-term loan, closing balance", "مانده پایان دوره وام بلندمدت"),
    "r.st_bal": ("Short-term loan balance", "مانده وام کوتاه‌مدت"),
    "r.st_draw": ("Short-term loan drawdown", "دریافت وام کوتاه‌مدت"),
    "r.st_repay": ("Short-term loan repayment", "بازپرداخت وام کوتاه‌مدت"),
    "r.debt_service": ("Debt service", "خدمت بدهی"),
    "r.cfads": ("Cash flow available for debt service", "جریان نقدی قابل‌استفاده برای بازپرداخت بدهی"),
    "r.dscr": ("DSCR", "نسبت پوشش خدمت بدهی"),
    "r.unlev_tax": ("Tax (before interest effect)", "مالیات (بدون اثر بهره)"),
    "r.capex": ("Fixed investment (current prices)", "سرمایه‌گذاری ثابت (قیمت‌های جاری)"),
    "r.d_nwc": ("Change in working capital", "تغییر سرمایه در گردش"),
    "r.nwc_recovery": ("Working capital recovery", "بازیابی سرمایه در گردش"),
    "r.salvage": ("Salvage value", "ارزش اسقاط"),
    "r.pcf": ("Net cash flow (project)", "جریان نقدی خالص (پروژه)"),
    "r.pcf_cum": ("Cumulative cash flow", "جریان نقدی تجمعی"),
    "r.pcf_disc": ("Discounted cash flow", "جریان نقدی تنزیل‌شده"),
    "r.ecf": ("Net cash flow (equity)", "جریان نقدی خالص (سهام‌داران)"),
    "r.ecf_cum": ("Cumulative (equity)", "تجمعی (سهام‌داران)"),
    "r.wc_rm": ("Raw materials and supplies inventory", "موجودی مواد خام و ملزومات"),
    "r.wc_fg": ("Finished goods inventory", "موجودی کالای ساخته‌شده"),
    "r.wc_rec": ("Receivables", "مطالبات"),
    "r.wc_cash": ("Cash in hand", "تنخواه"),
    "r.wc_pay": ("Payables", "حساب‌های پرداختنی"),
    "r.nwc": ("Net working capital", "سرمایه در گردش خالص"),
    "r.sub": ("Subsidy received", "یارانه دریافتی"),
    "r.eq_dom": ("Equity, domestic participants", "آورده سهام‌داران داخلی"),
    "r.eq_for": ("Equity, foreign participants", "آورده سهام‌داران خارجی"),
    "r.fi_current": ("Total in current prices (escalated, with contingency)",
                     "جمع به قیمت‌های جاری (با تورم و هزینه پیش‌بینی‌نشده)"),
    "r.fi_total": ("Total fixed investment", "جمع سرمایه‌گذاری ثابت"),
    "r.dep_total": ("Total depreciation", "جمع استهلاک"),
    "r.uses": ("Capital requirement", "مصارف سرمایه"),
    "r.sources": ("Sources of finance", "منابع تأمین مالی"),
    "r.nwc_req": ("Working capital (first year of full utilization)", "سرمایه در گردش (اولین سال ظرفیت کامل)"),
    "r.unit_cost": ("Total cost price", "بهای تمام‌شده"),
    # studies
    "st.fixed_investment": ("Fixed investment estimate", "برآورد سرمایه‌گذاری ثابت"),
    "st.working_capital": ("Working capital estimate", "برآورد سرمایه در گردش"),
    "st.production_cost": ("Annual production cost estimate", "برآورد هزینه سالیانه تولید"),
    "st.depreciation": ("Annual depreciation estimate", "برآورد استهلاک سالیانه سرمایه‌گذاری"),
    "st.total_capital": ("Total capital requirement", "برآورد کل سرمایه مورد نیاز طرح"),
    "st.cost_price": ("Cost price by cost item", "برآورد قیمت تمام‌شده به تفکیک هزینه‌ها"),
    "st.financing": ("Sources of finance and financial costs", "منابع تأمین مالی طرح و هزینه‌های مالی"),
    "st.revenue_cost": ("Revenue and cost analysis", "تحلیل درآمدها و هزینه‌های طرح"),
    "st.year": ("Year", "سال"),
    "st.note_prices": ("Base-year prices; the foreign part is valued at the base-year exchange rate.",
                       "قیمت‌های سال پایه؛ بخش ارزی با نرخ ارز سال پایه ارزش‌گذاری شده است."),
    "st.note_cost_price": ("Amounts for the selected year. Product columns show cost per unit of that product. Shared costs, depreciation and financial costs are allocated by sales value.",
                           "مبالغ سال انتخابی. ستون‌های محصولات، هزینه هر واحد همان محصول را نشان می‌دهند. هزینه‌های مشترک، استهلاک و هزینه‌های مالی بر اساس ارزش فروش تسهیم شده‌اند."),
    "st.note_flows": ("Current (escalated) prices.", "قیمت‌های جاری (با اعمال تورم)."),
    # sensitivity
    "v.price": ("Sales price", "قیمت فروش"),
    "v.volume": ("Sales volume", "حجم فروش"),
    "v.var_cost": ("Variable costs", "هزینه‌های متغیر"),
    "v.fixed_cost": ("Fixed costs", "هزینه‌های ثابت"),
    "v.capex": ("Investment cost", "هزینه سرمایه‌گذاری"),
    "sens.hint": ("Change applied to the variable, relative to the base case.",
                  "تغییر اعمال‌شده بر متغیر نسبت به حالت پایه."),
    "sens.switch_hint": ("Switching value: relative change at which NPV becomes zero.",
                         "مقدار بحرانی: تغییر نسبی که در آن ارزش فعلی خالص صفر می‌شود."),
    # report
    "rep.title": ("Feasibility analysis report", "گزارش تحلیل توجیه‌پذیری"),
    "rep.summary": ("Project summary", "خلاصه پروژه"),
    "rep.indicators": ("Key indicators", "شاخص‌های کلیدی"),
    "rep.annual": ("Annual summary", "خلاصه سالانه"),
    "rep.export": ("Export HTML", "خروجی HTML"),
    "rep.exported": ("Report exported", "گزارش ذخیره شد"),
    "rep.horizon": ("Horizon (construction + operation)", "افق (ساخت + بهره‌برداری)"),
    "rep.exchange": ("Exchange rate (base year)", "نرخ ارز (سال پایه)"),
    "rep.disclaimer": (
        "Independent educational tool, not affiliated with UNIDO or the COMFAR software. "
        "Verify results before making decisions.",
        "ابزار مستقل و آموزشی؛ وابسته به UNIDO یا نرم‌افزار COMFAR نیست. "
        "پیش از تصمیم‌گیری نتایج را راستی‌آزمایی کنید."),
}

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_TO_LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫٬،", "01234567890123456789.,,")


def tr(key: str, lang: str = "en") -> str:
    en, fa = TEXT[key]
    return fa if lang == "fa" else en


def tr_label(label: str, lang: str = "en") -> str:
    """Translate when `label` is an i18n key, otherwise return it unchanged (e.g. product names)."""
    return tr(label, lang) if label in TEXT else label


def digits(text: str, lang: str) -> str:
    return text.translate(_FA_DIGITS) if lang == "fa" else text


def fmt_num(v: Optional[float], lang: str = "en", decimals: int = 0) -> str:
    if v is None:
        return tr("na", lang)
    s = f"{v:,.{decimals}f}"
    if lang == "fa":
        s = s.translate(_FA_DIGITS).replace(",", "٬").replace(".", "٫")
    return s


def fmt_pct(v: Optional[float], lang: str = "en", decimals: int = 1) -> str:
    if v is None:
        return tr("na", lang)
    s = fmt_num(v * 100.0, lang, decimals)
    return s + ("٪" if lang == "fa" else "%")


def parse_number(text: str) -> float:
    """Accepts Latin, Persian and Arabic-Indic digits and separators."""
    t = text.strip().translate(_TO_LATIN).replace(",", "").replace(" ", "")
    return float(t) if t else 0.0


def parse_numbers(text: str) -> list:
    """Comma separated list; the Persian comma is accepted."""
    parts = text.translate(_TO_LATIN).replace("،", ",").split(",")
    out = []
    for part in parts:
        part = part.strip()
        if part:
            try:
                out.append(float(part))
            except ValueError:
                pass
    return out


def fmt_cell(v, fmt: str, lang: str) -> str:
    """Format a study-table cell; None is an empty cell."""
    if v is None:
        return ""
    if fmt == "pct":
        return fmt_pct(v, lang, 1)
    if fmt == "pct0":
        return fmt_pct(v, lang, 0)
    return fmt_num(v, lang, 2 if fmt == "num2" else 0)


def header_text(h, lang: str) -> str:
    """Column header: int = year, otherwise i18n key or literal text."""
    return digits(str(h), lang) if isinstance(h, int) else tr_label(h, lang)
