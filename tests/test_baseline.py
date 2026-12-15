from app.baseline import classify


def test_keyword_rules_classify_billing():
    assert classify("I was charged twice for my invoice.") == ("billing", "high")
    assert classify("Where can I download my receipt?") == ("billing", "normal")


def test_keyword_rules_classify_account():
    assert classify("I forgot my password.") == ("account", "normal")
    assert classify("Someone hacked my account.") == ("account", "urgent")


def test_keyword_rules_classify_bug_and_urgent():
    assert classify("The app is down for all users.") == ("bug", "urgent")
    assert classify("After the update, dates show the wrong month.") == ("bug", "normal")


def test_keyword_rules_classify_how_to_and_feature_request():
    assert classify("How do I share a report?") == ("how_to", "normal")
    assert classify("Please add dark mode. It would be nice.") == ("feature_request", "low")


def test_keyword_rules_classify_other():
    assert classify("Are you hiring?") == ("other", "low")
