from quant_system.data_platform.providers.eastmoney_dc import dc_page
for report, sort in (("RPT_DATA_BLOCKTRADE", "TRADE_DATE,SECURITY_CODE"),):
    for flt in ("(TRADE_DATE='2026-12-18')", "(TRADE_DATE>='2026-01-01')", "", "(TRADE_DATE<'2006-01-01')"):
        try:
            rows, pages, count = dc_page(report, flt, 1, sort, "1,1")
            print(report, repr(flt), "pages", pages, "count", count)
            if rows and flt == "(TRADE_DATE='2026-12-18')":
                for k, v in rows[0].items(): print("   ", k, "=", v)
            if rows and flt == "":
                print("   earliest:", rows[0].get("TRADE_DATE"), rows[0].get("SECURITY_NAME_ABBR"))
        except Exception as e:
            print(report, repr(flt), "ERR", e)
