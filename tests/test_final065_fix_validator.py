from scripts.validate_final065_fix import equivalent


def edit(field, action, value, term=None):
    return [{"target":field,"action":action,"value":value,"term":term,"strength":"HARD"}]


def test_fixed_map_same_scope_is_equivalent():
    assert equivalent(edit("fixed_terms","SET",["ECO2101"],"2027-2"),
                      edit("fixed_terms","SET",{"ECO2101":"2027-2"}))


def test_prefer_distinct_operation_and_scope():
    assert not equivalent(edit("excluded_weekdays","ADD",[4]),edit("excluded_weekdays","REPLACE",[4]))
    assert not equivalent(edit("fixed_terms","SET",["ECO2101"],"2027-1"),
                          edit("fixed_terms","SET",{"ECO2101":"2027-2"}))
    assert not equivalent(edit("required","ADD",["ECO2101"]),edit("excluded","ADD",["ECO2101"]))
