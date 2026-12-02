"""
Puts the IMF budget data in constant 2023 US$, like every other dollar figure on the dashboard.

    python add_constant_dollars.py

macro_data/<ISO3>.csv -> gdp_usd_bn_2023: GDP in constant 2023 US$ (billions) = the IMF WEO 2023 GDP (current 2023 US$
= constant 2023 US$ in 2023) moved to year y with the WEO's own real GDP growth (NGDP_RPCH):
    GDP_2023$(y) = GDP_WEO(2023) x prod(1 + g) from 2024 to y   (and the inverse before 2023)
Without a WEO growth series it uses WHO GHED's constant-2023-US$ GDP path. Until December 2026 this used IHME's real
GDP per person; the work is now done by ghed_inputs.write_constant_gdp, which this script calls.
"""
import ghed_inputs


if __name__ == "__main__":
    ghed_inputs.write_constant_gdp()
