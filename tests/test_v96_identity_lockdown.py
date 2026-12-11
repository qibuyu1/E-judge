"""v9.6 主体锁定加固回归测试。

对应 docs/audit-phase2.md 第五节 P1–P6 与第一节 #1：
信用代码、公司名、股票代码、注册地址、股东名单都可能指向错的那家公司。
"""

from __future__ import annotations

from web_app.profile_quality import profile_value_quality

# 91320000714085405J 是南钢股份真实统一社会信用代码，校验位 J 由 GB32100 权重算出。
VALID_CREDIT = "91320000714085405J"
# 同长度、同字符集，但按 GB32100 权重算出的校验位应为 U，因此非法。
BAD_CREDIT = "91310000000000000X"


def test_valid_credit_code_outranks_invalid():
    assert profile_value_quality("credit_code", VALID_CREDIT) > profile_value_quality("credit_code", BAD_CREDIT)


def test_invalid_credit_code_gets_no_bonus():
    # 非信用代码字段的基线分是 1.0；非法码只配拿基线分，不该有专属加分。
    assert profile_value_quality("credit_code", BAD_CREDIT) == 1.0
    assert profile_value_quality("credit_code", VALID_CREDIT) == 2.0
