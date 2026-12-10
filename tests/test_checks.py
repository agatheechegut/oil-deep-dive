from oil.news.checks import numbers_grounded, origin_of, quote_found, unknown_refs
from oil.news.calc import safe_eval
import pytest

TEXT = "The terminal loaded about 120,000 tonnes of crude last week, according to the operator."

def test_quote_exact_and_typographic():
    assert quote_found("loaded about 120,000 tonnes", TEXT)[0]
    assert quote_found("according to the operator", TEXT.replace("operator", "operator"))[0]
    assert quote_found("the operator’s", "the operator's view")[0]

def test_quote_invented_is_rejected():
    ok, score = quote_found("the terminal will be shut for 45 days", TEXT)
    assert not ok

def test_numbers_grounded():
    allowed = {120000.0, 23000.0, 0.52, 2025.0}
    assert numbers_grounded("environ 120 000 t [F2], soit 0,52 % [C1] en 2025", allowed) == []
    assert numbers_grounded("soit 0.5 % du marché", allowed) == []        # arrondi affiché toléré
    assert numbers_grounded("une perte de 300 000 t", allowed) == [300000.0]
    assert numbers_grounded("5 questions [F12]", allowed) == []          # petits entiers et refs ignorés

def test_syndication_counts_as_one_origin():
    g = {"reuters": ["reuters.com", "ctvnews.ca"]}
    assert origin_of("https://www.ctvnews.ca/x", g) == origin_of("https://www.reuters.com/y", g) == "reuters"
    assert origin_of("https://www.trtworld.com/z", g) == "trtworld.com"

def test_unknown_refs():
    assert unknown_refs("ok [F1] [D2] [F9]", {"F1", "D2"}) == ["F9"]

def test_safe_eval_only_sourced_operands():
    assert round(safe_eval("120000 / 1000 / 23000 * 100", {120000.0, 23000.0}), 2) == 0.52
    with pytest.raises(ValueError):
        safe_eval("130 / 23000 * 100", {23000.0})        # 130 non sourcé
    with pytest.raises(ValueError):
        safe_eval("__import__('os')", set())

def test_french_decimals_and_scaled_numbers():
    allowed = {424.6, 3.6, 1.4}
    assert numbers_grounded("stocks à 424,6 Mb, soit 3,6 Mb sous la moyenne", allowed) == []
    assert numbers_grounded("stocks à 424,555 Mb", {424.555}) == []           # virgule décimale à la française
    assert numbers_grounded("exports of 424,555 barrels", {424555.0}) == []    # séparateur de milliers anglais
    assert numbers_grounded("soit 1 400 000 b/j", {1.4, 1.4e6}) == []
    assert numbers_grounded("une baisse de 2,5 millions de barils", {2.5}) == []
    assert numbers_grounded("une perte de 900 000 b/j", allowed) == [900000.0]


def test_scale_word_follows_the_quote():
    from oil.news.checks import fix_scale_words
    q = "China's apparent oil demand fell to 716 million tons, and capacity will drop to 920 million tons a year"
    c = "La demande chinoise est tombée à 716 milliards de tonnes ; la capacité baissera à 920 milliards de tonnes par an."
    assert fix_scale_words(c, q) == ("La demande chinoise est tombée à 716 millions de tonnes ; "
                                     "la capacité baissera à 920 millions de tonnes par an.")
    assert fix_scale_words("1,4 milliard de barils", "1.4 billion barrels") == "1,4 milliard de barils"
    assert fix_scale_words("716 Mt", "716 million tons") == "716 Mt"


def test_published_text_uses_french_decimals():
    from oil.news.checks import fr_decimals
    assert fr_decimals("Brent − WTI à 17.15 $/b [D3], Brent à 101.36.") == "Brent − WTI à 17,15 $/b [D3], Brent à 101,36."
    assert fr_decimals("crack 3-2-1, version 1.2.3, déjà 17,15") == "crack 3-2-1, version 1.2.3, déjà 17,15"
