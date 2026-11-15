from brain.guard import HOLDING_PRICE, guard_prices, money_amounts


def test_allows_listed_amount():
    reply = "The consult costs $150 for 30 minutes."
    assert guard_prices(reply, {150}) == (reply, False)


def test_guard_replaces_unlisted_amount():
    out, changed = guard_prices("Sure, I can do the whole case for $10!", {150})
    assert changed and out == HOLDING_PRICE


def test_handles_commas_decimals_and_words():
    assert money_amounts("about 1,850 dollars, or $1,850.00, or 1850 USD") == {1850}
    assert guard_prices("Rent is $1,850.00 a month.", {1850})[1] is False
    assert guard_prices("Rent is 1,900 dollars.", {1850})[1] is True


def test_cents_are_not_rounded_into_a_listed_price():
    assert guard_prices("Only $149.99 today", {150})[1] is True


def test_no_amount_passes():
    assert guard_prices("The attorney will advise you on the call.", set()) == (
        "The attorney will advise you on the call.", False)


def test_plain_numbers_are_not_money():
    assert money_amounts("Your deadline is in 21 days, unit 2B, 3 bedrooms") == set()


def test_promises_follow_up():
    from brain.guard import promises_follow_up
    assert promises_follow_up("Someone will be in touch shortly to assist with your booking.")
    assert promises_follow_up("Our team will reach out tomorrow.")
    assert promises_follow_up("We'll get back to you soon.")
    assert not promises_follow_up("The attorney will advise you on your case during the consult.")
    assert not promises_follow_up("Thank you for providing those details.")
