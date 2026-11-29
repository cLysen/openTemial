import pytest

from opentemial import protokoll as p


def test_einlesen_geraetenachricht():
    n = p.einlesen('{"op": "deviceStatus", "senderId": "device://ABC123", "content": {"lidClosed": true}}')
    assert n.op == "deviceStatus"
    assert n.absender == "ABC123"
    assert n.inhalt == {"lidClosed": True}


def test_einlesen_ohne_content():
    assert p.einlesen('{"op": "messageCountRequest"}').inhalt == {}


@pytest.mark.parametrize("text", [
    "kein json", "[]", "42", '{"content": {}}', '{"op": ""}', '{"op": 1}', '{"op": "x", "content": [1]}',
    b"\xff\xfe",
])
def test_einlesen_wirft_nur_protokollfehler(text):
    with pytest.raises(p.ProtokollFehler):
        p.einlesen(text)


def test_umschlag_wie_original():
    u = p.umschlag("ABC", "brewTea", {"x": 1})
    assert u["receiverId"] == "device://ABC"
    assert u["senderId"] == "broker://device"
    assert u["op"] == "brewTea" and u["content"] == {"x": 1}
    assert u["timeout"] == 1800000 and u["messageStatus"] == "Pending" and u["async"] is False


def test_bindungsstatus():
    b = p.bindungsstatus("ABC", "geheim")
    assert b["op"] == "bindingStatus"
    assert b["content"]["state"] == "BOUND" and b["content"]["code"] == "geheim"
    assert b["content"]["deviceId"] == "ABC"


def gueltig(**aenderungen):
    return {"temperatur": 80, "menge": 300, "ziehzeit": 120, "name": "Grüntee"} | aenderungen


@pytest.mark.parametrize("feld,wert", [
    ("temperatur", 65), ("temperatur", 100), ("menge", 200), ("menge", 500), ("ziehzeit", 30), ("ziehzeit", 300),
    ("ziehzeit", 900), ("menge", 250), ("temperatur", 85), ("aufguesse", 1), ("aufguesse", 6), ("aufwecken", True),
    ("ziehzeit_plus", 0), ("ziehzeit_plus", 300),
])
def test_grenzen_eingeschlossen(feld, wert):
    p.Bruehparameter.aus_json(gueltig(**{feld: wert}))


@pytest.mark.parametrize("feld,wert", [
    # 50 °C hat die Firmware zum Absturz gebracht (docs/protokoll.md)
    ("temperatur", 50), ("temperatur", 64), ("temperatur", 101), ("menge", 100), ("menge", 199),
    ("menge", 501), ("ziehzeit", 29), ("ziehzeit", 301), ("temperatur", 80.5), ("temperatur", True),
    ("temperatur", "80"), ("menge", None), ("name", ""), ("name", "   "), ("name", "x" * 41),
    ("name", "Zeile\numbruch"), ("farbe", "rot"), ("beschreibung", 5),
    # nur Stufen der Original-App: 5 °C, 50 ml, 10 s
    ("temperatur", 82), ("menge", 260), ("ziehzeit", 905), ("ziehzeit", 910),
    ("aufguesse", 0), ("aufguesse", 7), ("aufwecken", 1), ("aufguss", 1), ("teeId", 20026), ("qrCode", "VORWERK2"),
    ("ziehzeit_plus", -10), ("ziehzeit_plus", 15), ("ziehzeit_plus", 310), ("ziehzeit_plus", "30"),
])
def test_ausserhalb_der_grenzen(feld, wert):
    with pytest.raises(p.UngueltigeParameter) as e:
        p.Bruehparameter.aus_json(gueltig(**{feld: wert}))
    assert feld in e.value.fehler


def test_fehlende_und_unbekannte_felder():
    with pytest.raises(p.UngueltigeParameter) as e:
        p.Bruehparameter.aus_json({"temperatur": 80, "preWashTime": 30})
    assert set(e.value.fehler) == {"menge", "ziehzeit", "preWashTime"}


def test_kein_objekt():
    with pytest.raises(p.UngueltigeParameter):
        p.Bruehparameter.aus_json([1, 2])


def test_inhalt_brewtea():
    c = p.Bruehparameter.aus_json(gueltig(name="  Grüntee ")).inhalt()
    assert (c["temperature"], c["volume"], c["duration"]) == (80, 300, 120)
    assert c["name"] == "Grüntee"
    assert c["startInSeconds"] == 0 and c["teaId"] == -20
    assert c["increments"] == 1 and c["increment"] == 0 and c["preWashTime"] == 0


def test_inhalt_immer_einzeltee():
    """Aufgüsse zählt openTemial; ans Gerät geht immer ein Einzeltee (teaId -20, ohne Code)."""
    b = p.Bruehparameter.aus_json(gueltig(aufguesse=3, aufwecken=True))
    erster = b.inhalt()
    assert (erster["teaId"], erster["increment"], erster["increments"], erster["qrCode"]) == (-20, 0, 1, None)
    assert erster["preWashTime"] == 10
    import dataclasses
    zweiter = dataclasses.replace(b, aufwecken=False).inhalt()
    assert zweiter["preWashTime"] == 0 and zweiter["uniqueId"] == erster["uniqueId"]


def test_inhalt_prueft_erneut():
    b = p.Bruehparameter.aus_json(gueltig())
    b.temperatur = 50
    with pytest.raises(p.UngueltigeParameter):
        b.inhalt()


def test_fernsteuerung():
    assert p.fernsteuerung("pause") == {"action": "pause", "userId": 0}
    with pytest.raises(ValueError):
        p.fernsteuerung("serve")


def test_serie_maskiert():
    assert p.serie_maskiert("ABCDEFGH1234") == "…1234"


def test_ziehzeit_je_aufguss():
    b = p.Bruehparameter.aus_json(gueltig(ziehzeit=60, aufguesse=3, ziehzeit_plus=30))
    assert [b.ziehzeit_fuer(n) for n in (1, 2, 3)] == [60, 90, 120]
    assert b.inhalt()["duration"] == 60
    # der letzte Aufguss darf nicht über 15 min ziehen
    p.Bruehparameter.aus_json(gueltig(ziehzeit=600, aufguesse=6, ziehzeit_plus=60))
    with pytest.raises(p.UngueltigeParameter) as e:
        p.Bruehparameter.aus_json(gueltig(ziehzeit=610, aufguesse=6, ziehzeit_plus=60))
    assert set(e.value.fehler) == {"ziehzeit_plus"}
