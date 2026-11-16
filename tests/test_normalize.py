from page2fabric.normalize import (NormRules, ends_with_hyphen, has_abbreviation, normalize,
                                   strip_hyphen, word_norm)
from page2fabric.schema import Word


def test_long_s_and_ligatures():
    assert normalize("ſaecke") == "saecke"
    assert normalize("ﬁnden") == "finden"
    assert normalize("ꝛede") == "rede"  # r rotunda


def test_nasal_marks_expand():
    assert normalize("gheē") == "gheen"  # precomposed macron
    assert normalize("dĩ") == "din"  # precomposed tilde
    assert normalize("gheeē".replace("eē", "ē")) == "gheen"  # decomposed macron
    assert normalize("gheē", NormRules(nasal="m")) == "gheem"
    assert normalize("gheē", NormRules(expand_abbr=False)) == "gheē"


def test_ampersand_depends_on_language():
    assert normalize("&", lang="nld") == "en"
    assert normalize("&", lang="lat") == "et"
    assert normalize("⁊", lang="lat") == "et"
    assert normalize("ꝑ") == "per"


def test_uv_rules():
    r = NormRules(uv=True)
    assert normalize("vnde", r) == "unde"
    assert normalize("uan", r) == "van"
    assert normalize("heuen", r) == "heven"
    assert normalize("ouer", r) == "over"
    assert normalize("Euangelie", r) == "Evangelie"
    for unchanged in ("van", "nieuwe", "dus", "ghebruyckt"):
        assert normalize(unchanged, r) == unchanged
    assert normalize("vnde") == "vnde"  # off by default


def test_has_abbreviation():
    assert has_abbreviation("gheē")
    assert has_abbreviation("&")
    assert has_abbreviation("ẽ")
    assert not has_abbreviation("gheen")
    assert not has_abbreviation("ſaecke")  # long s is not an abbreviation


def test_hyphen_helpers():
    assert ends_with_hyphen("ghe-") and ends_with_hyphen("ghe⸗") and ends_with_hyphen("ghe=")
    assert not ends_with_hyphen("ghe") and not ends_with_hyphen("-") and not ends_with_hyphen("")
    assert strip_hyphen("ghe⸗") == "ghe" and strip_hyphen("ghe") == "ghe"


def test_override_wins():
    w = Word(id="w", text="dĩ", bbox=[0, 0, 1, 1])
    assert word_norm(w) == "din"
    w.norm_override = "dim"
    assert word_norm(w) == "dim"
