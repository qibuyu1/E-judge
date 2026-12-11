"""缺失字段清单去重（第 61 项）。

真实报告里「实际控制人」出现了两次：
- `实际控制人（无实际控制人）` —— 模型看到的结论
- `实际控制人（来源原文未出现，已清空待核验）` —— 落地校验清空后追加的

同一字段两条记录会让人以为有两个问题。去重后只留最后那条最具体的。
"""

from web_app.report_service import _record_missing_field


def test_same_field_is_not_listed_twice():
    fields = ["实际控制人（无实际控制人）", "关联交易具体金额明细"]
    _record_missing_field(fields, "实际控制人", "来源原文未出现，已清空待核验")

    assert fields == [
        "关联交易具体金额明细",
        "实际控制人（来源原文未出现，已清空待核验）",
    ]


def test_plain_label_without_parenthesis_is_also_replaced():
    fields = ["法定代表人"]
    _record_missing_field(fields, "法定代表人", "来源原文未出现，已清空待核验")

    assert fields == ["法定代表人（来源原文未出现，已清空待核验）"]


def test_other_fields_are_untouched():
    fields = ["失信被执行人记录", "限制高消费记录"]
    _record_missing_field(fields, "控股股东", "来源原文未出现，已清空待核验")

    assert fields == [
        "失信被执行人记录",
        "限制高消费记录",
        "控股股东（来源原文未出现，已清空待核验）",
    ]
